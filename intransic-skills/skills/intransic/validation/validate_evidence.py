#!/usr/bin/env python3
"""Validate the Intransic evidence ledger (rules E-01 .. E-15).

Establishes that the ledger is internally consistent, that cited files exist,
that each claim's status is within reach of the strength of its evidence, that
fast-decaying evidence is recent enough to still describe the system, that a
prompt-produced status says which prompt produced it, and that a commitment is
never recorded as a fact.
Does NOT establish that a cited file contains what its explanation claims.

Usage:  python3 intransic/validation/validate_evidence.py
        python3 intransic/validation/validate_evidence.py --release [--since YYYY-MM-DD]
Exit:   0 = no errors, 1 = errors, 2 = missing dependency/file

--release turns E-13 from a warning into a gate: every operational or deployed
item supporting a publishable claim must be dated, inside its freshness window,
and (with --since, the date of the previous release) observed after it.
"""
from __future__ import annotations

import argparse
import sys
from datetime import date

from _common import (  # type: ignore
    CLAIM_KINDS, ID_RE, NON_EVIDENCE_TYPES, PATH_REQUIRED_EVIDENCE_TYPES,
    PUBLISHABLE_STATUSES, REOBSERVE_STRENGTHS, REPO_ROOT, Report, SHA256_RE,
    VERIFIED_MIN_STRENGTH, as_date, claim_kind, evidence_strength,
    freshness_windows, has_own_window, load_prompt_registry, load_rules,
    load_yaml, meets_strength, prompt_paths, prompt_sha256, proves_behaviour,
    strength_rank, validate_with_schema,
)

PROMPT_PROVENANCE_FIELDS = ("skill_version", "prompt_file", "prompt_version", "prompt_sha256")


def check_freshness_settings(rep: Report, windows: dict[str, int]) -> None:
    """E-13. The configuration itself must not let observations outlive tests."""
    rep.checked += 1
    for name, days in windows.items():
        if days <= 0:
            rep.error("E-13", f"freshness window for '{name}' must be a positive "
                              f"number of days, got {days}")
    for name in REOBSERVE_STRENGTHS:
        if windows[name] > windows["behavioural"]:
            rep.warn("E-13", f"freshness window for '{name}' ({windows[name]} days) is "
                             f"longer than for 'behavioural' ({windows['behavioural']} days) "
                             f"- an observation of the running system decays faster than a "
                             f"test of the code, not slower")


def check_item_freshness(rep: Report, e: dict, settings: dict, windows: dict[str, int],
                         today: date, release: bool, since: date | None) -> None:
    """E-13. Evidence with its own freshness window is judged by its own date.

    An item's date is `observed_on`. Without one it inherits the entry's
    `last_validated` outside a release - which is exactly the hole a release
    closes, since re-dating an entry must not silently re-date an observation
    nobody repeated.
    """
    eid = e.get("id", "<entry>")
    status = e.get("status")
    publishable = status in PUBLISHABLE_STATUSES
    evidence = e.get("evidence") or []
    entry_date = as_date(e.get("last_validated"))
    gate = rep.error if (release and publishable) else rep.warn

    stale_idx: set[int] = set()
    for j, ev in enumerate(evidence):
        strength = evidence_strength(ev)
        if not has_own_window(strength, settings):
            continue
        rep.checked += 1
        window = windows[strength]
        raw = ev.get("observed_on")
        observed = as_date(raw)
        if raw is not None and observed is None:
            rep.error("E-13", f"evidence[{j}] observed_on '{raw}' is not an ISO date", eid)
            continue
        if observed and observed > today:
            rep.error("E-13", f"evidence[{j}] observed_on {observed} is in the future", eid)
            continue

        must_reobserve = strength in REOBSERVE_STRENGTHS
        if observed is None:
            if release and publishable and must_reobserve:
                rep.error("E-13", f"evidence[{j}] is '{strength}' with no observed_on - a "
                                  f"release must re-observe it and date it, or drop it and "
                                  f"downgrade what it supported", eid)
                stale_idx.add(j)
                continue
            if must_reobserve:
                rep.info("E-13", f"evidence[{j}] is '{strength}' with no observed_on - "
                                 f"measured from last_validated, which a release will not "
                                 f"accept", eid)
            observed = entry_date
        if observed is None:
            continue                                    # E-08 already reports this

        age = (today - observed).days
        if age > window:
            gate("E-13", f"evidence[{j}] is '{strength}' observed {age} days ago "
                         f"(window {window}) - re-observe it and re-date observed_on, or "
                         f"drop it and downgrade what it supported", eid)
            stale_idx.add(j)
        elif release and since and publishable and must_reobserve and observed < since:
            rep.error("E-13", f"evidence[{j}] is '{strength}' observed {observed}, before the "
                              f"previous release ({since}) - it describes that release, not "
                              f"this one", eid)
            stale_idx.add(j)

    # Say plainly when expiry leaves `verified` standing on nothing current.
    if status == "verified" and stale_idx:
        fresh = [ev for j, ev in enumerate(evidence) if j not in stale_idx and meets_strength(ev)]
        if not fresh:
            gate("E-13", f"status 'verified' rests only on evidence that is no longer current "
                         f"- re-observe it, or downgrade to 'implemented_unverified'", eid)


def check_provenance(rep: Report, e: dict, registry: dict | None, require: bool) -> bool:
    """E-14. A prompt-produced status records the prompt that produced it.

    Returns True if the entry carries provenance at all.
    """
    eid = e.get("id", "<entry>")
    prov = e.get("provenance")
    rep.checked += 1
    if not prov:
        if require:
            rep.error("E-14", "no provenance - settings.require_provenance is on, so every "
                              "entry must say whether a person or a prompt produced it", eid)
        return False

    produced_by = prov.get("produced_by")
    if produced_by not in ("prompt", "human"):
        rep.error("E-14", f"provenance.produced_by must be 'prompt' or 'human', "
                          f"got '{produced_by}'", eid)
        return True

    if prov.get("subject_dirty") is True:
        rep.warn("E-14", "assessed against an uncommitted working tree - that is no commit, "
                         "so the status is attributable to no revision", eid)

    if produced_by != "prompt":
        return True

    missing = [k for k in PROMPT_PROVENANCE_FIELDS if not prov.get(k)]
    if missing:
        rep.error("E-14", f"produced by a prompt but provenance lacks {', '.join(missing)} - "
                          f"a verdict without its prompt cannot be told apart from a "
                          f"re-interpretation later", eid)
        return True

    sha = str(prov["prompt_sha256"]).lower()
    if not SHA256_RE.match(sha):
        rep.error("E-14", "provenance.prompt_sha256 is not a 64-character hex SHA-256", eid)
        return True
    if registry is None:
        rep.warn("E-14", "no prompt registry found - the prompt fingerprint cannot be "
                         "checked", eid)
        return True

    rec = registry["by_sha"].get(sha)
    if rec is None:
        rep.warn("E-14", f"prompt fingerprint for '{prov['prompt_file']}' is not registered - "
                         f"unattributable: the prompt changed without anyone registering "
                         f"it, or the fingerprint is wrong", eid)
        return True
    if rec.get("file") != prov["prompt_file"] or str(rec.get("version")) != str(prov["prompt_version"]):
        rep.error("E-14", f"declared prompt '{prov['prompt_file']}' version "
                          f"'{prov['prompt_version']}' contradicts its fingerprint, which is "
                          f"registered as '{rec.get('file')}' version '{rec.get('version')}'", eid)
        return True
    if str(prov["skill_version"]) not in [str(v) for v in rec.get("skill_versions") or []]:
        rep.warn("E-14", f"prompt '{prov['prompt_file']}' version '{prov['prompt_version']}' "
                         f"never shipped in skill {prov['skill_version']}", eid)
    return True


def check_installed_prompts(rep: Report, rules: dict, registry: dict | None) -> None:
    """E-14. An installed prompt edited without registering produces unattributable statuses."""
    prompts_dir, registry_path = prompt_paths(rules)
    if not prompts_dir.is_dir():
        return
    if registry is None:
        rep.warn("E-14", f"prompts installed but no registry at "
                         f"{registry_path.relative_to(REPO_ROOT).as_posix()} - nothing they "
                         f"produce can be attributed")
        return
    for p in sorted(prompts_dir.glob("*.md")):
        rep.checked += 1
        if prompt_sha256(p) not in registry["by_sha"]:
            rep.warn("E-14", f"installed prompt '{p.name}' matches no registered fingerprint - "
                             f"statuses it produces will be unattributable until it is "
                             f"registered with a version", p.relative_to(REPO_ROOT).as_posix())


def check_claim_kind(rep: Report, e: dict) -> None:
    """E-15. A commitment is never a fact; configured behaviour is one only when proven."""
    eid = e.get("id", "<entry>")
    kind = claim_kind(e)
    status = e.get("status")
    rep.checked += 1
    if kind not in CLAIM_KINDS:
        rep.error("E-15", f"claim_kind '{kind}' is not one of {', '.join(CLAIM_KINDS)}", eid)
        return

    if kind == "commitment":
        if status in PUBLISHABLE_STATUSES:
            rep.error("E-15", f"a commitment holds status '{status}' - a promise or decision "
                              f"is not an implemented fact; use 'planned' or 'unknown'", eid)
        if not (e.get("owner") or "").strip():
            rep.error("E-15", "a commitment names no owner - a statement from the team needs "
                              "someone on the team accountable for it", eid)
        if e.get("public_safe"):
            prov = e.get("provenance") or {}
            if prov.get("produced_by") != "human":
                rep.error("E-15", "a public commitment must carry provenance produced_by: "
                                  "human - a drafted promise is generated text asserting "
                                  "something no evidence supports", eid)
        return

    if kind == "configured" and e.get("public_safe") and status in PUBLISHABLE_STATUSES \
            and not proves_behaviour(e):
        rep.error("E-15", f"configured behaviour published as '{status}' without behavioural "
                          f"evidence or stronger - a setting in a file is intent; prove the "
                          f"behaviour, or reclassify as a commitment", eid)
        return

    evidence = e.get("evidence") or []
    if kind == "evidenced" and e.get("public_safe") and evidence \
            and all(ev.get("type") == "configuration" for ev in evidence) \
            and not proves_behaviour(e):
        rep.warn("E-15", "public claim rests only on configuration - if this is behaviour set "
                         "in config, declare claim_kind: configured", eid)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Validate the Intransic evidence ledger.")
    ap.add_argument("--release", action="store_true",
                    help="release gate: operational and deployed evidence must be re-observed")
    ap.add_argument("--since", metavar="YYYY-MM-DD",
                    help="with --release: date of the previous release; operational and "
                         "deployed evidence observed before it does not count")
    args = ap.parse_args(argv)
    since = None
    if args.since:
        if not args.release:
            ap.error("--since only applies with --release")
        since = as_date(args.since)
        if since is None:
            ap.error(f"--since '{args.since}' is not an ISO date")

    rules = load_rules()
    rep = Report("Evidence Ledger Validation")
    ledger = load_yaml(rules["paths"]["ledger"])          # E-01 (parse)
    entries = ledger.get("entries", [])
    meta = ledger.get("meta", {})

    validate_with_schema(ledger, rules["paths"]["schemas"]["evidence"], rep, "E-01")

    seen: dict[str, int] = {}
    known = {e.get("id") for e in entries}
    settings = rules["settings"]
    max_age = int(settings["max_claim_age_days"])
    windows = freshness_windows(settings)
    today = date.today()
    check_freshness_settings(rep, windows)

    _, registry_path = prompt_paths(rules)
    registry = load_prompt_registry(registry_path)
    require_provenance = bool(settings.get("require_provenance", False))
    unprovenanced = 0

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

        # E-13 per-strength freshness; a release re-observes or downgrades
        check_item_freshness(rep, e, settings, windows, today, args.release, since)

        # E-14 prompt identity
        if not check_provenance(rep, e, registry, require_provenance):
            unprovenanced += 1

        # E-15 evidenced / configured / commitment
        check_claim_kind(rep, e)

    check_installed_prompts(rep, rules, registry)
    if unprovenanced and not require_provenance:
        rep.info("E-14", f"{unprovenanced} of {len(entries)} entries record no provenance - "
                         f"whether a person or a prompt set their status cannot be told, and "
                         f"any a prompt set are unattributable")

    mode = f" | RELEASE{' since ' + str(since) if since else ''}" if args.release else ""
    print(f"Ledger: {len(entries)} entries | commit {meta.get('assessed_commit','?')} "
          f"| assessed {meta.get('assessment_date','?')}{mode}")
    return rep.emit()


if __name__ == "__main__":
    sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parent))
    raise SystemExit(main())
