"""The sign-in module of comms v4.2, as the Panel calls it.

comms vouches for who came (Telegram OpenID Connect with PKCE, its own
attempt of ten minutes); everything else -- sessions, invites, refusing a
stranger, permissions -- is the Panel's (the owner's decision of 24.11). The
contract is comms' ``deploy/INTEGRATION.md`` of ``v4.2.0`` (changed by
DM-161): section 16, the sign-in -- two calls on ``COMMS_API_URL`` with
``Authorization: Bearer <COMMS_SERVICE_TOKEN>``; section 5, the one form of
refusal and its classes; section 3a, the option ``login``.

- ``start`` -- ``{provider: telegram, redirect_uri, bot_access: true}`` ->
  ``{state, authorize_url, expires_at}``;
- ``complete`` -- ``{state, code}`` -> the result: ``provider``, ``subject``
  (the Telegram id as a string), ``verified_at``, ``telegram`` (``id``,
  names, ``bot_access_granted``).

A refusal is ``{"error": {"class", "message"}}``; the Panel reads the class,
never the message. Three outcomes besides the answer, each its exception:
``CommsRefusedError`` (a class of the contract), ``CommsUnreachableError``
(timeout, no connection) and ``CommsOffFormError`` (an answer the contract
does not describe).

Fields comms may add in a minor version are ignored; the fields the Panel
reads are checked strictly, every one present (section 16: a value that may
be ``null`` is ``null``, never absent). Times are ISO 8601 in UTC with the
offset ``+00:00``, the fraction of a second there unless it is zero (section
16); they are read by a parser of ISO 8601, not by their length.

The client is built by ``create_app`` -- one per application -- and closed
in its lifespan. ``transport`` is the seam of the tests: a stand-in of comms
by section 16, which lives in the tests only.
"""

from datetime import datetime
from typing import Literal

import httpx
from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)

START_TIMEOUT_S = 10.0
# DM-249: the keys of comms' door of the AI clients, a person's snapshot
KEYS_TIMEOUT_S = 10.0
BOOK_TIMEOUT_S = 10.0
COMPLETE_TIMEOUT_S = 30.0
"""Not less than 25 s: section 16's word for ``complete``."""

COMMS_CLASSES = frozenset(
    {
        "validation",
        "login_unknown",
        "login_expired",
        "login_replayed",
        "provider_refused",
        "provider_unavailable",
        "id_token_invalid",
        "unauthorized",
        "unavailable",
        "not_found",
    }
)
"""The classes of refusal the two routes answer (``v4.2.0``): the six of a
sign-in (section 16), the API's own -- ``validation``, ``unauthorized``,
``unavailable`` -- and ``not_found``: with the option ``login`` off, neither
route exists (section 3a; changed by DM-161)."""


class CommsRefusedError(Exception):
    def __init__(self, error_class: str) -> None:
        super().__init__(error_class)
        self.error_class = error_class


class CommsUnreachableError(Exception):
    pass


class CommsOffFormError(Exception):
    pass


class _Answer(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)


class LoginStarted(_Answer):
    state: str = Field(min_length=1)
    authorize_url: str = Field(pattern=r"^https://")
    expires_at: AwareDatetime


class TelegramPerson(_Answer):
    id: int = Field(ge=1, le=2**63 - 1, strict=True)
    first_name: str | None
    last_name: str | None
    username: str | None
    photo_url: str | None
    bot_access_granted: bool = Field(strict=True)

    @field_validator("photo_url")
    @classmethod
    def _https(cls, value: str | None) -> str | None:
        if value is not None and not value.startswith("https://"):
            raise ValueError("photo_url is https only")
        return value


class LoginResult(_Answer):
    provider: Literal["telegram"]
    subject: str
    verified_at: AwareDatetime
    telegram: TelegramPerson

    @model_validator(mode="after")
    def _subject_is_the_id(self) -> "LoginResult":
        if self.subject != str(self.telegram.id):
            raise ValueError("subject is not telegram.id")
        return self


class _Refusal(_Answer):
    error_class: str = Field(alias="class")


class _RefusalBody(_Answer):
    error: _Refusal


class CommsClient:
    """Calls of the Panel to comms' sign-in module."""

    def __init__(
        self,
        api_url: str,
        service_token: str,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._client = httpx.AsyncClient(
            base_url=api_url,
            headers={"Authorization": f"Bearer {service_token}"},
            transport=transport,
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    @property
    def http(self) -> httpx.AsyncClient:
        """The client to comms with the service token (DM-249: the door's
        keys and the book, ``oauth_keys`` and ``put_person``)."""
        return self._client

    async def _post(self, path: str, body: dict[str, object], limit_s: float) -> bytes:
        try:
            response = await self._client.post(path, json=body, timeout=limit_s)
        except httpx.TimeoutException as error:
            raise CommsUnreachableError(f"{path}: no answer in {limit_s} s") from error
        except httpx.TransportError as error:
            raise CommsUnreachableError(f"{path}: {type(error).__name__}") from error
        if response.status_code == 200:
            return response.content
        try:
            refusal = _RefusalBody.model_validate_json(response.content)
        except ValidationError as error:
            raise CommsOffFormError(
                f"{path}: {response.status_code} off the form"
            ) from error
        if refusal.error.error_class not in COMMS_CLASSES:
            raise CommsOffFormError(
                f"{path}: unknown class {refusal.error.error_class!r}"
            )
        raise CommsRefusedError(refusal.error.error_class)

    async def start(self, redirect_uri: str) -> LoginStarted:
        body: dict[str, object] = {
            "provider": "telegram",
            "redirect_uri": redirect_uri,
            "bot_access": True,
        }
        raw = await self._post("/api/v1/login/start", body, START_TIMEOUT_S)
        try:
            return LoginStarted.model_validate_json(raw)
        except ValidationError as error:
            raise CommsOffFormError("start: the answer is off the form") from error

    async def complete(self, state: str, code: str) -> LoginResult:
        body: dict[str, object] = {"state": state, "code": code}
        raw = await self._post("/api/v1/login/complete", body, COMPLETE_TIMEOUT_S)
        try:
            return LoginResult.model_validate_json(raw)
        except ValidationError as error:
            raise CommsOffFormError("complete: the answer is off the form") from error


# DM-249: comms 4.6's door of the AI clients (its deploy/contract/openapi.json):
# the published keys its access tokens are signed with, and a person's
# snapshot in its address book -- the door signs in only a person of the
# book and gives only the rights of the roles of their snapshot.

KEYS_PATH = "/api/v1/oauth/keys"
BOOK_PATH = "/api/v1/recipients/"
# A snapshot comms does not apply because it holds one as new or newer
# (``stale_snapshot``), the same version otherwise (``conflict``), or the
# person forgotten (``recipient_deleted``): 409 and the class -- the next
# round sends a newer one.
BOOK_REFUSALS = frozenset({"stale_snapshot", "conflict", "recipient_deleted"})


async def _call(
    client: httpx.AsyncClient,
    method: str,
    path: str,
    body: dict[str, object] | None,
    limit_s: float,
) -> httpx.Response:
    try:
        return await client.request(method, path, json=body, timeout=limit_s)
    except httpx.TimeoutException as error:
        raise CommsUnreachableError(f"{path}: no answer") from error
    except httpx.TransportError as error:
        raise CommsUnreachableError(f"{path}: {type(error).__name__}") from error


async def oauth_keys(comms: "CommsClient") -> dict[str, object]:
    """comms' published keys, a JWK Set; ``CommsUnreachableError`` or
    ``CommsOffFormError`` when there is none to read."""
    response = await _call(comms.http, "GET", KEYS_PATH, None, KEYS_TIMEOUT_S)
    if response.status_code != 200:
        raise CommsOffFormError(f"{KEYS_PATH}: {response.status_code}")
    try:
        found = response.json()
    except ValueError as error:
        raise CommsOffFormError(f"{KEYS_PATH}: not JSON") from error
    if not isinstance(found, dict) or not isinstance(found.get("keys"), list):
        raise CommsOffFormError(f"{KEYS_PATH}: no keys")
    return found


async def put_person(
    comms: "CommsClient", person: str, snapshot: dict[str, object]
) -> str | None:
    """A person's snapshot into comms' book: ``None`` -- applied; the class of
    a 409 (``BOOK_REFUSALS``) -- not applied, a newer one will be. Anything
    else raises."""
    path = BOOK_PATH + person
    response = await _call(comms.http, "PUT", path, snapshot, BOOK_TIMEOUT_S)
    if response.status_code == 200:
        return None
    if response.status_code == 409:
        try:
            refusal = response.json()["error"]["class"]
        except (ValueError, KeyError, TypeError) as error:
            raise CommsOffFormError(f"{path}: 409 off the form") from error
        if refusal in BOOK_REFUSALS:
            return str(refusal)
    raise CommsOffFormError(f"{path}: {response.status_code}")


def seconds_until(moment: datetime, now: datetime) -> int:
    """Whole seconds from ``now`` to ``moment``, never below one."""
    return max(1, int((moment - now).total_seconds()))
