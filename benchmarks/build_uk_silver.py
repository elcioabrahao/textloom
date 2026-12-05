"""Ukrainian silver test set for the multilingual benchmark (ADR 0028).

No relation-extraction dataset with natively written Ukrainian text and Wikidata relations
was found (RED^fm and SRED^fm have none; SMiLER's Ukrainian part is ~1k sentences, 7 relations,
machine-translated entities). This script builds one with SRED^fm's method, without its NLI
filter, so it is **silver**: automatic triples, reported without a quality target.

1. ``select`` (run once, output committed): for each of the benchmark's 32 Wikidata
   properties, items that have the property and a Ukrainian Wikipedia article (Wikidata Query
   Service). Writes ``benchmarks/ontologies/uk-silver-manifest.json`` with the QIDs and the
   article revision ids. No article text is committed.
2. ``fetch`` (at evaluation time, from the manifest): downloads the intro of each article at
   its pinned revision (in batches of 50, about 60 requests in all, to stay within Wikimedia's
   rate limits), turns the wikitext into plain text while keeping the position of every
   link, and writes ``test.uk.jsonl`` in RED^fm's format next to the RED^fm files. A gold
   triple is a Wikidata statement (item, property, value) of the 32 properties whose subject
   is the article's bold title and whose object is a link to the value's article in the
   same paragraph (the link text is the surface form, inflected as written) or, for dates, the
   value's year written in it. Ukrainian Wikipedia is CC BY-SA 4.0; Wikidata is CC0.

Usage::

    uv run python benchmarks/build_uk_silver.py select   # maintainers only
    uv run python benchmarks/build_uk_silver.py fetch --dest benchmarks/data/redfm/<rev>
"""

from __future__ import annotations

import argparse
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

MANIFEST = Path(__file__).resolve().parent / "ontologies" / "uk-silver-manifest.json"
ONTOLOGY = Path(__file__).resolve().parent / "ontologies" / "redfm-wikidata.ttl"
UA = {"User-Agent": "textloom-benchmark-builder/0.1"}
PER_PROPERTY = 15
WIKI = "https://uk.wikipedia.org/w/api.php"


def _get(url: str, params: dict[str, str]) -> Any:
    req = urllib.request.Request(f"{url}?{urllib.parse.urlencode(params)}", headers=UA)
    for attempt in range(8):
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                return json.load(resp)
        except urllib.error.HTTPError as exc:  # 429 / 5xx: back off, honour Retry-After
            if attempt == 7 or exc.code not in (429, 500, 502, 503, 504):
                raise
            time.sleep(float(exc.headers.get("Retry-After") or 0) or 5 * 2**attempt)
    return None


def _pids() -> list[str]:
    text = ONTOLOGY.read_text(encoding="utf-8")
    return sorted(set(re.findall(r"/prop/(P\d+)>", text)), key=lambda p: int(p[1:]))


# --------------------------------------------------------------------------------- select


def select() -> None:
    items: dict[str, str] = {}  # QID -> article title
    for pid in _pids():
        query = f"""
        SELECT ?item ?title WHERE {{
          ?item wdt:{pid} ?value .
          ?article schema:about ?item ; schema:isPartOf <https://uk.wikipedia.org/> ;
                   schema:name ?title .
        }} LIMIT {PER_PROPERTY * 4}"""
        data = _get("https://query.wikidata.org/sparql", {"query": query, "format": "json"})
        rows = data["results"]["bindings"]
        added = 0
        for row in sorted(rows, key=lambda r: r["item"]["value"]):
            qid = row["item"]["value"].rsplit("/", 1)[1]
            if qid not in items:
                items[qid] = row["title"]["value"]
                added += 1
            if added >= PER_PROPERTY:
                break
        time.sleep(1)
    revisions: dict[str, int] = {}
    titles = sorted(items.values())
    for i in range(0, len(titles), 50):
        data = _get(
            WIKI,
            {
                "action": "query",
                "prop": "revisions",
                "rvprop": "ids",
                "titles": "|".join(titles[i : i + 50]),
                "format": "json",
                "formatversion": "2",
            },
        )
        for page in data["query"]["pages"]:
            if "revisions" in page:
                revisions[page["title"]] = page["revisions"][0]["revid"]
    manifest = {
        "about": "Ukrainian silver set for the RED^fm benchmark; see benchmarks/build_uk_silver.py",
        "items": [
            {"qid": q, "title": t, "revid": revisions[t]}
            for q, t in sorted(items.items(), key=lambda kv: int(kv[0][1:]))
            if t in revisions
        ],
    }
    MANIFEST.write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(MANIFEST, len(manifest["items"]))


# ---------------------------------------------------------------------------------- fetch

_COMMENT = re.compile(r"<!--.*?-->", re.S)
_REF = re.compile(r"<ref[^>/]*/>|<ref[^>]*>.*?</ref>", re.S | re.I)
_TEMPLATE = re.compile(r"\{\{[^{}]*\}\}")
_TABLE = re.compile(r"\{\|.*?\|\}", re.S)
_FILE = re.compile(
    r"\[\[(?:Файл|Зображення|File|Image|Категорія|Category):[^\[\]]*(?:\[\[[^\]]*\]\][^\[\]]*)*\]\]",
    re.I,
)
_TAG = re.compile(r"<[^>]+>")
_LINK = re.compile(r"\[\[([^\[\]|]+)(?:\|([^\[\]]*))?\]\]")
_EXT = re.compile(r"\[https?://[^\s\]]+ ?([^\]]*)\]")


def to_text(wikitext: str) -> tuple[str, list[tuple[int, int, str]], list[tuple[int, int]]]:
    """Plain text of the first real paragraph, its links (start, end, target) and bold spans."""
    w = _COMMENT.sub("", wikitext)
    w = _REF.sub("", w)
    prev = None
    while prev != w:
        prev, w = w, _TEMPLATE.sub("", w)
    w = _TABLE.sub("", w)
    w = _FILE.sub("", w)
    w = _EXT.sub(r"\1", w)
    w = _TAG.sub("", w)
    for para in (p.strip() for p in w.split("\n\n")):
        para = " ".join(
            line for line in para.splitlines() if not line.startswith(("|", "!", "*", "#", "="))
        )
        if len(para) < 80 or "[[" not in para:
            continue
        out: list[str] = []
        links: list[tuple[int, int, str]] = []
        bold: list[tuple[int, int]] = []
        pos = 0
        n = 0
        bold_start: int | None = None
        for m in re.finditer(r"\[\[[^\[\]]+\]\]|'''|''", para):
            chunk = para[pos : m.start()]
            out.append(chunk)
            n += len(chunk)
            tok = m.group(0)
            if tok == "'''":
                if bold_start is None:
                    bold_start = n
                else:
                    bold.append((bold_start, n))
                    bold_start = None
            elif tok.startswith("[["):
                lm = _LINK.fullmatch(tok)
                if lm:
                    target = lm.group(1).split("#", 1)[0].strip()
                    anchor = (lm.group(2) if lm.group(2) is not None else lm.group(1)).strip()
                    out.append(anchor)
                    if target and anchor:
                        links.append((n, n + len(anchor), target))
                    n += len(anchor)
            pos = m.end()
        out.append(para[pos:])
        text = "".join(out)
        text = re.sub(r"\s+\(\s*\)", "", text)  # empty brackets left by removed templates
        if text != "".join(out):  # offsets moved: recompute is not worth it, skip such paragraphs
            continue
        return text, links, bold
    return "", [], []


def _norm_title(title: str) -> str:
    t = title.replace("_", " ").strip()
    return t[:1].upper() + t[1:]


def _uk_titles(qids: list[str]) -> dict[str, str]:
    """Ukrainian Wikipedia title -> QID, from Wikidata sitelinks (50 items per request)."""
    out: dict[str, str] = {}
    for i in range(0, len(qids), 50):
        data = _get(
            "https://www.wikidata.org/w/api.php",
            {
                "action": "wbgetentities",
                "ids": "|".join(qids[i : i + 50]),
                "props": "sitelinks",
                "sitefilter": "ukwiki",
                "format": "json",
            },
        )
        for qid, entity in data.get("entities", {}).items():
            link = entity.get("sitelinks", {}).get("ukwiki")
            if link:
                out[_norm_title(link["title"])] = qid
        time.sleep(1)
    return out


def _intros(revids: list[int]) -> dict[int, str]:
    """Wikitext before the first section heading, per revision (50 revisions per request)."""
    out: dict[int, str] = {}
    for i in range(0, len(revids), 50):
        data = _get(
            WIKI,
            {
                "action": "query",
                "prop": "revisions",
                "revids": "|".join(str(r) for r in revids[i : i + 50]),
                "rvprop": "ids|content",
                "rvslots": "main",
                "format": "json",
                "formatversion": "2",
            },
        )
        for page in data.get("query", {}).get("pages", []):
            for rev in page.get("revisions", []):
                content = rev.get("slots", {}).get("main", {}).get("content", "")
                m = re.search(r"^==[^=].*==\s*$", content, re.M)
                out[int(rev["revid"])] = content[: m.start()] if m else content
        time.sleep(2)
    return out


def _all_claims(qids: list[str], pids: list[str]) -> dict[str, list[tuple[str, str]]]:
    """Statements of the benchmark's properties: QID -> [(pid, value QID or time string)]."""
    out: dict[str, list[tuple[str, str]]] = {}
    props = " ".join(f"wdt:{p}" for p in pids)
    for i in range(0, len(qids), 100):
        values = " ".join(f"wd:{q}" for q in qids[i : i + 100])
        query = f"""
        SELECT ?item ?p ?v WHERE {{
          VALUES ?item {{ {values} }} VALUES ?p {{ {props} }}
          ?item ?p ?v .
        }}"""
        data = _get("https://query.wikidata.org/sparql", {"query": query, "format": "json"})
        for row in data["results"]["bindings"]:
            qid = row["item"]["value"].rsplit("/", 1)[1]
            pid = row["p"]["value"].rsplit("/", 1)[1]
            v = row["v"]
            if v.get("datatype", "").endswith("#dateTime"):
                value = "+" + v["value"]
            elif v["value"].startswith("http://www.wikidata.org/entity/Q"):
                value = v["value"].rsplit("/", 1)[1]
            else:
                continue
            out.setdefault(qid, []).append((pid, value))
        time.sleep(1)
    return out


def fetch(dest: Path) -> Path:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    pids = set(_pids())
    claims = _all_claims([i["qid"] for i in manifest["items"]], sorted(pids))
    objects = sorted(
        {v for cs in claims.values() for _, v in cs if v.startswith("Q")}, key=lambda q: int(q[1:])
    )
    titles = _uk_titles(objects)
    intros = _intros([int(i["revid"]) for i in manifest["items"]])
    rows: list[str] = []
    for item in manifest["items"]:
        wikitext = intros.get(int(item["revid"]))
        if not wikitext:
            continue
        text, links, bold = to_text(wikitext)
        if not text or not bold:
            continue
        s0, s1 = bold[0]
        subject = {
            "uri": item["qid"],
            "boundaries": [s0, s1],
            "surfaceform": text[s0:s1],
            "type": "",
        }
        by_qid: dict[str, tuple[int, int]] = {}
        for a, b, t in links:
            qid = titles.get(_norm_title(t))
            if qid and qid not in by_qid:
                by_qid[qid] = (a, b)
        relations: list[dict[str, Any]] = []
        for pid, value in sorted(set(claims.get(item["qid"], []))):
            if value.startswith(("+", "-")):  # a date: its year must be written in the passage
                year = value[1:5]
                m = re.search(rf"(?<!\d){year}(?!\d)", text)
                if not m:
                    continue
                obj = {
                    "uri": f"{value.lstrip('+')}^^http://www.w3.org/2001/XMLSchema#dateTime",
                    "boundaries": [m.start(), m.end()],
                    "surfaceform": year,
                    "type": "DATE",
                }
            elif value in by_qid:
                a, b = by_qid[value]
                obj = {"uri": value, "boundaries": [a, b], "surfaceform": text[a:b], "type": ""}
            else:
                continue
            relations.append({"subject": subject, "predicate": {"uri": pid}, "object": obj})
        if relations:
            rows.append(
                json.dumps(
                    {
                        "docid": f"{item['qid']}-{item['revid']}",
                        "title": item["title"],
                        "uri": item["qid"],
                        "text": text,
                        "lan": "uk",
                        "entities": [],
                        "relations": relations,
                    },
                    ensure_ascii=False,
                )
            )
    out = dest / "test.uk.jsonl"
    out.write_text("\n".join(rows) + "\n", encoding="utf-8")
    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("select", "fetch"))
    parser.add_argument("--dest", type=Path)
    args = parser.parse_args()
    if args.action == "select":
        select()
    else:
        if args.dest is None:
            parser.error("fetch needs --dest")
        print(fetch(args.dest))


if __name__ == "__main__":
    main()
