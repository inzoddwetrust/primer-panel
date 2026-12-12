"""What a verdict found, as the pages read it (DM-229; DM-238: the history's
lines too): its steps with their facts, what ``doctor`` found a step would do,
what was left incomplete -- the machine's own words, never made up here."""

from pydantic import BaseModel


class StepFact(BaseModel):
    """A step of a verdict as the machine wrote it (contract 2): its fact
    (``verify``) is what the summary of the run is said from (DM-229)."""

    phase: str
    stack: str
    name: str
    status: str
    reason: dict[str, object] | None
    verify: dict[str, object] | None


class Findings(BaseModel):
    """What the verdict found (DM-229): its steps with their facts, and the
    parts of its report a summary reads -- ``doctor_diff`` (what ``doctor``
    found a step would do; None -- not a ``doctor``) and ``incomplete``."""

    steps: list[StepFact]
    doctor_diff: list[dict[str, object]] | None
    incomplete: list[dict[str, object]]
    # DM-252 (the machine's DM-250): ``<stack>/<step>`` of every step that
    # changed the box; empty -- nothing changed; None -- a machine before it
    acted: list[str] | None = None
    # DM-291 fix (the machine's v0.1.24): what a step found out of step and
    # went on with -- ``stack``, ``name``, ``code`` and its parameters; none --
    # no warning, or a machine before it
    warnings: list[dict[str, object]] | None = None


def findings_of(body: dict[str, object] | None) -> Findings | None:
    if body is None:
        return None
    raw_steps = body.get("steps")
    report = body.get("report")
    report = report if isinstance(report, dict) else {}
    steps = [
        StepFact(
            phase=str(step.get("phase")),
            stack=str(step.get("stack")),
            name=str(step.get("name")),
            status=str(step.get("status")),
            reason=step.get("reason") if isinstance(step.get("reason"), dict) else None,
            verify=step.get("verify") if isinstance(step.get("verify"), dict) else None,
        )
        for step in (raw_steps if isinstance(raw_steps, list) else [])
        if isinstance(step, dict)
    ]
    diff = report.get("doctor_diff")
    incomplete = report.get("incomplete")
    return Findings(
        steps=steps,
        doctor_diff=None
        if not isinstance(diff, list)
        else [item for item in diff if isinstance(item, dict)],
        incomplete=[]
        if not isinstance(incomplete, list)
        else [item for item in incomplete if isinstance(item, dict)],
        acted=None
        if not isinstance(report.get("acted"), list)
        else [str(item) for item in report["acted"]],
        warnings=None
        if not isinstance(report.get("warnings"), list)
        else [item for item in report["warnings"] if isinstance(item, dict)],
    )
