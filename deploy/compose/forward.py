"""DEV ONLY: forward localhost ports inside the server's network namespace to the host.

Lakeloom's MCP endpoint refuses Host headers other than loopback names and its public URL
(DNS-rebinding protection, 421), and its Keycloak puts the request host in a token's `iss`.
Reached as `localhost:8000` / `localhost:8180`, both behave as they do for a client on the
host (ADR 0019). Arguments: `LOCAL_PORT=HOST:PORT` pairs.
"""

from __future__ import annotations

import asyncio
import sys
from asyncio import StreamReader, StreamWriter
from collections.abc import Awaitable, Callable


async def pipe(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    try:
        while data := await reader.read(65536):
            writer.write(data)
            await writer.drain()
    except OSError:
        pass
    finally:
        writer.close()


def handler(host: str, port: int) -> Callable[[StreamReader, StreamWriter], Awaitable[None]]:
    async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            up_reader, up_writer = await asyncio.open_connection(host, port)
        except OSError as exc:
            print(f"cannot reach {host}:{port}: {exc}", flush=True)
            writer.close()
            return
        await asyncio.gather(pipe(reader, up_writer), pipe(up_reader, writer))

    return handle


async def main(pairs: list[str]) -> None:
    servers = []
    for pair in pairs:
        local, target = pair.split("=")
        host, port = target.rsplit(":", 1)
        server = await asyncio.start_server(handler(host, int(port)), "127.0.0.1", int(local))
        servers.append(server)
        print(f"127.0.0.1:{local} -> {target}", flush=True)
    await asyncio.gather(*(s.serve_forever() for s in servers))


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1:]))
