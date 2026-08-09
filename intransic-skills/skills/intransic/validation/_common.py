"""Shared helpers for Intransic validators.

These validators check that published claims are CONSISTENT WITH THEIR EVIDENCE.
They cannot establish that the system is secure, correct, private or compliant.
"""
from __future__ import annotations

import json
import os
import re
import sys
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

RULES_REL = Path("intransic") / "validation" / "validation-rules.yaml"


def _find_repo_root() -> Path:
    """Locate the repository root — the directory holding intransic/.

    Normally that is two levels above this file, since these validators install
    at <repo>/intransic/validation/. Walking up as well keeps them working from
    a nested checkout or a git worktree, and INTRANSIC_ROOT overrides both for
    CI images that stage the tree somewhere else.
    """
    override = os.environ.get("INTRANSIC_ROOT")
    if override:
        root = Path(override).expanduser().resolve()
        if not (root / RULES_REL).exists():
            raise SystemExit(
                f"ERROR: INTRANSIC_ROOT={root} does not contain {RULES_REL.as_posix()}")
        return root

    here = Path(__file__).resolve()
    for candidate in here.parents:
        if (candidate / RULES_REL).exists():
            return candidate
    return here.parents[2]


REPO_ROOT = _find_repo_root()
RULES_PATH = REPO_ROOT / RULES_REL

ID_RE = re.compile(r"^(ARCH|AUTH|SEC|PRIV|DATA|API|REL|OBS|TEST|OPS|GOV|INT)-\d{3}$")
ID_SCAN_RE = re.compile(r"\b((?:ARCH|AUTH|SEC|PRIV|DATA|API|REL|OBS|TEST|OPS|GOV|INT)-\d{3})\b")

PUBLISHABLE_STATUSES = {"verified", "implemented_unverified", "partial"}
ALL_STATUSES = {
    "verified", "implemented_unverified", "partial",
    "planned", "deprecated", "contradicted", "unknown",
}
PATH_REQUIRED_EVIDENCE_TYPES = {
    "implementation", "configuration", "schema", "documentation", "infrastructure",
}

# --------------------------------------------------------------- evidence strength
#
# What a citation ESTABLISHES, which is not the same as what it IS. That a
# rate-limit attribute exists in source shows the code is present; it does not
# show the limit holds at runtime. The ladder separates the two so `verified`
# cannot be reached by existence alone.
EVIDENCE_STRENGTHS = (
    "existence",       # a file, symbol or interface is present
    "implementation",  # an active code path, or committed configuration
    "behavioural",     # an executed test asserts the behaviour
    "operational",     # the running system was directly observed
    "deployed",        # production configuration or telemetry
    "independent",     # external audit or certification
)
STRENGTH_RANK = {name: i for i, name in enumerate(EVIDENCE_STRENGTHS)}

# Default when an item does not declare `strength`. An assessor who cites a
# dormant interface as `implementation` should set `strength: existence`
# explicitly — the default cannot tell a live path from a dead one.
DEFAULT_STRENGTH_BY_TYPE = {
    "documentation": "existence",
    "git": "existence",
    "schema": "existence",
    "implementation": "implementation",
    "configuration": "implementation",
    "infrastructure": "implementation",
    "test": "behavioural",
    "observation": "operational",
}

# `verified` requires this or better. Below it, the supportable status is
# `implemented_unverified` — which already exists in the vocabulary for
# exactly this case.
VERIFIED_MIN_STRENGTH = "behavioural"

# Never sufficient on their own for a publishable status: documentation is a
# claim to be verified, and a commit shows a change was made, not that it survived.
NON_EVIDENCE_TYPES = {"documentation", "git"}


def evidence_strength(item: dict) -> str:
    """Declared strength if present, else the default for the evidence type."""
    declared = item.get("strength")
    if declared in STRENGTH_RANK:
        return declared
    return DEFAULT_STRENGTH_BY_TYPE.get(item.get("type"), "existence")


def strength_rank(name: str) -> int:
    return STRENGTH_RANK.get(name, 0)


def meets_strength(item: dict, minimum: str = VERIFIED_MIN_STRENGTH) -> bool:
    return strength_rank(evidence_strength(item)) >= strength_rank(minimum)


def _die_missing(module: str) -> "None":
    sys.stderr.write(
        f"\nERROR: required Python package '{module}' is not installed.\n"
        f"Install the validator dependencies (dev-only, not application dependencies):\n\n"
        f"    python3 -m venv .venv && . .venv/bin/activate\n"
        f"    pip install -r intransic/validation/requirements.txt\n\n"
    )
    raise SystemExit(2)


try:
    import yaml
except ImportError:  # pragma: no cover
    _die_missing("pyyaml")


@dataclass
class Finding:
    rule_id: str
    severity: str          # error | warning | info
    message: str
    where: str = ""

    def render(self) -> str:
        icon = {"error": "FAIL", "warning": "WARN", "info": "INFO"}.get(self.severity, "????")
        loc = f" [{self.where}]" if self.where else ""
        return f"  {icon}  {self.rule_id}{loc}: {self.message}"


@dataclass
class Report:
    name: str
    findings: list[Finding] = field(default_factory=list)
    checked: int = 0

    def add(self, rule_id: str, severity: str, message: str, where: str = "") -> None:
        self.findings.append(Finding(rule_id, severity, message, where))

    def error(self, rule_id: str, message: str, where: str = "") -> None:
        self.add(rule_id, "error", message, where)

    def warn(self, rule_id: str, message: str, where: str = "") -> None:
        self.add(rule_id, "warning", message, where)

    def info(self, rule_id: str, message: str, where: str = "") -> None:
        self.add(rule_id, "info", message, where)

    @property
    def errors(self) -> list[Finding]:
        return [f for f in self.findings if f.severity == "error"]

    @property
    def warnings(self) -> list[Finding]:
        return [f for f in self.findings if f.severity == "warning"]

    def emit(self) -> int:
        """Print the report. Returns process exit code (0 ok, 1 errors present)."""
        print(f"\n=== {self.name} ===")
        if not self.findings:
            print(f"  OK    {self.checked} checks passed, no findings.")
            return 0
        for f in sorted(self.findings, key=lambda x: {"error": 0, "warning": 1, "info": 2}[x.severity]):
            print(f.render())
        print(
            f"\n  {len(self.errors)} error(s), {len(self.warnings)} warning(s), "
            f"{len(self.findings) - len(self.errors) - len(self.warnings)} info."
        )
        return 1 if self.errors else 0


def load_yaml(rel_path: str) -> dict:
    p = REPO_ROOT / rel_path
    if not p.exists():
        raise SystemExit(f"ERROR: required file not found: {rel_path}")
    with p.open(encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def load_json(rel_path: str) -> dict:
    p = REPO_ROOT / rel_path
    if not p.exists():
        raise SystemExit(f"ERROR: required file not found: {rel_path}")
    with p.open(encoding="utf-8") as fh:
        return json.load(fh)


def load_rules() -> dict:
    return load_yaml("intransic/validation/validation-rules.yaml")


def ledger_entries() -> list[dict]:
    return load_yaml(load_rules()["paths"]["ledger"])["entries"]


def ledger_index() -> dict[str, dict]:
    return {e["id"]: e for e in ledger_entries()}


def as_date(value) -> date | None:
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return datetime.strptime(value.strip(), "%Y-%m-%d").date()
        except ValueError:
            return None
    return None


def public_files(rules: dict) -> list[Path]:
    out: list[Path] = []
    for pattern in rules["settings"]["public_globs"]:
        out.extend(sorted(REPO_ROOT.glob(pattern)))
    return [p for p in out if p.is_file()]


def _stringify_dates(node):
    """YAML parses bare ISO dates into date objects; JSON Schema expects strings.

    Normalise before validating so 'format: date' fields compare as text.
    """
    from datetime import date as _d, datetime as _dt
    if isinstance(node, dict):
        return {k: _stringify_dates(v) for k, v in node.items()}
    if isinstance(node, list):
        return [_stringify_dates(v) for v in node]
    if isinstance(node, _dt):
        return node.date().isoformat()
    if isinstance(node, _d):
        return node.isoformat()
    return node


def validate_with_schema(instance: dict, schema_rel: str, report: Report, rule_id: str) -> None:
    """Validate against a JSON Schema if jsonschema is available; warn if not."""
    try:
        import jsonschema
    except ImportError:
        report.info(rule_id, "jsonschema not installed - schema validation skipped "
                             "(install intransic/validation/requirements.txt for full checks)")
        return
    instance = _stringify_dates(instance)
    schema = load_json(schema_rel)
    validator = jsonschema.Draft202012Validator(schema)
    for err in sorted(validator.iter_errors(instance), key=lambda e: list(e.path)):
        loc = "/".join(str(x) for x in err.path) or "<root>"
        report.error(rule_id, f"schema: {err.message}", loc)
