"""The values of the secrets in the Panel's base (DM-246, P1 of the gate):
AES-256-GCM, the key derived (HKDF-SHA256) from the Panel's age key -- the
file of its passport (``OPS_AGE_KEY``), the key it opens primer-ops with --
each value with a nonce of its own and bound to its server and its path
(associated data): a value laid on another path or server does not open.

A new key of the Panel opens none of them: the secrets are typed again (or
taken back from primer-ops), never guessed at."""

import os
import uuid
from dataclasses import dataclass

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from app.ops.passport import age_secret_bytes

PURPOSE = b"primer-panel: the secrets of the passports in the base, v1"
NONCE_BYTES = 12


class UnreadSecretError(Exception):
    """A value the Panel's key does not open: another key, or another path."""


@dataclass(frozen=True)
class Sealed:
    value_enc: bytes
    nonce: bytes


def key_of(age_secret: str) -> bytes:
    """The key of the base's secrets, from the Panel's age identity."""
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=PURPOSE).derive(
        age_secret_bytes(age_secret)
    )


def _bound(server: uuid.UUID, path: str) -> bytes:
    return f"{server}\n{path}".encode()


def seal(key: bytes, server: uuid.UUID, path: str, value: str) -> Sealed:
    nonce = os.urandom(NONCE_BYTES)
    sealed = AESGCM(key).encrypt(nonce, value.encode(), _bound(server, path))
    return Sealed(sealed, nonce)


def unseal(key: bytes, server: uuid.UUID, path: str, sealed: Sealed) -> str:
    try:
        plain = AESGCM(key).decrypt(
            sealed.nonce, sealed.value_enc, _bound(server, path)
        )
    except InvalidTag as error:
        raise UnreadSecretError(path) from error
    return plain.decode()
