"""The one lock of the Panel's clone of ``primer-ops`` (DM-211): a Postgres
advisory lock, in every process of the Panel. Moved out of the passport's
router by DM-246: the passports' background work takes it too."""

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from app.core.errors import ErrorClass, PanelError
from app.core.state import Core

logger = logging.getLogger(__name__)

LOCK_KEY = 158_001
"""The Postgres advisory lock of the Panel's clone of ``primer-ops``."""
TRY_LOCK = text("SELECT pg_try_advisory_lock(:k)")
UNLOCK = text("SELECT pg_advisory_unlock(:k)")
OPS_WAIT_S = 10.0
"""How long a request waits for the lock of ``primer-ops`` (DM-211)."""
OPS_POLL_S = 0.2


@asynccontextmanager
async def ops_lock(core: Core) -> AsyncIterator[None]:
    """One operation on the clone at a time, in every process of the Panel
    (changed by DM-211): the lock is tried on a short connection of its own,
    again every ``OPS_POLL_S`` until ``OPS_WAIT_S`` -- a request that waits
    holds no connection of the pool -- then ``primer-ops is busy`` (503, the
    log line ``ops.busy``). The connection that took it holds it to the end;
    the unlock is shielded from a cancellation, and a connection whose unlock
    failed is invalidated: Postgres frees the lock of a session that ends, so
    it never goes back to the pool held."""
    engine = core.engine.execution_options(isolation_level="AUTOCOMMIT")
    loop = asyncio.get_running_loop()
    deadline = loop.time() + OPS_WAIT_S
    while True:
        connection = await engine.connect()
        try:
            got = await connection.scalar(TRY_LOCK, {"k": LOCK_KEY})
        except BaseException:
            await asyncio.shield(connection.close())
            raise
        if got:
            break
        await connection.close()
        if loop.time() >= deadline:
            logger.warning(
                "primer-ops is busy",
                extra={"event": "ops.busy", "ctx": {"waited_s": OPS_WAIT_S}},
            )
            raise PanelError(ErrorClass.UNAVAILABLE, "primer-ops is busy")
        await asyncio.sleep(OPS_POLL_S)
    try:
        yield
    finally:
        await asyncio.shield(_unlock(connection))


async def _unlock(connection: AsyncConnection) -> None:
    try:
        await connection.execute(UNLOCK, {"k": LOCK_KEY})
    except Exception:
        await connection.invalidate()
    await connection.close()
