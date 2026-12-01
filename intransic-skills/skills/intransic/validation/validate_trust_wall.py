#!/usr/bin/env python3
"""Validate the public Trust Wall (rules T-01 .. T-16) and run repository
conformance checks (R-*).

Establishes that nothing is published which the ledger does not support, that no
commitment is presented as a verified claim, and that no secret-shaped or
internal-only content has leaked into public files.

It does NOT establish that the system is secure, private or compliant. In particular
the config-secret scan cannot see git history: a secret removed from HEAD remains
in history and this will not find it.

The R-* checks are declared in validation-rules.yaml, not written here — they are
stack-specific by nature, and a repository should be able to add one without
editing Python. See the `repository_conformance` section of that file.

Usage:  python3 intransic/validation/validate_trust_wall.py
Exit:   0 = no errors, 1 = errors, 2 = missing dependency/file
"""
from __future__ import annotations

import json
import re
import sys
from datetime import date
from pathlib import Path

from _common import (  # type: ignore
    PUBLISHABLE_STATUSES, REPO_ROOT, Report,
    as_date, claim_kind, ledger_index, load_json, load_rules, proves_behaviour,
    public_files, validate_with_schema,
)

# Phrases indicating a restricted term is being disclaimed rather than asserted.
NEGATION_RE = re.compile(
    r"(do not|don't|does not|never|avoid|not claim|rather than|no claim|"
    r"unfalsifiable|we prefer|not been|has not)", re.I)

DEFAULT_INTERNAL_PATH_RE = r"\b(src|lib|app)/[A-Za-z0-9_]+\.[a-z]{2,4}\b"

DEFAULT_TEAM_STATEMENT_LABEL = r"(?i)statement from the team"
# The verification marker every published claim carries (process.md, Phase 4).
VERIFICATION_MARKER_RE = re.compile(r"(?im)^\W*(status|evidence)\s*:")


def check_claims(rep: Report, rules: dict, ledger: dict) -> None:
    claims_path = rules["paths"]["claims"]
    doc = load_json(claims_path)                                   # T-01 (parse)
    validate_with_schema(doc, rules["paths"]["schemas"]["trust_claim"], rep, "T-01")

    max_age = int(rules["settings"]["max_claim_age_days"])
    today = date.today()

    for c in doc.get("claims", []):
        cid = c.get("id", "<unknown>")
        refs = c.get("evidence") or []

        rep.checked += 1
        if not refs:                                               # T-02
            rep.error("T-02", "published claim has no evidence reference", cid)

        check_against_source(rep, c, ledger.get(cid), cid)         # T-04

        for ref in refs:                                           # T-03
            rep.checked += 1
            entry = ledger.get(ref)
            if entry is None:
                rep.error("T-03", f"evidence '{ref}' does not resolve to a ledger entry", cid)
                continue

            # T-05 / T-06 publishability
            rep.checked += 1
            if entry.get("status") not in PUBLISHABLE_STATUSES:
                rep.error("T-05", f"claim sourced from '{ref}' has non-publishable status "
                                  f"'{entry.get('status')}'", cid)
            rep.checked += 1
            if not entry.get("public_safe"):
                rep.error("T-06", f"claim sourced from '{ref}' is marked public_safe: false", cid)

            # T-15 a commitment is never a claim; configured behaviour only when proven
            rep.checked += 1
            kind = claim_kind(entry)
            if kind == "commitment":
                rep.error("T-15", f"claim rests on '{ref}', a commitment - a promise is not a "
                                  f"verified fact; publish it, if at all, under team_statements", cid)
            elif kind == "configured" and not proves_behaviour(entry):
                rep.error("T-15", f"claim rests on '{ref}', configured behaviour the ledger does "
                                  f"not prove - add behavioural evidence, or treat it as a "
                                  f"commitment", cid)
        # T-15 a stated claim_kind matches the claim's own ledger entry
        source = ledger.get(cid)
        if source is not None and c.get("claim_kind"):
            rep.checked += 1
            if c["claim_kind"] != claim_kind(source):
                rep.error("T-15", f"claim_kind '{c['claim_kind']}' differs from the ledger's "
                                  f"'{claim_kind(source)}' (regenerate rather than hand-edit)", cid)

        # T-14 staleness
        rep.checked += 1
        lc = as_date(c.get("last_checked"))
        if lc is None:
            rep.error("T-14", "last_checked missing or not an ISO date", cid)
        elif (today - lc).days > max_age:
            rep.warn("T-14", f"claim not rechecked for {(today - lc).days} days", cid)

    check_team_statements(rep, doc, ledger)

    # T-11 / T-12 audit and certification honesty
    rep.checked += 1
    if doc.get("independently_audited") is True:
        rep.error("T-11", "independently_audited is true - an audit report reference is required")
    rep.checked += 1
    if doc.get("certified"):
        rep.error("T-12", f"certifications claimed without certificate reference: {doc['certified']}")

    print(f"Trust Wall: {len(doc.get('claims', []))} published claims "
          f"| audited={doc.get('independently_audited')} | certified={doc.get('certified') or 'none'}")


def check_against_source(rep: Report, c: dict, source: dict | None, cid: str) -> None:
    """T-04. A published claim says what its own ledger entry approved, no more.

    A claim's id is the id of the ledger entry it is published from. Its wording
    and status are compared with that entry whatever its `evidence` list cites.
    Before 0.3.0 the comparison ran only when the claim cited its own id as
    evidence, so a claim citing other entries was published unchecked.

    Status is compared because T-05 only asks whether the ledger's status is
    publishable. Without this, a claim the ledger had downgraded to
    `implemented_unverified` could still say `verified` on the wall.
    """
    rep.checked += 1
    if source is None:
        rep.error("T-04", "claim id does not resolve to a ledger entry, so its wording "
                          "cannot be checked - a claim is published under the id of the "
                          "entry it comes from", cid)
        return
    approved = (source.get("public_wording") or "").strip()
    published = (c.get("claim") or "").strip()
    if approved != published:
        rep.error("T-04", "published wording differs from ledger public_wording "
                          "(regenerate rather than hand-edit)", cid)
    rep.checked += 1
    if c.get("status") != source.get("status"):
        rep.error("T-04", f"published status '{c.get('status')}' differs from the ledger's "
                          f"'{source.get('status')}' (regenerate rather than hand-edit)", cid)


def check_team_statements(rep: Report, doc: dict, ledger: dict) -> None:
    """T-16. A commitment appears only as a statement from the team, verbatim."""
    claim_ids = {c.get("id") for c in doc.get("claims", [])}
    for s in doc.get("team_statements") or []:
        sid = s.get("id", "<unknown>")
        rep.checked += 1
        entry = ledger.get(sid)
        if entry is None:
            rep.error("T-16", f"team statement '{sid}' does not resolve to a ledger entry", sid)
            continue
        if claim_kind(entry) != "commitment":
            rep.error("T-16", f"team statement sourced from a '{claim_kind(entry)}' entry - "
                              f"team statements carry commitments only; a fact belongs in "
                              f"claims with its evidence", sid)
        if not entry.get("public_safe"):
            rep.error("T-16", "team statement sourced from an entry marked public_safe: false", sid)
        if (s.get("statement") or "").strip() != (entry.get("public_wording") or "").strip():
            rep.error("T-16", "team statement differs from ledger public_wording "
                              "(regenerate rather than hand-edit)", sid)
        if s.get("owner") and entry.get("owner") and s["owner"] != entry["owner"]:
            rep.error("T-16", f"team statement owner '{s['owner']}' differs from the "
                              f"ledger's '{entry['owner']}'", sid)
        if sid in claim_ids:
            rep.error("T-16", "the same id is published both as a claim and as a team "
                              "statement", sid)


def scan_commitment_wording(rep: Report, rules: dict, ledger: dict, files: list[Path]) -> None:
    """T-16. In a public page, commitment wording sits under its label, not a status.

    Looks for each public commitment's exact wording. Within `team_statement_context_lines`
    (default 3) of it there must be the label, and no verification marker
    (`Status:` / `Evidence:`). A rewording escapes this check - which is why
    pages are generated from the ledger, never written by hand (T-04).
    """
    settings = rules["settings"]
    label = re.compile(settings.get("team_statement_label", DEFAULT_TEAM_STATEMENT_LABEL))
    context = int(settings.get("team_statement_context_lines", 3))
    commitments = [(eid, (e.get("public_wording") or "").strip()) for eid, e in ledger.items()
                   if claim_kind(e) == "commitment" and (e.get("public_wording") or "").strip()]
    if not commitments:
        return
    for path in files:
        if path.suffix != ".md":
            continue
        rel = path.relative_to(REPO_ROOT).as_posix()
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        for eid, wording in commitments:
            for i, line in enumerate(lines):
                if wording not in line:
                    continue
                rep.checked += 1
                window = "\n".join(lines[max(0, i - context):i + context + 1])
                if not label.search(window):
                    rep.error("T-16", f"commitment {eid} appears without the label "
                                      f"'Statement from the team' (line {i + 1})", rel)
                if VERIFICATION_MARKER_RE.search(window):
                    rep.error("T-16", f"commitment {eid} appears beside a verification marker "
                                      f"(line {i + 1}) - a promise carries no status and no "
                                      f"evidence", rel)


def scan_public_files(rep: Report, rules: dict, ledger: dict | None = None) -> None:
    settings = rules["settings"]
    files = public_files(rules)
    internal_path_re = settings.get("internal_path_pattern", DEFAULT_INTERNAL_PATH_RE)

    for path in files:
        rel = path.relative_to(REPO_ROOT).as_posix()
        text = path.read_text(encoding="utf-8", errors="replace")

        # T-07 secrets
        for pat in settings["secret_patterns"]:
            rep.checked += 1
            if re.search(pat["pattern"], text):
                rep.error("T-07", f"possible secret-shaped content ({pat['name']}) in public file", rel)

        # T-08 internal markers
        for marker in settings.get("internal_markers", []):
            rep.checked += 1
            if re.search(marker["pattern"], text):
                rep.error("T-08", f"internal identifier exposed - {marker['reason']}", rel)

        # T-09 restricted terms.
        # Judge at line level: a line that disclaims a term (e.g. "We do not use
        # 'bank-grade'...") is compliant, and a short lookbehind is too narrow to
        # see the negation when several terms are listed together.
        low_lines = text.lower().splitlines()
        for term in settings["restricted_terms"]:
            rep.checked += 1
            needle = term.lower()
            for line in low_lines:
                if needle not in line:
                    continue
                if NEGATION_RE.search(line):
                    continue
                rep.error("T-09", f"restricted promotional term '{term}'", rel)
                break

        # T-10 internal repo paths
        rep.checked += 1
        if re.search(internal_path_re, text):
            rep.warn("T-10", "public file references an internal repository path", rel)

    # T-13 limitations page must exist and be substantive
    rep.checked += 1
    lim_rel = rules["paths"].get("limitations", "trust/limitations.md")
    min_words = int(settings.get("min_limitations_words", 150))
    lim = REPO_ROOT / lim_rel
    if not lim.exists():
        rep.error("T-13", f"{lim_rel} is missing - a trust package must disclose limitations")
    elif len(lim.read_text(encoding="utf-8").split()) < min_words:
        rep.error("T-13", f"{lim_rel} is too thin to be a meaningful disclosure")

    if ledger is not None:
        scan_commitment_wording(rep, rules, ledger, files)

    print(f"Public scan: {len(files)} files checked")


# ------------------------------------------------------------------ CONFORMANCE
# Declared in validation-rules.yaml. Heuristic signals, never proofs: each rule
# should carry an `establishes:` line saying what it does not show.

def _matched_files(rule: dict) -> list[Path]:
    out: list[Path] = []
    excludes = set(rule.get("exclude") or [])
    for pattern in rule.get("files") or []:
        for p in sorted(REPO_ROOT.glob(pattern)):
            rel = p.relative_to(REPO_ROOT).as_posix()
            if p.is_file() and rel not in excludes and p not in out:
                out.append(p)
    return out


def _rule_message(rule: dict, fallback: str) -> str:
    return rule.get("message") or rule.get("rule") or fallback


def _check_text(rep: Report, rule: dict, files: list[Path]) -> None:
    """require: pattern must appear in at least one matched file.
       forbid:  pattern must appear in none, unless `unless_within` is nearby."""
    rid, sev = rule["id"], rule.get("severity", "error")
    gate = rule.get("when_present")
    context = int(rule.get("context_lines", 25))
    unless = rule.get("unless_within")

    bodies: list[tuple[Path, str]] = []
    for p in files:
        text = p.read_text(encoding="utf-8", errors="replace")
        if gate and not re.search(gate, text):
            continue          # rule not applicable to this file
        bodies.append((p, text))

    if gate and not bodies:
        return                # gate matched nothing anywhere: not applicable

    for pattern in rule.get("require") or []:
        rep.checked += 1
        if not any(re.search(pattern, text) for _, text in bodies):
            where = ", ".join(p.relative_to(REPO_ROOT).as_posix() for p, _ in bodies)
            rep.add(rid, sev, _rule_message(rule, f"required pattern not found: {pattern}"), where)

    for pattern in rule.get("forbid") or []:
        compiled = re.compile(pattern, re.I if rule.get("ignore_case") else 0)
        for p, text in bodies:
            rep.checked += 1
            lines = text.splitlines()
            for i, line in enumerate(lines):
                if not compiled.search(line):
                    continue
                if unless:
                    window = "\n".join(lines[max(0, i - context):i + context])
                    if re.search(unless, window):
                        continue
                rel = p.relative_to(REPO_ROOT).as_posix()
                rep.add(rid, sev, _rule_message(rule, f"forbidden pattern present: {pattern}")
                        + f" (line {i + 1})", rel)
                break


def _check_config_secrets(rep: Report, rule: dict, files: list[Path]) -> None:
    """Structural walk of JSON config for populated secret-shaped values.

    Reads the working tree only. A secret removed from HEAD remains in git
    history and this cannot see it.
    """
    rid, sev = rule["id"], rule.get("severity", "error")
    key_re = re.compile(rule.get("key_pattern",
                                 r"(?i)(secret|apikey|api_key|password|connectionstring|token)"))
    placeholder_re = re.compile(rule.get("placeholder_pattern",
                                         r"(?i)(REPLACE|EXAMPLE|your-|placeholder|\{\{)"))

    for cfg in files:
        rel = cfg.relative_to(REPO_ROOT).as_posix()
        rep.checked += 1
        try:
            data = json.loads(cfg.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            continue
        hits: list[str] = []

        def walk(node, p=""):
            if isinstance(node, dict):
                for k, v in node.items():
                    walk(v, f"{p}/{k}")
            elif isinstance(node, list):
                for n, v in enumerate(node):
                    walk(v, f"{p}/{n}")
            elif isinstance(node, str) and node.strip():
                if key_re.search(p) and not placeholder_re.search(node):
                    hits.append(p)

        walk(data)
        if hits:
            rep.add(rid, sev, f"tracked config contains {len(hits)} populated secret-shaped "
                              f"value(s) - rotate and purge from history, removal from HEAD is "
                              f"NOT sufficient", rel)


def _check_mock_binding(rep: Report, rule: dict) -> None:
    """A capability must not be described as active while bound to a mock.

    A public file that explicitly disclaims the capability is compliant — indeed
    it is what we want. Only a file mentioning it WITHOUT a disclaimer is flagged.
    """
    rid, sev = rule["id"], rule.get("severity", "error")
    binding_file = REPO_ROOT / rule["binding_file"]
    if not binding_file.exists():
        return
    if not re.search(rule["binding_pattern"],
                     binding_file.read_text(encoding="utf-8", errors="replace")):
        return                                  # not bound to the mock: nothing to police
    requires = rule.get("requires_file")
    if requires and not (REPO_ROOT / requires).exists():
        return

    mentions = re.compile(rule["public_mentions"], re.I)
    disclaims = re.compile(rule["public_disclaims"], re.I)
    for pattern in rule.get("public_files") or ["trust/*.md"]:
        for p in sorted(REPO_ROOT.glob(pattern)):
            rep.checked += 1
            body = p.read_text(encoding="utf-8", errors="replace")
            if mentions.search(body) and not disclaims.search(body):
                rep.add(rid, sev, _rule_message(rule, "public file asserts a capability that is "
                                                      "bound to a mock implementation"),
                        p.relative_to(REPO_ROOT).as_posix())


def _check_pii_coverage(rep: Report, rule: dict, files: list[Path]) -> None:
    """Flag a PII-shaped field name that the Foundation never classifies.

    A name match against `pii_name_patterns`, nothing more. It establishes that
    the field's name string does not appear in the Foundation's data section —
    NOT that the field is genuinely personal data (a name match can be a false
    positive) and NOT that a field which IS named there is correctly classified,
    protected, or that the classification is complete. Signal, not proof: this
    is a prompt to look, not a verdict.

    Existing fields at the time a rule is first written should be added to
    `data.classifications[].fields` in the Foundation or to this rule's
    `exclude_names`, whichever is true — silencing every existing hit to make
    the check pass defeats the reason it exists.
    """
    rid, sev = rule["id"], rule.get("severity", "warning")
    capture = re.compile(rule["capture"])
    name_patterns = [re.compile(p) for p in rule.get("pii_name_patterns") or []]
    exclude = set(rule.get("exclude_names") or [])

    foundation_rel = rule.get("foundation_path", "foundation/foundation.yaml")
    foundation_path = REPO_ROOT / foundation_rel
    foundation_text = (foundation_path.read_text(encoding="utf-8", errors="replace")
                        if foundation_path.exists() else "")

    # Restrict the search to the data section onward, so a field name mentioned
    # elsewhere in the Foundation (e.g. in a security control) doesn't count as
    # classified. Correct only if data: is the last top-level section that can
    # hold a classifications list — true of the shipped schema.
    anchor = rule.get("foundation_section_anchor", "\n  data:")
    idx = foundation_text.find(anchor)
    section_text = foundation_text[idx:] if idx != -1 else foundation_text
    if idx == -1 and foundation_text:
        rep.warn(rid, f"anchor '{anchor}' not found in {foundation_rel} - "
                      f"searched the whole file instead, which will under-report gaps")

    seen: set[str] = set()
    unclassified: dict[str, list[str]] = {}
    for p in files:
        text = p.read_text(encoding="utf-8", errors="replace")
        for m in capture.finditer(text):
            name = m.group(1)
            if name in exclude or name in seen:
                continue
            if not any(pat.search(name) for pat in name_patterns):
                continue
            seen.add(name)
            rep.checked += 1
            if name not in section_text:
                unclassified.setdefault(name, []).append(
                    p.relative_to(REPO_ROOT).as_posix())

    # Built directly rather than via _rule_message: the field name is the one
    # thing that makes this finding actionable, and _rule_message prefers the
    # rule's static description whenever one is set — which is always, since
    # every rule carries `rule:`. Losing the name to that would make every
    # finding read identically.
    lead_in = rule.get("message") or "PII-shaped field is not named in the Foundation's data classifications"
    for name, locations in sorted(unclassified.items()):
        rep.add(rid, sev, f"{lead_in}: '{name}'", ", ".join(locations))


def _foundation_sections(text: str, anchors: list[str], rep, rid: str, rel: str) -> str:
    """Concatenate the named top-level Foundation sections.

    A section runs from its anchor to the next key at the same indent. Searching
    only these sections is what makes the check meaningful: a posture named in a
    changelog line or an unrelated note is not a declaration that someone owns it.
    """
    out = []
    for anchor in anchors:
        idx = text.find(anchor)
        if idx == -1:
            rep.warn(rid, f"anchor '{anchor.strip()}' not found in {rel} - "
                          f"that section cannot be searched, which will under-report gaps")
            continue
        rest = text[idx + len(anchor):]
        nxt = re.search(r"\n  [A-Za-z_]+:", rest)
        out.append(rest[:nxt.start()] if nxt else rest)
    return "\n".join(out)


def _check_infra_posture(rep: Report, rule: dict, files: list[Path]) -> None:
    """Flag an infrastructure posture the Foundation never accounts for.

    Reads a captured infrastructure snapshot - the output of `az`, `gcloud`,
    `kubectl`, `terraform show -json` or equivalent, committed as evidence - and
    for each posture whose `match` appears in it, checks whether any of the
    posture's `declared_terms` appears in the Foundation's boundaries or security
    sections.

    Deliberately reads a snapshot rather than calling a cloud CLI. A validator
    that shells out to `az` needs credentials, a network, and a particular cloud,
    and stops being reproducible - the same run on the same commit could disagree
    with itself. The snapshot is the evidence, captured once and reviewable in a
    diff, which is how every other claim in this process is supported.

    What a finding establishes: the snapshot contains a posture, and the
    Foundation's boundaries and security sections do not mention it. NOT that the
    posture is wrong - a database open to a cloud's whole service range may be a
    considered decision - and NOT that a posture which IS mentioned is adequately
    controlled. It says nobody wrote it down. Signal, not proof.

    The intended failure it catches is silence: a Foundation cannot contradict a
    claim about the network that nobody ever made, so an unclaimed posture passes
    every other rule in this process by never being asserted at all.
    """
    rid, sev = rule["id"], rule.get("severity", "warning")
    postures = rule.get("postures") or []
    if not postures:
        rep.warn(rid, "no postures declared - check skipped")
        return

    foundation_rel = rule.get("foundation_path", "foundation/foundation.yaml")
    foundation_path = REPO_ROOT / foundation_rel
    if not foundation_path.exists():
        rep.warn(rid, f"{foundation_rel} not found - check skipped")
        return
    foundation_text = foundation_path.read_text(encoding="utf-8", errors="replace")
    anchors = rule.get("foundation_section_anchors") or ["\n  boundaries:", "\n  security:"]
    section_text = _foundation_sections(foundation_text, anchors, rep, rid, foundation_rel)

    snapshots = {p: p.read_text(encoding="utf-8", errors="replace") for p in files}

    for posture in postures:
        pid = posture.get("id") or posture.get("name", "<unnamed>")
        try:
            match = re.compile(posture["match"], re.IGNORECASE)
        except (KeyError, re.error) as exc:
            rep.warn(rid, f"posture '{pid}' has no usable `match` ({exc}) - not executed")
            continue

        found_in = [p.relative_to(REPO_ROOT).as_posix()
                    for p, text in snapshots.items() if match.search(text)]
        if not found_in:
            continue

        rep.checked += 1
        terms = [re.compile(t, re.IGNORECASE) for t in (posture.get("declared_terms") or [pid])]
        if any(t.search(section_text) for t in terms):
            continue

        why = posture.get("why", "")
        rep.add(rid, posture.get("severity", sev),
                f"{posture.get('name', pid)} is present in infrastructure but the Foundation's "
                f"boundaries and security sections do not mention it"
                + (f" - {why}" if why else ""),
                ", ".join(found_in))


CHECK_KINDS = {
    "text": _check_text,
    "config_secrets": _check_config_secrets,
    "pii_coverage": _check_pii_coverage,
    "infra_posture": _check_infra_posture,
}


def repository_conformance(rep: Report, rules: dict) -> None:
    declared = rules.get("repository_conformance") or []
    if not declared:
        rep.info("R-00", "no repository conformance rules declared - codebase checks skipped")
        return

    for rule in declared:
        rid = rule.get("id", "R-??")
        kind = rule.get("kind", "text")

        if kind == "mock_binding":
            _check_mock_binding(rep, rule)
            continue

        fn = CHECK_KINDS.get(kind)
        if fn is None:
            rep.warn(rid, f"unknown conformance kind '{kind}' - rule not executed")
            continue

        files = _matched_files(rule)
        if not files:
            # A rule whose target is missing is not a pass. Say so rather than
            # counting silence as conformance.
            if not rule.get("optional"):
                rep.warn(rid, f"no file matched {rule.get('files')} - check skipped, "
                              f"not passed")
            continue
        fn(rep, rule, files)

    print(f"Conformance: {len(declared)} declared rule(s) evaluated")


def main() -> int:
    rules = load_rules()
    ledger = ledger_index()
    rep = Report("Trust Wall Validation")
    check_claims(rep, rules, ledger)
    scan_public_files(rep, rules, ledger)
    repository_conformance(rep, rules)
    return rep.emit()


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    raise SystemExit(main())
