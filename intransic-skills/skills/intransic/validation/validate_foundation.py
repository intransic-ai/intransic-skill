#!/usr/bin/env python3
"""Validate the Intransic Foundation (rules F-01 .. F-11).

Establishes structural completeness and that every evidence reference resolves.
Does NOT establish that the Foundation's description of the system is accurate.

Usage:  python3 intransic/validation/validate_foundation.py
Exit:   0 = no errors, 1 = errors, 2 = missing dependency/file
"""
from __future__ import annotations

import re
import sys

from _common import (  # type: ignore
    ALL_STATUSES, ID_SCAN_RE, REPO_ROOT, Report,
    as_date, ledger_index, load_rules, load_yaml, validate_with_schema,
)

REQUIRED_SECTIONS = [
    "identity", "boundaries", "architecture", "domain", "interfaces", "data",
    "identity_and_access", "security", "privacy", "reliability", "observability",
    "engineering", "change_constraints", "maturity", "evidence",
]


def walk_statuses(node, path=""):
    """Yield (path, status_value) for every 'status' key in the tree."""
    if isinstance(node, dict):
        for k, v in node.items():
            here = f"{path}.{k}" if path else k
            if k == "status" and isinstance(v, str):
                yield here, v
            else:
                yield from walk_statuses(v, here)
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from walk_statuses(v, f"{path}[{i}]")


def main() -> int:
    rules = load_rules()
    rep = Report("Foundation Validation")
    fpath = rules["paths"]["foundation"]
    doc = load_yaml(fpath)                                  # F-01 (parse)
    validate_with_schema(doc, rules["paths"]["schemas"]["foundation"], rep, "F-02")

    f = doc.get("foundation") or {}
    ledger = ledger_index()

    # F-02 required sections
    for sec in REQUIRED_SECTIONS:
        rep.checked += 1
        if sec not in f:
            rep.error("F-02", f"missing required Foundation section '{sec}'")

    # F-03 status vocabulary
    for where, status in walk_statuses(f):
        rep.checked += 1
        if status not in ALL_STATUSES:
            rep.error("F-03", f"invalid status '{status}'", where)

    # F-04 evidence references resolve
    raw = (REPO_ROOT / fpath).read_text(encoding="utf-8")
    refs = set(ID_SCAN_RE.findall(raw))
    for ref in sorted(refs):
        rep.checked += 1
        if ref not in ledger:
            rep.error("F-04", f"evidence reference '{ref}' does not resolve to a ledger entry")

    # F-05 every ledger id classified exactly once
    maturity = f.get("maturity") or {}
    classified: list[str] = []
    for bucket, ids in maturity.items():
        classified.extend(ids or [])
    rep.checked += 1
    dupes = sorted({i for i in classified if classified.count(i) > 1})
    if dupes:
        rep.error("F-05", f"ids classified in more than one maturity bucket: {', '.join(dupes)}")
    missing = sorted(set(ledger) - set(classified))
    if missing:
        rep.error("F-05", f"ledger ids absent from maturity map: {', '.join(missing)}")
    unknown = sorted(set(classified) - set(ledger))
    if unknown:
        rep.error("F-05", f"maturity map references unknown ids: {', '.join(unknown)}")

    # F-06 version + date
    rep.checked += 1
    if not re.match(r"^\d+\.\d+\.\d+$", str(f.get("version", ""))):
        rep.error("F-06", f"version '{f.get('version')}' is not semantic versioning")
    rep.checked += 1
    if as_date(f.get("generated")) is None:
        rep.error("F-06", f"generated '{f.get('generated')}' is not a valid ISO date")

    # F-07 invariants
    invariants = ((f.get("domain") or {}).get("invariants")) or []
    rep.checked += 1
    if not invariants:
        rep.error("F-07", "no invariants declared")
    for inv in invariants:
        rep.checked += 1
        if not inv.get("status"):
            rep.error("F-07", f"invariant '{inv.get('id','?')}' has no status")
        # F-09 violated invariant
        if inv.get("status") == "contradicted":
            rep.warn("F-09", f"invariant '{inv.get('id')}' is CONTRADICTED - "
                             f"this is an active defect: {inv.get('rule','')[:80]}")

    # F-08 version agreement with ledger
    rep.checked += 1
    lmeta = load_yaml(rules["paths"]["ledger"]).get("meta", {})
    if str(lmeta.get("foundation_version")) != str(f.get("version")):
        rep.error("F-08", f"Foundation version '{f.get('version')}' does not match "
                          f"ledger foundation_version '{lmeta.get('foundation_version')}'")

    # F-10 classification field references point at real files.
    # A field-evidence entry that cites a path is a claim like any other -
    # only worth the ink if the path actually resolves.
    classifications = ((f.get("data") or {}).get("classifications")) or []
    field_count = 0
    for c in classifications:
        cls_name = c.get("class", "?")
        for field in c.get("fields") or []:
            field_count += 1
            rep.checked += 1
            fref = field.get("path")
            symbol = field.get("symbol", "?")
            if not fref:
                rep.error("F-10", f"classification '{cls_name}' has a field entry "
                                  f"with no path", symbol)
            elif not (REPO_ROOT / fref).exists():
                rep.error("F-10", f"field path does not exist: {fref}",
                          f"{cls_name} / {symbol}")

    # F-11 processors are complete and their sharing is evidenced.
    # An undocumented data flow to a third party is exactly the kind of claim
    # this process exists to surface, not carry forward silently.
    processors = ((f.get("privacy") or {}).get("processors")) or []
    required_proc_keys = {"name", "category", "data_shared", "basis"}
    for proc in processors:
        pname = proc.get("name", "?")
        rep.checked += 1
        missing_keys = required_proc_keys - proc.keys()
        if missing_keys:
            rep.error("F-11", f"processor '{pname}' missing required field(s): "
                              f"{', '.join(sorted(missing_keys))}")
        proc_refs = proc.get("evidence") or []
        rep.checked += 1
        if not proc_refs:
            rep.error("F-11", f"processor '{pname}' has no evidence reference", pname)
        for ref in proc_refs:
            rep.checked += 1
            if ref not in ledger:
                rep.error("F-11", f"processor '{pname}' evidence '{ref}' does not "
                                  f"resolve to a ledger entry", pname)

    print(f"Foundation: v{f.get('version')} | generated {f.get('generated')} "
          f"| {len(refs)} evidence refs | {len(classified)} classified claims "
          f"| {field_count} classified fields | {len(processors)} processors")
    return rep.emit()


if __name__ == "__main__":
    sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parent))
    raise SystemExit(main())
