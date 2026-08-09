#!/usr/bin/env python3
"""Validate the Intransic evidence ledger (rules E-01 .. E-12).

Establishes that the ledger is internally consistent, that cited files exist,
and that each claim's status is within reach of the strength of its evidence.
Does NOT establish that a cited file contains what its explanation claims.

Usage:  python3 intransic/validation/validate_evidence.py
Exit:   0 = no errors, 1 = errors, 2 = missing dependency/file
"""
from __future__ import annotations

import sys
from datetime import date

from _common import (  # type: ignore
    ID_RE, NON_EVIDENCE_TYPES, PATH_REQUIRED_EVIDENCE_TYPES,
    PUBLISHABLE_STATUSES, REPO_ROOT, Report, VERIFIED_MIN_STRENGTH,
    as_date, evidence_strength, load_rules, load_yaml, meets_strength,
    strength_rank, validate_with_schema,
)


def main() -> int:
    rules = load_rules()
    rep = Report("Evidence Ledger Validation")
    ledger = load_yaml(rules["paths"]["ledger"])          # E-01 (parse)
    entries = ledger.get("entries", [])
    meta = ledger.get("meta", {})

    validate_with_schema(ledger, rules["paths"]["schemas"]["evidence"], rep, "E-01")

    seen: dict[str, int] = {}
    known = {e.get("id") for e in entries}
    max_age = int(rules["settings"]["max_claim_age_days"])
    today = date.today()

    for idx, e in enumerate(entries):
        eid = e.get("id", f"<entry {idx}>")
        where = eid

        # E-02 unique + well-formed ids
        rep.checked += 1
        if eid in seen:
            rep.error("E-02", f"duplicate evidence id (first seen at entry {seen[eid]})", where)
        seen[eid] = idx
        if not ID_RE.match(str(eid)):
            rep.error("E-02", f"malformed evidence id '{eid}'", where)

        status = e.get("status")
        evidence = e.get("evidence") or []

        # E-03 verified requires evidence
        rep.checked += 1
        if status == "verified" and not evidence:
            rep.error("E-03", "status 'verified' but no evidence supplied", where)

        # E-04 / E-09 evidence paths
        for j, ev in enumerate(evidence):
            rep.checked += 1
            etype, path = ev.get("type"), ev.get("path")
            if etype in PATH_REQUIRED_EVIDENCE_TYPES:
                if not path:
                    rep.error("E-09", f"evidence[{j}] type '{etype}' requires a path", where)
                elif not (REPO_ROOT / path).exists():
                    rep.error("E-04", f"evidence[{j}] path does not exist: {path}", where)
            # E-10 line without symbol
            if ev.get("line") and not ev.get("symbol"):
                rep.info("E-10", f"evidence[{j}] cites line {ev['line']} without a symbol "
                                 "(line numbers drift)", where)

        # E-11 verified needs behavioural evidence or stronger
        rep.checked += 1
        if status == "verified" and evidence and not any(meets_strength(ev) for ev in evidence):
            best = max((evidence_strength(ev) for ev in evidence), key=strength_rank)
            rep.error(
                "E-11",
                f"status 'verified' but strongest evidence is '{best}' "
                f"(needs '{VERIFIED_MIN_STRENGTH}' or better) — that the code exists is "
                f"not that the behaviour holds; use 'implemented_unverified', or cite "
                f"an executed test or a direct observation",
                where,
            )

        # E-12 documentation and git are never sole support for a publishable status
        rep.checked += 1
        if status in PUBLISHABLE_STATUSES and evidence and all(
            ev.get("type") in NON_EVIDENCE_TYPES for ev in evidence
        ):
            kinds = sorted({str(ev.get("type")) for ev in evidence})
            rep.error(
                "E-12",
                f"status '{status}' rests entirely on {'/'.join(kinds)} evidence — "
                f"documentation is a claim to be verified, and a commit shows a change "
                f"was made rather than that it survived",
                where,
            )

        # E-05 publishable requires wording
        rep.checked += 1
        if e.get("public_safe") and not (e.get("public_wording") or "").strip():
            rep.error("E-05", "public_safe is true but public_wording is empty", where)

        # E-06 contradicted must never be publishable
        rep.checked += 1
        if status == "contradicted" and e.get("public_safe"):
            rep.error("E-06", "status 'contradicted' must have public_safe false", where)

        # E-07 contradiction refs resolve
        for c in e.get("contradictions") or []:
            rep.checked += 1
            ref = c.get("ref")
            if ref and ref not in known:
                rep.error("E-07", f"contradiction references unknown id '{ref}'", where)

        # E-08 staleness
        rep.checked += 1
        lv = as_date(e.get("last_validated"))
        if lv is None:
            rep.error("E-08", "last_validated missing or not an ISO date", where)
        else:
            age = (today - lv).days
            if age > max_age:
                rep.warn("E-08", f"claim not revalidated for {age} days (limit {max_age})", where)

    print(f"Ledger: {len(entries)} entries | commit {meta.get('assessed_commit','?')} "
          f"| assessed {meta.get('assessment_date','?')}")
    return rep.emit()


if __name__ == "__main__":
    sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parent))
    raise SystemExit(main())
