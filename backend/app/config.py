"""Settings of the running backend, read from the environment at start.

Every field is required and non-empty; a missing or unknown one stops the
start with its name; ``SUPERADMIN_TELEGRAM_ID`` is a positive Telegram id.
``PRIMER_RELEASE`` and ``PRIMER_COMMIT`` are build arguments the image turns
into its environment (contract 3 rule 19).
``DATABASE_URL`` and ``REDIS_URL`` carry passwords: ``SecretStr`` shows them as
stars in every repr, ``hide_input_in_errors`` keeps the input of every variable
out of the text of an error (DM-396).

``DOMAIN_FRONTEND`` and ``DOMAIN_API`` are the hosts of the passport's
``domains.frontend`` and ``domains.api``: host names, no scheme, port or path.
Sign-in returns the browser to the API's host and sends it on to the
frontend's (DM-150).

``COMMS_API_URL`` and ``COMMS_SERVICE_TOKEN`` -- the sign-in module of comms
-- are seams ``from: comms`` (DM-160): on a box the compose file asks both.
Here they stay optional, both or neither (DM-212): an application without
them -- a test's -- answers sign-in ``unavailable``.

``OPS_REPO`` -- the address of ``primer-ops``, where the passports of the
boxes live (DM-158): ``ssh://git@ssh.github.com:443/<owner>/<repo>.git``, the
one GitHub host the Panel holds the keys of (its way out is port 443), or
``file://`` -- anything else stops the start, as the machine refuses an ops
repository off its pinned hosts (``ops_key:host-unpinned``). Its two keys --
the write key and the Panel's age key -- are files, not variables
(``app.ops.repo.OpsPlaces``).

``OPS_OWNER_AGE`` -- the owner's public age key (DM-241): a passport the Panel
makes is encrypted for the Panel's key and this one; the box's key is added
when it registers.

There is no module-level instance: ``create_app`` builds one and hands it to
the request through ``app.core.state`` (the owner's decision of 24.11: the
blank's form, no global singletons).
"""

import re

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.editions import EDITIONS

AGE_PUBLIC = r"^age1[02-9ac-hj-np-z]{58}$"
"""An age public key: ``age1`` and 58 signs of bech32."""
OPS_ADDRESS = re.compile(
    r"ssh://git@ssh\.github\.com:443/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+\.git"
    r"|file:///[^\s]+"
)
"""The addresses of ``primer-ops`` the Panel takes (DM-158)."""

_HOST = re.compile(
    r"^(?=.{1,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)+$"
)


class Settings(BaseSettings):
    """The environment of the app container."""

    model_config = SettingsConfigDict(
        populate_by_name=True, extra="ignore", hide_input_in_errors=True
    )

    edition: str = Field(validation_alias="EDITION", min_length=1)
    release: str = Field(validation_alias="PRIMER_RELEASE", min_length=1)
    commit: str = Field(validation_alias="PRIMER_COMMIT", min_length=1)
    database_url: SecretStr = Field(validation_alias="DATABASE_URL", min_length=1)
    redis_url: SecretStr = Field(validation_alias="REDIS_URL", min_length=1)
    # The Telegram id of the Panel's one superadmin: a param of the Panel's
    # passport (PRIMER-PANEL-TZ-1 section 3); not a secret.
    superadmin_telegram_id: int = Field(
        validation_alias="SUPERADMIN_TELEGRAM_ID", gt=0, le=2**63 - 1
    )
    domain_frontend: str = Field(validation_alias="DOMAIN_FRONTEND")
    domain_api: str = Field(validation_alias="DOMAIN_API")
    # DM-249: the host of comms' door of the AI clients (comms-auth): the
    # `iss` of their access tokens is https://<it> (the option oauth is
    # required: every box of the Panel has it)
    domain_auth: str = Field(validation_alias="DOMAIN_AUTH")
    comms_api_url: str | None = Field(default=None, validation_alias="COMMS_API_URL")
    comms_service_token: SecretStr | None = Field(
        default=None, validation_alias="COMMS_SERVICE_TOKEN"
    )
    ops_repo: str = Field(validation_alias="OPS_REPO", min_length=1)
    ops_owner_age: str = Field(validation_alias="OPS_OWNER_AGE", pattern=AGE_PUBLIC)
    # DM-228: the backup server (SFTP) -- the Panel's alone. The compose file
    # asks every one of them (contract 3 rule 18, ${VAR:?}); a value left empty
    # is "not set": a backup offered is answered 503 in words, the manual way
    # stays (changed by DM-228 fix: by an empty value, not a variable left out)
    backup_host: str = Field(default="", validation_alias="BACKUP_HOST")
    backup_user: str = Field(default="", validation_alias="BACKUP_USER")
    backup_port: int = Field(default=22, validation_alias="BACKUP_PORT", ge=1, le=65535)
    # the host's public key, one line of known_hosts' form ("ssh-ed25519 AAAA..."):
    # a host without it is never trusted
    backup_host_key: str = Field(default="", validation_alias="BACKUP_HOST_KEY")
    # DM-235: the Panel's GitHub app (the option `github` of its passport): the
    # flag of the option and the app's number -- off, the number is the
    # machine's literal and the Panel reads GitHub as before (app.github);
    # the app's private key is a file (/run/panel/github-app.key), no variable
    github_app: bool = Field(default=False, validation_alias="GITHUB_APP")
    github_app_id: str = Field(default="", validation_alias="GITHUB_APP_ID")

    @field_validator("backup_port", mode="before")
    @classmethod
    def _backup_port(cls, value: object) -> object:
        """An empty port is the default one (DM-228 fix: the backup server is
        "not set" by its empty values, never by a variable left out)."""
        return 22 if value in ("", None) else value

    @field_validator("ops_repo")
    @classmethod
    def _ops_address(cls, value: str) -> str:
        if not OPS_ADDRESS.fullmatch(value):
            raise ValueError(
                "OPS_REPO is ssh://git@ssh.github.com:443/<owner>/<repo>.git "
                "or file://<path>: the Panel holds the keys of no other host"
            )
        return value

    @field_validator("domain_frontend", "domain_api", "domain_auth")
    @classmethod
    def _host_name(cls, value: str) -> str:
        if not _HOST.fullmatch(value):
            raise ValueError(f"{value!r} is not a host name: no scheme, port or path")
        return value

    @field_validator("comms_api_url")
    @classmethod
    def _comms_url(cls, value: str | None) -> str | None:
        if value is not None and not re.fullmatch(r"https?://[^\s/?#]+/?", value):
            raise ValueError("COMMS_API_URL is the origin of comms' API, http(s)")
        return value

    @model_validator(mode="after")
    def _comms_whole(self) -> "Settings":
        """Both seams of comms' sign-in or neither: one alone turned the
        sign-in off without a word (DM-212)."""
        if (self.comms_api_url is None) != (self.comms_service_token is None):
            raise ValueError(
                "COMMS_API_URL and COMMS_SERVICE_TOKEN go together: both or neither"
            )
        return self

    @property
    def frontend_origin(self) -> str:
        return f"https://{self.domain_frontend}"

    @property
    def api_origin(self) -> str:
        return f"https://{self.domain_api}"

    @property
    def auth_issuer(self) -> str:
        """The `iss` of an AI client's access token: OAUTH_ISSUER, the root of
        the domain auth, without its trailing `/` (comms app/auth.py)."""
        return f"https://{self.domain_auth}"

    @property
    def mcp_resource(self) -> str:
        """The `aud` of an AI client's access token: OAUTH_RESOURCE_URL, the
        Panel's /mcp on the domain api."""
        return f"https://{self.domain_api}/mcp"

    @property
    def comms_connected(self) -> bool:
        return bool(self.comms_api_url) and self.comms_service_token is not None

    @field_validator("edition")
    @classmethod
    def _known_edition(cls, value: str) -> str:
        if value not in EDITIONS:
            raise ValueError(
                f"EDITION {value!r} is not one of {sorted(EDITIONS)} of this backend"
            )
        return value
