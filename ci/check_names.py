"""No name of a product the Panel serves is anywhere in its repository.

    python ci/check_names.py              check, print every place
    python ci/check_names.py --selftest   planted names must be found

The owner's rule of 29.11 (DM-229): the Panel is a tool for any product, not
the panel of one -- no name of a product, a service, a server or a branch in
its interface, texts, code, comments, tests or fixtures; names come only as
data. This fence holds the names the owner named: it knows them by the sha256
of each word, so the fence itself names none of them.

A word is a run of letters and digits (case aside): ``envelope`` is one word
and not a name it holds; ``x-name``, ``x_name``, ``x.name`` each hold ``name``.
Every file git tracks (or would) is read; a file that is not UTF-8 text is passed.

The Panel's own composition is not a product it serves: its dependency comms
and the organisation of its repository are named where the Panel is made of
them -- ``EXEMPT``, a file with the words it may hold, nothing wider.
"""

import argparse
import hashlib
import re
import subprocess
import sys
import tempfile
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# sha256 of each name, in lower case (the owner's list of 29.11).
NAMES: frozenset[str] = frozenset(
    {
        "cd1e45e8b94d27b2562ab5ae45b4bff61e2bc89d9ca4ffe117e70aa5ac8ef1eb",
        "cb8b8313090060e7ca4f74d9747395762b14fb731ed2cd6ad8a224095435662e",
        "8ccb033c0e48b27ff91e1ab948367e3bbc6921487c97624ed7ad064025e3dc99",
        "df384ae97c77ad3001626aab01f2eb2aad176448109165df1d64c57b7091cd1c",
        "9bb9447a72ccc6cd749c62d30deeb158bcc0f14643ca94f8173be520b6df6788",
    }
)

# How many names the owner named (29.11): a hash lost is a name let through.
OWNERS_NAMES = 5

# The Panel's own composition: a file, and the sha256 of the words of NAMES
# it may hold -- the organisation on GitHub of the Panel's dependency comms,
# where the Panel names comms' repository.
OWN_ORGANISATION = "9bb9447a72ccc6cd749c62d30deeb158bcc0f14643ca94f8173be520b6df6788"
EXEMPT: Mapping[str, frozenset[str]] = {
    "primer.yaml": frozenset({OWN_ORGANISATION}),
    "primer.lock": frozenset({OWN_ORGANISATION}),
    ".github/workflows/ci.yml": frozenset({OWN_ORGANISATION}),
    # the probe that the Panel's primer.yaml names its comms (DM-160)
    "backend/tests/test_probe_dm_160.py": frozenset({OWN_ORGANISATION}),
}

WORD = re.compile(r"[a-z0-9]+")


def digest(word: str) -> str:
    return hashlib.sha256(word.encode()).hexdigest()


def found_in(text: str, names: frozenset[str], allowed: frozenset[str]) -> list[str]:
    """The words of ``text`` whose sha256 is in ``names`` and not ``allowed``."""
    hits: list[str] = []
    for line, content in enumerate(text.splitlines(), start=1):
        for word in WORD.findall(content.lower()):
            hashed = digest(word)
            if hashed in names and hashed not in allowed:
                hits.append(f"{line}: {word}")
    return hits


def tracked(root: Path) -> list[str]:
    """What git tracks, and what it would (a new file of a delivery not yet
    committed): ``.gitignore`` decides, as for the commit."""
    listing = ["ls-files", "-z", "--cached", "--others", "--exclude-standard"]
    answer = subprocess.run(  # noqa: S603 -- git, with no input of anyone's
        ["git", "-C", str(root), *listing],  # noqa: S607 -- git on the PATH
        capture_output=True,
        check=True,
    )
    return [name for name in answer.stdout.decode().split("\0") if name]


def problems(
    root: Path,
    files: Iterable[str],
    names: frozenset[str] = NAMES,
    exempt: Mapping[str, frozenset[str]] = EXEMPT,
) -> list[str]:
    out: list[str] = []
    read = 0
    for name in files:
        path = root / name
        if not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue  # not text: an image, a wheel
        read += 1
        allowed = exempt.get(name, frozenset())
        out += [f"{name}:{hit}" for hit in found_in(text, names, allowed)]
    if read == 0:
        out.append("no file read: a fence that reads nothing proves nothing")
    return out


def selftest() -> int:
    """Planted names are found, in every form of a word; the pair -- a word
    that holds one inside it, and an exempt word in its file, are not."""
    names = frozenset({digest("acme"), digest("orgx")})
    exempt = {"own.yaml": frozenset({digest("orgx")})}
    planted = {
        "a.py": "server = 'acme-test'\n",
        "b.ts": "// translated from ACME's client\n",
        "c.md": "the acme_storage\n",
        "own.yaml": "repo: git@github.com:orgx-one/dep.git\nname: acme\n",
        "clean.txt": "an envelope of acmes and orgxy\n",
        "other.yaml": "repo: orgx-one\n",
    }
    expected = [
        "a.py:1: acme",
        "b.ts:1: acme",
        "c.md:1: acme",
        "own.yaml:2: acme",
        "other.yaml:1: orgx",
    ]
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for name, text in planted.items():
            (root / name).write_text(text, encoding="utf-8")
        (root / "bin.dat").write_bytes(b"\xff\xfe acme")
        got = problems(root, [*planted, "bin.dat"], names, exempt)
        empty = problems(root, [], names, exempt)
    if sorted(got) != sorted(expected):
        print(f"selftest: found {got}, expected {expected}")
        return 1
    if len(NAMES) != OWNERS_NAMES:
        print(f"selftest: {len(NAMES)} names held, the owner named {OWNERS_NAMES}")
        return 1
    if empty != ["no file read: a fence that reads nothing proves nothing"]:
        print(f"selftest: an empty tree passed: {empty}")
        return 1
    print(f"check_names selftest: {len(expected)} planted found, 2 clean passed")
    return 0


def main(argv: Sequence[str]) -> int:
    parser = argparse.ArgumentParser(prog="python ci/check_names.py")
    parser.add_argument("--selftest", action="store_true")
    if parser.parse_args(argv).selftest:
        return selftest()
    found = problems(ROOT, tracked(ROOT))
    for problem in found:
        print(problem)
    if found:
        print(f"{len(found)} name(s) of a product in the repository")
        return 1
    print("no name of a product in the repository")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
