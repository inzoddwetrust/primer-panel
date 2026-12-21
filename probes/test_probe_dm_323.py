"""DM-323, changed by FIX DM-344 (the owner's word 21.12: the Panel in two
languages, English and Russian; before it the probe held "English alone, no
Russian letter in what the image serves"): the frontend the image serves
speaks every language of the Panel -- a line of each dictionary is in its
scripts."""

import json
from pathlib import Path

from probes.docker import LABEL, docker

ROOT = "/usr/share/nginx/html"
TEXTS = Path(__file__).resolve().parent.parent / "frontend" / "src" / "texts"
LANGUAGES = ("en", "ru")


def line_of(language: str) -> str:
    """The question before a dangerous step, in the words of ``language``."""
    texts = json.loads((TEXTS / f"{language}.json").read_text(encoding="utf-8"))
    line = texts["common"]["sure"]
    assert isinstance(line, str) and line
    return line


def silent_in(folder: Path, lines: dict[str, str]) -> list[str]:
    """The languages whose line no script under ``folder`` carries."""
    scripts = [
        p.read_text(encoding="utf-8") for p in folder.rglob("*.js") if p.is_file()
    ]
    assert scripts  # the pages are there to read
    return sorted(
        language
        for language, line in lines.items()
        if not any(
            line in script or json.dumps(line)[1:-1] in script for script in scripts
        )
    )


def test_probe_DM_323_both_languages_in_the_built_frontend(
    frontend_runtime: str, tmp_path: Path
) -> None:
    container = docker("create", "--label", LABEL, frontend_runtime).stdout.strip()
    docker("cp", f"{container}:{ROOT}", str(tmp_path))
    served = tmp_path / "html"
    lines = {language: line_of(language) for language in LANGUAGES}
    assert len(set(lines.values())) == len(LANGUAGES)  # each in its own words
    assert silent_in(served, lines) == []

    # the pair: a language the scripts do not speak is named
    assert silent_in(served, {**lines, "xx": "Estas seguro de verdad?"}) == ["xx"]
