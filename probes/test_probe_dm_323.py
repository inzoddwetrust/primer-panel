"""DM-323 (the owner's word 16.12: English alone): no Russian letter in the
frontend the image serves -- the built page, its scripts and styles."""

import re
from pathlib import Path

from probes.docker import LABEL, docker

ROOT = "/usr/share/nginx/html"
CYRILLIC = re.compile("[Ѐ-ӿ]")


def cyrillic_in(folder: Path) -> list[str]:
    """Every file under ``folder`` with a Russian letter in it, relative."""
    return sorted(
        str(path.relative_to(folder))
        for path in folder.rglob("*")
        if path.is_file()
        and CYRILLIC.search(path.read_bytes().decode("utf-8", errors="replace"))
    )


def test_probe_DM_323_no_cyrillic_in_the_built_frontend(
    frontend_runtime: str, tmp_path: Path
) -> None:
    container = docker("create", "--label", LABEL, frontend_runtime).stdout.strip()
    docker("cp", f"{container}:{ROOT}", str(tmp_path))
    served = tmp_path / "html"
    scripts = [p for p in served.rglob("*.js") if p.is_file()]
    assert scripts  # the pages are there to read
    assert any("Are you sure?" in p.read_text(encoding="utf-8") for p in scripts)
    assert cyrillic_in(served) == []

    # the pair: a Russian word planted is found
    (served / "planted.js").write_text('const word = "Сервер"\n', encoding="utf-8")
    assert cyrillic_in(served) == ["planted.js"]
