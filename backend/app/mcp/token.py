"""An AI client's access token, comms' (DM-249).

The authorization server of the AI clients is comms 4.6's comms-auth (the
domain auth): the person signs in and grants rights on comms' page, comms
keeps the connection and signs its access tokens. The Panel's ``/mcp`` is the
resource server: this module checks such a token, every call, by itself --
comms is asked for its keys, never for a token (comms
``deploy/contract/openapi.json``, ``GET /api/v1/oauth/keys``). The form is
comms' contract, nothing more.

THE TOKEN: a JWT signed ES256. RefusedError unless ALL of:
- the header's ``alg`` is ES256 (none, HS256 -- a public key used as a
  secret --, RS256: refused before any key is looked at) and it names a
  ``kid``;
- the signature verifies with the key of that ``kid``;
- ``iss`` is ``Settings.auth_issuer`` (OAUTH_ISSUER without its trailing
  ``/``, comms ``app/auth.py``);
- ``aud`` is ``Settings.mcp_resource`` (OAUTH_RESOURCE_URL) exactly;
- ``exp`` is in the future, no leeway: comms and the Panel share a box's
  clock;
- ``iat``, ``sub``, ``client_id`` are there; ``sub`` is the id of a person
  of the Panel who is active and may connect an assistant NOW -- the grant
  ``mcp`` or the superadmin (``app.mcp.book.may_connect``): a grant revoked
  stops a token that comms gave before its revocation reached its book.
``scope`` is the rights granted, separated by spaces: the ones the Panel
knows (``SCOPES``) are kept, an unknown one dropped; none left -- the door
still opens, and every tool refuses (``app.mcp.tools``).

Every refusal is ONE ``RefusedError``, whatever failed: no oracle. The reason
goes to the log as a word -- never the token, never a claim.

THE KEYS come from comms' API, kept by the Panel's application (``Keys``):
- none at the start; the first token reads the set;
- a ``kid`` the set lacks reads it again ONCE, and not more often than
  ``KEYS_AGAIN_S`` -- else forged ``kid``s would make every call a call to
  comms; a ``kid`` still unknown is a refusal;
- comms not answering: the set held stays; with none held at all the token
  cannot be judged -- ``KeysUnavailableError``, answered 503 with ``Retry-After``
  (a 401 would send the client to sign in again for nothing).
An access token is never revoked before its ``exp`` (10 minutes in comms):
a connection revoked gets no new one -- comms' contract.
"""

import asyncio
import logging
import time
import uuid
from dataclasses import dataclass, field
from typing import NoReturn

import jwt
from jwt.algorithms import ECAlgorithm
from sqlalchemy import select

from app.access.actor import Actor
from app.access.comms import CommsOffFormError, CommsUnreachableError, oauth_keys
from app.access.models import User
from app.core.state import Core
from app.mcp.book import may_connect

logger = logging.getLogger(__name__)

ALGORITHM = "ES256"
REQUIRED = ["exp", "iat", "iss", "aud", "sub", "client_id"]
SCOPES = ("read", "act")
"""The rights of the Panel's MCP: comms-profile/types.yaml ``oauth.scopes``."""

KEYS_AGAIN_S = 60.0
"""The least time between two reads of comms' keys for an unknown ``kid``."""

RETRY_AFTER_S = 30
"""What a 503 of no keys tells the client to wait."""


class RefusedError(Exception):
    """The token does not open the door: one answer, whatever failed."""


class KeysUnavailableError(Exception):
    """No key set is held and comms gave none: the token cannot be judged."""


@dataclass(frozen=True)
class Access:
    """A token that passed: whose it is, which client, which rights."""

    actor: Actor
    client_id: str
    scopes: frozenset[str]


@dataclass
class Keys:
    """comms' keys held by one application (module docstring)."""

    keys: dict[str, object] = field(default_factory=dict)
    loaded: bool = False
    read_at: float | None = None
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)


def _refuse(reason: str) -> NoReturn:
    logger.info(
        "an AI client's token refused: %s",
        reason,
        extra={"event": "mcp.token_refused", "ctx": {"reason": reason}},
    )
    raise RefusedError(reason)


def _of(answer: dict[str, object]) -> dict[str, object]:
    """comms' published keys by ``kid``: those of ES256 on P-256 alone. A key
    of another form is left out, not refused: the set may grow kinds the
    Panel does not verify."""
    found: dict[str, object] = {}
    listed = answer.get("keys")
    for jwk in listed if isinstance(listed, list) else []:
        if not (
            isinstance(jwk, dict)
            and jwk.get("kty") == "EC"
            and jwk.get("crv") == "P-256"
            and jwk.get("alg") == ALGORITHM
            and isinstance(jwk.get("kid"), str)
            and jwk["kid"]
        ):
            continue
        try:
            found[jwk["kid"]] = ECAlgorithm.from_jwk(jwk)
        except (jwt.PyJWTError, ValueError, TypeError):
            continue
    return found


async def _key(core: Core, held: Keys, kid: str) -> object:
    """The key of ``kid``, reading the set again at most once per
    ``KEYS_AGAIN_S``. Refuses an unknown ``kid``; ``KeysUnavailableError`` when no
    set is held and comms gives none."""
    if kid in held.keys:
        return held.keys[kid]
    async with held.lock:
        if kid in held.keys:  # another call read it meanwhile
            return held.keys[kid]
        now = time.monotonic()
        if held.read_at is not None and now - held.read_at < KEYS_AGAIN_S:
            if not held.loaded:
                raise KeysUnavailableError
            _refuse("unknown_kid")
        held.read_at = now
        if core.comms is None:
            raise KeysUnavailableError
        try:
            held.keys = _of(await oauth_keys(core.comms))
            held.loaded = True
        except (CommsUnreachableError, CommsOffFormError) as error:
            logger.warning(
                "comms' keys not read: %s",
                error,
                extra={
                    "event": "mcp.keys_unavailable",
                    "ctx": {"held": len(held.keys)},
                },
            )
            if not held.loaded:
                raise KeysUnavailableError from error
        if kid not in held.keys:
            _refuse("unknown_kid")
        return held.keys[kid]


async def verify(core: Core, held: Keys, raw: str) -> Access:
    """A comms access token -> who and what; ``RefusedError`` or
    ``KeysUnavailableError`` otherwise (module docstring). Reads the person in a
    short session of its own; writes nothing."""
    try:
        header = jwt.get_unverified_header(raw)
    except jwt.PyJWTError:
        _refuse("malformed")
    if header.get("alg") != ALGORITHM:
        _refuse("algorithm")
    kid = header.get("kid")
    if not isinstance(kid, str) or not kid:
        _refuse("no_kid")
    key = await _key(core, held, kid)
    settings = core.settings
    try:
        claims = jwt.decode(
            raw,
            key,  # type: ignore[arg-type]
            algorithms=[ALGORITHM],
            audience=settings.mcp_resource,
            issuer=settings.auth_issuer,
            leeway=0,
            options={"require": REQUIRED},
        )
    except jwt.ExpiredSignatureError:
        _refuse("expired")
    except jwt.InvalidAudienceError:
        _refuse("audience")
    except jwt.InvalidIssuerError:
        _refuse("issuer")
    except jwt.MissingRequiredClaimError:
        _refuse("missing_claim")
    except jwt.PyJWTError:
        _refuse("signature_or_form")
    client_id = claims["client_id"]
    if not isinstance(client_id, str) or not client_id:
        _refuse("client_id")
    try:
        person = uuid.UUID(str(claims["sub"]))
    except ValueError:
        _refuse("subject")
    async with core.sessions() as session:
        user = await session.scalar(select(User).where(User.id == person))
        if user is None:
            _refuse("unknown_subject")
        if user.deactivated_at is not None:
            _refuse("inactive")
        if not await may_connect(session, user, settings.superadmin_telegram_id):
            _refuse("no_mcp")
    scope = claims.get("scope")
    granted = scope.split() if isinstance(scope, str) else []
    return Access(
        actor=Actor(
            user_id=user.id,
            telegram_id=user.telegram_id,
            is_superadmin=user.telegram_id == settings.superadmin_telegram_id,
        ),
        client_id=client_id,
        scopes=frozenset(name for name in granted if name in SCOPES),
    )
