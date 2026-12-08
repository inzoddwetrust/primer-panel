"""A backup encrypted once, by the Panel, as a stream (DM-228, the owner's
word of 06.12): ``age`` for two recipients -- the Panel's key and the owner's
(``OPS_OWNER_AGE``: the Panel lost with its key, the owner opens the copies
and restores, the Panel itself too); decrypted by the Panel's key on a
restore. The plain bytes go through ``age``'s pipes only -- never a file.

A stream fed and read at once: the writer feeds the process while the reader
takes its output; whatever ends the reader (a cut, a refusal) ends the
process too."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import suppress
from pathlib import Path

CHUNK = 1 << 16
CLOSED = (BrokenPipeError, ConnectionResetError, RuntimeError)


class CryptError(Exception):
    """``age`` ended otherwise than well; its words."""


async def _through(
    argv: list[str], chunks: AsyncIterator[bytes]
) -> AsyncIterator[bytes]:
    process = await asyncio.create_subprocess_exec(
        *argv,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        start_new_session=True,
    )
    pipe, out, err = process.stdin, process.stdout, process.stderr
    if pipe is None or out is None or err is None:  # pipes asked: never so
        raise CryptError("age started without its pipes")

    async def feed() -> None:
        try:
            async for chunk in chunks:
                pipe.write(chunk)
                await pipe.drain()
        finally:
            with suppress(*CLOSED):
                pipe.close()
                await pipe.wait_closed()

    writer = asyncio.create_task(feed())
    ended = False
    try:
        while chunk := await out.read(CHUNK):
            yield chunk
        await writer
        said = await err.read()
        if await process.wait() != 0:
            raise CryptError(" ".join(said.decode("utf-8", "replace").split())[-300:])
        ended = True
    finally:
        if not ended:
            writer.cancel()
            with suppress(ProcessLookupError):
                process.kill()
            with suppress(asyncio.CancelledError, *CLOSED, Exception):
                await writer
            await process.wait()


def encrypted(
    chunks: AsyncIterator[bytes], recipients: list[str]
) -> AsyncIterator[bytes]:
    """``chunks`` encrypted for ``recipients`` (age public keys)."""
    argv = ["age"]
    for recipient in recipients:
        argv += ["-r", recipient]
    return _through(argv, chunks)


def decrypted(chunks: AsyncIterator[bytes], identity: Path) -> AsyncIterator[bytes]:
    """``chunks`` decrypted by the age identity at ``identity``."""
    return _through(["age", "-d", "-i", str(identity)], chunks)
