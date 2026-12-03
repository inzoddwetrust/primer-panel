"""The Panel's one boundary of subprocess (DM-158): ``git`` and ``sops`` for
``primer-ops``, nothing else.

A command runs with the environment it is given and no other, in a process
group of its own (``git`` starts ``ssh``, ``ssh`` its ``ProxyCommand``). An
exit code outside ``expect`` is ``OpsCommandError`` -- never quiet.

- **A timeout or a cancellation** (the client went away) kills the group and
  waits for the leader; a group already gone is no error -- the command ended
  between the timeout and the kill (``ProcessLookupError``, DM-211). A
  cancellation goes on up; a timeout is ``timed out`` with the reason
  ``timeout``: what held it is not known. A command that ends by itself is not
  killed after: its pid may be another's by then.
- **What a failure carries** is what ran (``git fetch``), the code and the
  class of the cause read from stderr (``reason_of``: ``REASONS``) -- never a
  line of it: neither a path to a key nor anything a tool echoes leaves the
  process. On DM-160 the class is the one diagnosis of the access to
  ``primer-ops``.
"""

import asyncio
import os
import signal
from collections.abc import Mapping, Sequence
from contextlib import suppress
from dataclasses import dataclass

REASONS = ("host-key", "publickey", "dns", "network", "timeout", "other")
"""The classes of a refusal of ``git``, ``ssh`` or ``sops`` (DM-211)."""

SIGNS: tuple[tuple[str, tuple[bytes, ...]], ...] = (
    (
        "host-key",
        (
            b"Host key verification failed",
            b"REMOTE HOST IDENTIFICATION HAS CHANGED",
            b"host key is known for",
        ),
    ),
    (
        "publickey",
        (
            b"Permission denied (publickey",
            b"Repository not found",
            b"Load key",
            b"The key you are authenticating with has been marked as read only",
        ),
    ),
    (
        "dns",
        (
            b"Could not resolve hostname",
            b"Name or service not known",
            b"Temporary failure in name resolution",
        ),
    ),
    (
        "network",
        (
            b"Connection refused",
            b"Connection timed out",
            b"Network is unreachable",
            b"No route to host",
            b"Connection reset",
            b"Connection closed by",
            b"kex_exchange_identification",
            b"connect: ",
        ),
    ),
)
"""What OpenSSH, ``git`` and ``app.ops.connect`` say of each class, in the
order they are asked: a failed name ends in a closed connection too, so
``dns`` is asked before ``network``."""


def reason_of(stderr: bytes) -> str:
    """The class of a refusal by what the tool said; ``other`` -- none."""
    for reason, signs in SIGNS:
        if any(sign in stderr for sign in signs):
            return reason
    return "other"


@dataclass(frozen=True)
class Ran:
    code: int
    stdout: bytes


SAID_MAX = 400
"""The most of a tool's own words a failure carries (its stderr's end)."""


def said_of(stderr: bytes) -> str:
    """What the tool said, one line, its end -- of ``sops`` only, which says
    no plain text of a file it reads (DM-244 fix: ``other`` alone named no
    cause); ``git`` and ``ssh`` keep to their class (DM-211)."""
    text = " ".join(stderr.decode("utf-8", "replace").split())
    return text[-SAID_MAX:]


class OpsCommandError(Exception):
    """A command of ``git`` or ``sops`` that ended otherwise than expected;
    ``said`` -- the end of what it said."""

    def __init__(
        self, what: str, code: int | None, reason: str, said: str = ""
    ) -> None:
        ended = "timed out" if code is None else f"exit code {code}"
        tail = f": {said}" if said else ""
        super().__init__(f"{what}: {ended} ({reason}){tail}")
        self.what = what
        self.code = code
        self.reason = reason
        self.said = said


async def run(
    argv: Sequence[str],
    *,
    what: str,
    env: Mapping[str, str],
    timeout_s: float,
    stdin: bytes | None = None,
    expect: tuple[int, ...] = (0,),
) -> Ran:
    """``argv`` run to its end; its exit code and stdout. ``what`` names it in
    a failure (``git fetch``, ``sops decrypt``).

    Changed by DM-244 FIX 2: a process given no input has no stdin (``/dev/
    null``) -- the Panel writes nothing to it; a process given input is fed
    beside its reading, and a pipe it closed by ending before it read is no
    failure: its exit code decides. (Under uvloop, primer.team's loop, a
    write to the stdin of a process that has ended raised ``RuntimeError: ...
    the handler is closed`` and failed the request.)"""
    process = await asyncio.create_subprocess_exec(
        *argv,
        stdin=asyncio.subprocess.DEVNULL if stdin is None else asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        env=dict(env),
        start_new_session=True,
    )
    try:
        out, err, _ = await asyncio.wait_for(
            asyncio.gather(
                _read(process.stdout), _read(process.stderr), _feed(process, stdin)
            ),
            timeout_s,
        )
        await asyncio.wait_for(process.wait(), timeout_s)
    except TimeoutError:
        await asyncio.shield(_end(process))
        raise OpsCommandError(what, None, "timeout") from None
    except asyncio.CancelledError:
        await asyncio.shield(_end(process))
        raise
    code = process.returncode
    if code is None or code not in expect:
        # sops' own words (DM-244 fix: they hold no plain text of a file it
        # reads); git and ssh -- their class only (DM-211)
        said = said_of(err) if what.startswith("sops") else ""
        raise OpsCommandError(what, code, reason_of(err), said)
    return Ran(code, out)


CLOSED = (BrokenPipeError, ConnectionResetError, RuntimeError)
"""What writing to the stdin of a process that has ended raises: the stdlib
loop -- a broken pipe; uvloop -- ``RuntimeError`` of a closed handler."""


async def _feed(process: asyncio.subprocess.Process, data: bytes | None) -> None:
    """``data`` to the process's stdin, then its end; a process that ended
    without reading it closed the pipe -- that is no error of the Panel."""
    pipe = process.stdin
    if pipe is None or data is None:
        return
    with suppress(*CLOSED):
        pipe.write(data)
        await pipe.drain()
    with suppress(*CLOSED):
        pipe.close()
        await pipe.wait_closed()


async def _read(stream: asyncio.StreamReader | None) -> bytes:
    return b"" if stream is None else await stream.read()


async def _end(process: asyncio.subprocess.Process) -> None:
    """The group killed, the leader waited for; a group already gone is no
    error (the leader was reaped as it ended)."""
    with suppress(ProcessLookupError):
        os.killpg(process.pid, signal.SIGKILL)
    await process.wait()
