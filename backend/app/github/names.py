"""The name of a repository of GitHub (DM-235): ``owner/name`` of an address
of the forms the Panel takes -- ``git@github.com:o/r.git``,
``https://github.com/o/r``, ``ssh://git@ssh.github.com:443/o/r.git``; any
other address is not GitHub's. No import of the app: the projects' forms,
the lists and the reading of GitHub use it alike."""

import re

GITHUB = re.compile(
    r"^(?:git@github\.com:|https://github\.com/|ssh://git@(?:ssh\.)?github\.com(?::\d+)?/)"
    r"(?P<owner>[A-Za-z0-9_.-]+)/(?P<repo>[A-Za-z0-9_.-]+?)(?:\.git)?/?$"
)


def github_of(repo: str) -> str | None:
    """``<owner>/<repo>`` of a repository of GitHub, or ``None``."""
    found = GITHUB.match(repo.strip())
    return None if found is None else f"{found['owner']}/{found['repo']}"
