"""The Panel's GitHub app (DM-235): a JWT of its key, the installation of a
repository, a pass for that repository alone, and a question of GraphQL.

GitHub's own words, followed here (docs.github.com):

- the JWT: RS256 of the app's private key, ``iss`` -- the app's number,
  ``iat`` a minute in the past (the clocks drift), ``exp`` no more than ten
  minutes ahead -- nine here ("Generating a JSON Web Token (JWT) for a GitHub
  App"). A JWT GitHub does not take is 401, the same for a wrong key and for
  a clock too far off: its documentation names no other answer, so the Panel
  says one thing of both -- ``app-refused``;
- ``GET /repos/{owner}/{repo}/installation`` with the JWT: the installation
  that holds the repository; 404 -- the app is not installed on it (or not on
  its account) ("REST API endpoints for GitHub Apps");
- ``POST /app/installations/{id}/access_tokens`` with ``repositories`` and
  ``permissions``: a pass for those repositories alone with those
  permissions, for an hour -- ``token`` and ``expires_at`` ("Generating an
  installation access token for a GitHub App");
- a repository renamed: GitHub answers 301 to its old name ("Best practices
  for using the REST API": follow redirects) -- the Panel does not follow it:
  the name in the project's list would lead to a repository not in it
  (``repo-moved``); GraphQL is asked with ``followRenames: false``;
- the limit of requests: 403 or 429 with ``x-ratelimit-remaining: 0``
  ("Rate limits for the REST API") -- ``github-limited``;
- GraphQL at its limits ("Rate limits and query limits for the GraphQL API"):
  the primary -- 200, ``errors`` in the body, ``x-ratelimit-remaining: 0``;
  the secondary -- 200 or 403, its message (``retry-after`` maybe) -- both
  ``github-limited``. Other ``errors`` (changed by FIX DM-235): the
  repository GitHub itself says is not there (``type: NOT_FOUND`` on
  ``repository``) -- ``repo-absent``; any other with no repository --
  ``github-down``, which keeps the last reading.

The pass is kept in the process' memory alone, until five minutes before its
end; a 401 with it -- it is dropped and asked again, once. Nothing here
writes a key, a JWT or a pass to a log: the refusals carry their code alone.
"""

import time
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import jwt

KEY_FILE = Path("/run/panel/github-app.key")
"""The app's private key: the file the machine mounts (``asked`` with ``file``)."""
API = "https://api.github.com"
TIMEOUT_S = 5.0
EARLY = timedelta(minutes=5)
"""A pass is taken anew this long before GitHub ends it."""
JWT_BACK_S = 60
JWT_AHEAD_S = 9 * 60

TRANSPORT: httpx.AsyncBaseTransport | None = None
"""The seam of the tests: GitHub answered by its documentation's forms."""

GRAPHQL_TAGS = """
query($owner: String!, $name: String!, $branch: String!, $withBranch: Boolean!,
      $running: String!, $withRunning: Boolean!) {
  repository(owner: $owner, name: $name, followRenames: false) {
    refs(refPrefix: "refs/tags/", first: 100,
         orderBy: {field: TAG_COMMIT_DATE, direction: DESC}) {
      nodes {
        name
        target {
          __typename
          ... on Commit { committedDate }
          ... on Tag { tagger { date } target { ... on Commit { committedDate } } }
        }
      }
    }
    branch: ref(qualifiedName: $branch) @include(if: $withBranch) {
      target { ... on Commit { oid committedDate } }
    }
    running: object(expression: $running) @include(if: $withRunning) {
      ... on Commit { committedDate }
    }
  }
}
"""
"""The tags with the date each was set (an annotated tag's own; a light
tag's -- its commit's) and its commit's date, the branch's newest commit, the
date of the commit that runs -- one question ("GraphQL API: Objects --
Repository, Ref, Tag, Commit")."""


class RefusedError(Exception):
    """GitHub did not give what was asked: ``code`` says why, in a word."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass
class Pass:
    """A pass of one repository: its value is never shown (``repr``)."""

    token: str = field(repr=False)
    ends: datetime


LIMIT_TYPES = ("RATE_LIMITED", "RATE_LIMIT")
"""The ``type`` of an error of GraphQL at its limit."""


def _said_limit(text: object) -> bool:
    return isinstance(text, str) and "rate limit" in text.lower()


def _limited(answer: httpx.Response) -> bool:
    if answer.status_code not in (403, 429):
        return False
    if answer.headers.get("x-ratelimit-remaining") == "0":
        return True
    if "retry-after" in answer.headers:
        return True
    try:
        body = answer.json()
    except ValueError:
        return False
    return isinstance(body, dict) and _said_limit(body.get("message"))


def _errors_of(answer: httpx.Response, data: object) -> None:
    """The refusal a 200 of GraphQL carries in its ``errors``; none -- the
    answer is read (a repository with an error beside it too)."""
    errors = data.get("errors") if isinstance(data, dict) else None
    if not isinstance(errors, list) or not errors:
        return
    said = [e for e in errors if isinstance(e, dict)]
    if (
        answer.headers.get("x-ratelimit-remaining") == "0"
        or "retry-after" in answer.headers
        or any(
            e.get("type") in LIMIT_TYPES or _said_limit(e.get("message")) for e in said
        )
    ):
        raise RefusedError("github-limited")
    found = data.get("data") if isinstance(data, dict) else None
    if isinstance(found, dict) and isinstance(found.get("repository"), dict):
        return
    if any(
        e.get("type") == "NOT_FOUND"
        and isinstance(e.get("path"), list)
        and e["path"][:1] == ["repository"]
        for e in said
    ):
        raise RefusedError("repo-absent")
    raise RefusedError("github-down")


def _refusal(answer: httpx.Response, *, absent: str) -> RefusedError:
    """The refusal of an answer that is not 2xx."""
    if answer.status_code in (301, 302, 307, 308):
        return RefusedError("repo-moved")
    if _limited(answer):
        return RefusedError("github-limited")
    if answer.status_code == 404:
        return RefusedError(absent)
    if answer.status_code in (401, 403):
        return RefusedError("app-refused")
    return RefusedError("github-down")


@dataclass
class GitHubApp:
    """The Panel's app: its number and the file of its key."""

    app_id: str
    key_file: Path = KEY_FILE
    passes: dict[str, Pass] = field(default_factory=dict)
    page: str | None = None

    def _jwt(self) -> str:
        if not self.app_id.isdigit():
            raise RefusedError("app-refused")
        try:
            key = self.key_file.read_text(encoding="utf-8")
        except OSError as error:
            raise RefusedError("app-refused") from error
        now = int(time.time())
        claims = {"iat": now - JWT_BACK_S, "exp": now + JWT_AHEAD_S, "iss": self.app_id}
        try:
            return jwt.encode(claims, key, algorithm="RS256")
        except (ValueError, TypeError, jwt.PyJWTError) as error:
            raise RefusedError("app-refused") from error

    async def _ask(
        self,
        method: str,
        path: str,
        bearer: str,
        body: dict[str, object] | None = None,
    ) -> httpx.Response:
        try:
            async with httpx.AsyncClient(
                base_url=API,
                timeout=TIMEOUT_S,
                trust_env=True,
                follow_redirects=False,
                transport=TRANSPORT,
            ) as client:
                return await client.request(
                    method,
                    path,
                    json=body,
                    headers={
                        "Accept": "application/vnd.github+json",
                        "Authorization": f"Bearer {bearer}",
                        "X-GitHub-Api-Version": "2022-11-28",
                    },
                )
        except httpx.HTTPError as error:
            raise RefusedError("github-down") from error

    async def install_page(self) -> str | None:
        """The app's page on GitHub, where its Install is (``GET /app``)."""
        if self.page is None:
            answer = await self._ask("GET", "/app", self._jwt())
            url = answer.json().get("html_url") if answer.status_code == 200 else None
            self.page = url if isinstance(url, str) else None
        return self.page

    async def pass_of(self, repo: str) -> Pass:
        """A pass of ``repo`` (``owner/name``) alone, ``contents: read``."""
        kept = self.passes.get(repo.lower())
        if kept is not None and kept.ends - EARLY > datetime.now(UTC):
            return kept
        token = self._jwt()
        found = await self._ask("GET", f"/repos/{repo}/installation", token)
        if found.status_code != 200:
            raise _refusal(found, absent="app-absent")
        installation = found.json().get("id")
        name = repo.split("/", 1)[1]
        given = await self._ask(
            "POST",
            f"/app/installations/{installation}/access_tokens",
            token,
            {"repositories": [name], "permissions": {"contents": "read"}},
        )
        if given.status_code != 201:
            raise _refusal(given, absent="app-absent")
        data = given.json()
        made = Pass(
            token=str(data["token"]),
            ends=datetime.fromisoformat(str(data["expires_at"]).replace("Z", "+00:00")),
        )
        self.passes[repo.lower()] = made
        return made

    async def graphql(self, repo: str, variables: dict[str, object]) -> object:
        """The question ``GRAPHQL_TAGS`` of ``repo`` with its pass; a pass
        GitHub no longer takes -- dropped and asked anew, once."""
        for attempt in (1, 2):
            given = await self.pass_of(repo)
            answer = await self._ask(
                "POST",
                "/graphql",
                given.token,
                {"query": GRAPHQL_TAGS, "variables": variables},
            )
            if answer.status_code == 401 and attempt == 1:
                self.passes.pop(repo.lower(), None)
                continue
            if answer.status_code != 200:
                raise _refusal(answer, absent="repo-absent")
            try:
                data: object = answer.json()
            except ValueError as error:
                raise RefusedError("github-down") from error
            _errors_of(answer, data)
            return data
        raise RefusedError("app-refused")
