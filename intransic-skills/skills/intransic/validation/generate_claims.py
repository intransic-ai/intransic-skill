#!/usr/bin/env python3
"""Generate trust/claims.json from the evidence ledger.

The process says claims.json is generated from the ledger and never edited by
hand (T-04). Before 0.3.0 the skill shipped nothing that generated it, so every
claims.json had been written by hand. This is the generator.

What it publishes, and nothing else:

  claims           an entry whose status is publishable, that is public_safe,
                   has public_wording, is not deferred, and is not a commitment.
                   A `configured` entry also needs behavioural evidence or
                   stronger (T-15).
  team_statements  a commitment that is public_safe, with public_wording and an
                   owner, all written by a person (E-15). Published as a
                   statement from the team, never as a claim (T-16).

Every entry it leaves out is listed with the reason, so nothing is dropped
without anyone seeing it. Claims already in claims.json keep their position,
and new ones follow in ledger order. The output is deterministic: the same
inputs always give the same bytes, which is what makes --check usable in CI.

Fields the ledger does not hold are carried over from the existing claims.json:
verification_method, independently_audited, certified. A new file gets
independently_audited: false and no certifications. T-11 and T-12 still apply
to whatever is carried over.

A claim's `section` is the public heading it sits under, which is not the
ledger's internal `category` ("Identity and access", not "authorisation").
It comes from `settings.claim_sections` in validation-rules.yaml, a map from
category to heading. Failing that, the claim keeps the section it already has
in claims.json. Failing both, the category is used as it is. None of these
affects what is claimed: wording and status always come from the ledger.

It establishes that claims.json says what the ledger says. It does NOT
establish that the ledger is right. That is what the other validators and the
assessment are for.

Usage:  python3 intransic/validation/generate_claims.py           write the file
        python3 intransic/validation/generate_claims.py --check   fail if it is stale
Exit:   0 = written, or up to date
        1 = --check found a difference, or an input is missing or unfilled
        2 = missing Python dependency
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import (  # type: ignore  # noqa: E402
    PUBLISHABLE_STATUSES, REPO_ROOT, as_date, claim_kind, load_rules, load_yaml,
    proves_behaviour,
)

SCHEMA_ID = "intransic/trust-claim/v1"
DEFAULT_CONFIG = "intransic/config/intransic.config.yaml"


def _iso(value) -> str | None:
    d = as_date(value)
    return d.isoformat() if d else None


def _withheld_reason(entry: dict) -> str | None:
    """Why an entry is not published as a claim, or None if it is."""
    kind = claim_kind(entry)
    if kind == "commitment":
        return "commitment - a statement from the team at most, never a claim"
    if entry.get("status") not in PUBLISHABLE_STATUSES:
        return f"status '{entry.get('status')}' is not publishable"
    if not entry.get("public_safe"):
        return "public_safe is false"
    if not (entry.get("public_wording") or "").strip():
        return "no public_wording"
    if entry.get("publication_deferred_until"):
        return f"deferred until: {entry['publication_deferred_until']}"
    if kind == "configured" and not proves_behaviour(entry):
        return "configured behaviour without behavioural evidence"
    return None


def _statement_withheld_reason(entry: dict) -> str | None:
    if not entry.get("public_safe"):
        return "commitment awaiting the team (public_safe is false)"
    if not (entry.get("public_wording") or "").strip():
        return "commitment with no wording written by a person"
    if not entry.get("owner"):
        return "commitment with no owner"
    if (entry.get("provenance") or {}).get("produced_by") == "prompt":
        return "commitment produced by a prompt - a person must write it (E-15)"
    return None


def build(rules: dict, existing: dict | None) -> tuple[dict, list[tuple[str, str]]]:
    section_map = (rules.get("settings") or {}).get("claim_sections") or {}
    prior_sections = {c.get("id"): c.get("section")
                      for c in (existing or {}).get("claims") or [] if c.get("section")}
    prior_sections.update({s.get("id"): s.get("section")
                           for s in (existing or {}).get("team_statements") or []
                           if s.get("section")})

    def section_for(e: dict) -> str | None:
        cat = e.get("category")
        return section_map.get(cat) or prior_sections.get(str(e.get("id"))) or cat

    ledger = load_yaml(rules["paths"]["ledger"])
    meta = ledger.get("meta") or {}
    entries = ledger.get("entries") or []      # ledger order: the author's grouping

    config_rel = (rules.get("paths") or {}).get("config", DEFAULT_CONFIG)
    config = load_yaml(config_rel) if (REPO_ROOT / config_rel).exists() else {}
    system = (config.get("system") or {})
    system_name = system.get("display_name") or system.get("name") or meta.get("repository")
    if not system_name or system_name == "CHANGE_ME":
        raise SystemExit(f"ERROR: set system.display_name in {config_rel} before generating "
                         f"public claims")

    claims, statements, withheld = [], [], []
    for e in entries:
        eid = str(e.get("id"))
        if claim_kind(e) == "commitment":
            why = _statement_withheld_reason(e)
            if why:
                withheld.append((eid, why))
                continue
            prov = e.get("provenance") or {}
            made_on = _iso(prov.get("produced_on")) or _iso(e.get("last_validated"))
            statements.append({
                "id": eid,
                "section": section_for(e),
                "statement": e["public_wording"].strip(),
                "presented_as": "statement_from_team",
                "owner": e["owner"],
                "made_on": made_on,
            })
            continue

        why = _withheld_reason(e)
        if why:
            withheld.append((eid, why))
            continue
        claim = {
            "id": eid,
            "section": section_for(e),
            "claim": e["public_wording"].strip(),
            "status": e["status"],
        }
        if e.get("confidence"):
            claim["confidence"] = e["confidence"]
        if e.get("claim_kind"):                 # stated in the ledger: state it here too
            claim["claim_kind"] = e["claim_kind"]
        claim["evidence"] = [eid]
        claim["last_checked"] = _iso(e.get("last_validated"))
        claims.append(claim)

    # Claims already published keep their place, so a page laid out by section
    # stays laid out. New ones follow in ledger order. Order carries no claim.
    position = {c.get("id"): i for i, c in enumerate((existing or {}).get("claims") or [])}
    claims.sort(key=lambda c: position.get(c["id"], len(position)))   # stable sort

    prior = existing or {}
    doc = {
        "schema": SCHEMA_ID,
        "system": system_name,
        "foundation_version": str(meta.get("foundation_version", "")),
        "last_validated": _iso(meta.get("assessment_date")) or date.today().isoformat(),
    }
    if prior.get("verification_method"):
        doc["verification_method"] = prior["verification_method"]
    doc["independently_audited"] = bool(prior.get("independently_audited", False))
    doc["certified"] = list(prior.get("certified") or [])
    doc["claims"] = claims
    if statements:
        doc["team_statements"] = statements
    return doc, withheld


def render(doc: dict) -> str:
    return json.dumps(doc, indent=2, ensure_ascii=False) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--check", action="store_true",
                        help="do not write; exit 1 if claims.json differs from the ledger")
    args = parser.parse_args()

    rules = load_rules()
    out_path = REPO_ROOT / rules["paths"]["claims"]
    existing = None
    current_text = None
    if out_path.exists():
        current_text = out_path.read_text(encoding="utf-8")
        try:
            existing = json.loads(current_text)
        except json.JSONDecodeError:
            existing = None

    doc, withheld = build(rules, existing)
    text = render(doc)
    rel = out_path.relative_to(REPO_ROOT).as_posix()

    print(f"Claims: {len(doc['claims'])} published, "
          f"{len(doc.get('team_statements', []))} team statement(s), {len(withheld)} withheld")
    for eid, why in withheld:
        print(f"  withheld  {eid}: {why}")

    if args.check:
        if current_text == text:
            print(f"OK    {rel} matches the ledger")
            return 0
        print(f"FAIL  {rel} differs from what the ledger generates - run "
              f"generate_claims.py rather than editing it")
        return 1

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(text, encoding="utf-8")
    print(f"Wrote {rel}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
