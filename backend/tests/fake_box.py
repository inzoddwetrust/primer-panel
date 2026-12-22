"""A stand-in box for the tests of the agent's paths (DM-153).

It holds an ed25519 pair (``cryptography``), registers by a one-time token
and signs every request as contract 4 says: ``signing_string`` of
``pridem.protocol`` -- the method, the path, the time and the SHA-256 of the
body -- with its private key, base64. Its messages are the models of
contract 4 dumped to JSON, or bytes as a test writes them.

A test spoils one part of a request at a time: the signature, the body, the
time, the box, the version.
"""

import base64
import json
import time
from collections.abc import Mapping
from dataclasses import dataclass, field

import httpx2
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from fastapi.testclient import TestClient
from pridem.events import Json
from pridem.protocol import (
    BOX_HEADER,
    PROTOCOL_HEADER,
    SIGNATURE_HEADER,
    TIME_HEADER,
    signing_string,
)
from pydantic import BaseModel

AGENT = "/agent/v1"
# DM-241: the age key a box registers with -- a public key, no secret of
# anyone; a test whose box decrypts its passport gives its own (ops_side)
BOX_AGE = "age1szz6rye67mfdkkcjwxrwugk45tx6rn9v98xss4lj52nuadz5kp7q8pm3hl"

# A run of the box, as its journal and history/ hold it (contract 2, DM-137).
RUN_ID = "2026-11-24T12:00:00Z-ab12"


def header_line(
    run_id: str = RUN_ID, verb: str = "status", command: str | None = None
) -> dict[str, object]:
    """Changed by DM-196: with the Panel's ``command`` when given (DM-138)."""
    line: dict[str, object] = {
        "event": "header",
        "seq": 1,
        "at": "2026-11-24T12:00:00.000Z",
        "run_id": run_id,
        "verb": verb,
        "mode": "status",
        "args": {},
        "actor": {"type": "engineer", "via": "local"},
        "started": "2026-11-24T12:00:00Z",
        "composition_before": {"pridem": "0.1.8"},
    }
    if command is not None:
        line["command"] = command
    return line


def log_line(seq: int) -> dict[str, object]:
    return {
        "event": "log",
        "seq": seq,
        "at": f"2026-11-24T12:00:{seq:02d}.000Z",
        "phase": "main",
        "stack": "alpha",
        "name": "build",
        "stream": "stdout",
        "line": f"line {seq}",
    }


def finished_line(seq: int) -> dict[str, object]:
    return {
        "event": "run_finished",
        "seq": seq,
        "at": f"2026-11-24T12:00:{seq:02d}.000Z",
        "exit_code": 0,
        "result": "green",
    }


def verdict(run_id: str = RUN_ID, command: str | None = None) -> dict[str, Json]:
    """A verdict of v0.1.9's form, written out; with ``command`` -- v0.1.10's
    (DM-138; changed by DM-196)."""
    found: dict[str, Json] = {
        "schema": 1,
        "run_id": run_id,
        "verb": "status",
        "args": {},
        "actor": {"type": "engineer", "via": "local"},
        "started": "2026-11-24T12:00:00Z",
        "finished": "2026-11-24T12:00:05Z",
        "exit_code": 0,
        "result": "green",
        "composition_before": {"pridem": "0.1.8"},
        "composition_after": {"pridem": "0.1.8"},
        "steps": [],
        "report": {"failures": [], "incomplete": []},
    }
    if command is not None:
        found["command"] = command
    return found


@dataclass
class FakeBox:
    client: TestClient
    key: Ed25519PrivateKey = field(default_factory=Ed25519PrivateKey.generate)
    box_id: str | None = None
    age_public: str = BOX_AGE

    @property
    def public(self) -> str:
        raw = self.key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
        return base64.b64encode(raw).decode()

    def sign(self, message: bytes) -> str:
        return base64.b64encode(self.key.sign(message)).decode()

    def register(self, token: str, protocol: str = "1") -> httpx2.Response:
        """Changed by DM-241, by the dispatcher's word: the token is of one
        server, made by its passport -- the box names no server, role nor
        repository; it brings its age key."""
        body = {
            "token": token,
            "machine_version": "0.1.8",
            "box_key_public": self.public,
            "age_key_public": self.age_public,
        }
        response = self.request(
            "POST",
            f"{AGENT}/register",
            json.dumps(body).encode(),
            {PROTOCOL_HEADER: protocol, "Content-Type": "application/json"},
        )
        if response.status_code == 201:
            self.box_id = response.json()["box_id"]
        return response

    def headers(
        self,
        method: str,
        path: str,
        body: bytes,
        *,
        at: int | None = None,
        protocol: str = "1",
        box: str | None = None,
    ) -> dict[str, str]:
        moment = int(time.time()) if at is None else at
        signed = signing_string(method, path, moment, body).encode()
        return {
            BOX_HEADER: box if box is not None else (self.box_id or ""),
            TIME_HEADER: str(moment),
            SIGNATURE_HEADER: self.sign(signed),
            PROTOCOL_HEADER: protocol,
            "Content-Type": "application/json",
        }

    def upload(
        self, path: str, body: bytes, sha256: str | None = None
    ) -> httpx2.Response:
        """DM-228: a file of a backup, ``PUT`` as the machine sends it -- signed
        by the sha256 it declares (``X-Pridem-Content-Sha256``), not by the
        body; ``sha256`` -- one declared otherwise than the body's."""
        import hashlib

        from pridem.protocol import CONTENT_SHA256_HEADER

        digest = sha256 or hashlib.sha256(body).hexdigest()
        full = AGENT + path
        moment = int(time.time())
        signed = signing_string("PUT", full, moment, b"", digest=digest).encode()
        headers = {
            BOX_HEADER: self.box_id or "",
            TIME_HEADER: str(moment),
            SIGNATURE_HEADER: self.sign(signed),
            PROTOCOL_HEADER: "1",
            CONTENT_SHA256_HEADER: digest,
            "Content-Type": "application/octet-stream",
        }
        return self.request("PUT", full, body, headers)

    def send(
        self,
        method: str,
        path: str,
        message: BaseModel | Mapping[str, object] | bytes | None = None,
        **spoil: object,
    ) -> httpx2.Response:
        """A signed request of the box; ``spoil`` changes a header after the
        signing (``signature``, ``time``, ``box``, ``protocol``) or the body
        (``body``), or signs at another moment (``at``)."""
        if isinstance(message, BaseModel):
            body = message.model_dump_json(by_alias=True).encode()
        elif isinstance(message, Mapping):
            body = json.dumps(dict(message)).encode()
        else:
            body = message or b""
        full = AGENT + path
        at = spoil.get("at")
        headers = self.headers(
            method, full, body, at=at if isinstance(at, int) else None
        )
        for name, header in (
            ("signature", SIGNATURE_HEADER),
            ("time", TIME_HEADER),
            ("box", BOX_HEADER),
            ("protocol", PROTOCOL_HEADER),
        ):
            if name in spoil:
                value = spoil[name]
                if value is None:
                    headers.pop(header)
                else:
                    headers[header] = str(value)
        sent = spoil.get("body", body)
        assert isinstance(sent, bytes)
        return self.request(method, full, sent, headers)

    def request(
        self, method: str, path: str, body: bytes, headers: dict[str, str]
    ) -> httpx2.Response:
        """As a box sends it: no ``Origin`` -- a box is no browser, whatever
        the test's client carries by default. Changed by DM-249: Starlette's
        TestClient runs on httpx2 once `mcp` brings it -- its answer is
        httpx2's."""
        built = self.client.build_request(method, path, content=body, headers=headers)
        built.headers.pop("origin", None)
        response: httpx2.Response = self.client.send(built)
        return response
