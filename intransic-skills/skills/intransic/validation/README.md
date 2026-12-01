# Intransic Validation

Mechanical checks that the Foundation, evidence ledger and Trust Wall remain consistent with each other and with the repository.

---

## What these checks can and cannot establish

**They CAN establish:**
- Nothing is published that the evidence ledger does not support.
- Every claim resolves to a ledger entry, and every cited file exists.
- That no claim is marked `verified` on existence-only evidence.
- That observations of the running system are dated within their own, shorter freshness window, and, under `--release`, that they were re-dated for this release.
- That a status a prompt produced records which prompt, and that the recorded fingerprint agrees with the declared version.
- That no entry labelled a commitment is published as a claim, and that a published commitment is labelled as a statement from the team.
- No contradicted, planned or unknown claim has leaked into public assets.
- No secret-shaped values, internal hostnames or restricted promotional terms appear in public files.
- That the specific structural properties you declared as `R-*` rules still hold.

**They CANNOT establish:**
- That the system is secure, correct, private or compliant.
- That a cited file actually contains what its explanation claims.
- That a cited test passes, or asserts what its explanation says. `E-11` reads the ledger, not your test runner — it checks that behavioural evidence was *cited*, not that it was *green*.
- That deployed configuration matches committed configuration.
- That anyone actually re-observed what `observed_on` says was re-observed. `E-13` checks the date, not the looking.
- That a prompt-produced status really came from the prompt it names, or that the same prompt would give the same answer twice. `E-14` makes a changed question *visible*; it does not make a model reproducible.
- That every promise has been labelled as one. A commitment recorded as `claim_kind: evidenced` is invisible to `E-15`, `T-15` and `T-16`.
- That a secret has not leaked — the config scan reads the working tree only. **A secret removed from `HEAD` remains in git history and this check will not see it.**

A fully passing run means *"nothing is claimed that the evidence does not support"* — nothing more. Do not treat a green run as an assurance result.

---

## Setup

Python 3.9+ with two dev-only packages. These are **not** application dependencies and must never be added to the application's own manifest.

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -r intransic/validation/requirements.txt
```

---

## Running

```bash
python3 intransic/validation/validate_evidence.py     # ledger consistency (E-01..E-15)
python3 intransic/validation/validate_evidence.py --release --since <previous-release-date>
                                                      # release gate: E-13 becomes an error
python3 intransic/validation/prompt_identity.py --check
                                                      # every installed prompt is registered
python3 intransic/validation/validate_foundation.py   # foundation integrity (F-01..F-11)
python3 intransic/validation/validate_trust_wall.py   # publication safety + conformance (T-*, R-*)
python3 intransic/validation/generate_claims.py       # write trust/claims.json from the ledger
python3 intransic/validation/generate_claims.py --check
                                                      # CI: fail if claims.json is stale or hand-edited
```

Run all three:

```bash
for v in evidence foundation trust_wall; do
  python3 intransic/validation/validate_$v.py || echo "FAILED: $v"
done
```

**Exit codes:** `0` no errors · `1` errors found · `2` missing dependency or required file.

Run order matters when diagnosing: the ledger is the source of truth, so fix `validate_evidence` findings first — Foundation and Trust Wall errors are often downstream of a ledger problem.

The validators locate the repository root by walking up from their own location to find `intransic/validation/validation-rules.yaml`. Set `INTRANSIC_ROOT` to override, which is occasionally needed in CI images that stage the tree elsewhere.

---

## Severities

| Severity | Meaning |
|---|---|
| **error** | Blocks publication or merge. Fix before proceeding. |
| **warning** | Requires human judgement. Staleness and violated invariants surface here. |
| **info** | Advisory (e.g. a line-number citation without a symbol). |

---

## The rules

Defined in [`validation-rules.yaml`](validation-rules.yaml), grouped as:

- **F-01..F-09** — Foundation integrity: sections present, statuses valid, references resolve, every ledger ID classified exactly once, version agreement.
- **F-10..F-11** — Data governance: classification field paths exist, processor entries are complete and evidenced. See [Field-level PII and the processor register](#field-level-pii-and-the-processor-register).
- **E-01..E-10** — Evidence integrity: unique IDs, verified claims carry evidence, cited paths exist, contradicted claims are never publishable, staleness. Note that `E-03` asks only whether evidence is *present*; `E-11` asks whether it is *strong enough*.
- **E-11..E-12** — Evidence strength: `verified` needs behavioural evidence or stronger; documentation and git are never sole support. See [Evidence strength](#evidence-strength).
- **E-13** — Freshness per evidence strength, and release re-observation. See [Evidence that describes a moment](#evidence-that-describes-a-moment).
- **E-14** — Prompt identity on prompt-produced statuses. See [A verdict carries its prompt](#a-verdict-carries-its-prompt).
- **E-15**, **T-15..T-16** — Evidenced, configured and commitment. See [A promise is not a fact](#a-promise-is-not-a-fact).
- **T-01..T-14** — Trust Wall integrity: claims map to evidence, published wording matches the ledger exactly, no non-publishable statuses, no secret or internal leakage, no restricted terms, limitations page present.
- **R-\*** — Repository conformance: structural properties of your codebase. **These are yours to write** — the rules file ships with worked examples for a .NET web API and an empty list. See the block comment above `repository_conformance:` for the four available rule kinds.

F, E and T are stack-independent and should be carried across repositories unchanged.

---

## Why `T-04` exists

Public wording lives in the ledger beside its evidence, and `trust/claims.json` is **generated** from it by `generate_claims.py`. `T-04` fails if a published claim's wording or status differs from the ledger entry it is published under. That is what happens when someone edits the trust package by hand. Regenerate rather than edit.

A claim is published under the id of its own ledger entry, and `T-04` compares the claim with that entry whatever its `evidence` list cites. Before 0.3.0 the comparison ran only when a claim cited its own id. A claim citing other entries was never compared, so its wording and status could say anything. Status is compared because `T-05` asks only whether the *ledger's* status is publishable. Without the comparison, a claim the ledger had downgraded could still say `verified` on the page.

`generate_claims.py` is the other half. The process has always said `claims.json` is generated, and until 0.3.0 nothing generated it. It publishes only what the ledger allows: a publishable status, `public_safe`, worded, not deferred, not a commitment, and for `configured`, proven. It prints every entry it holds back, with the reason. Its output is byte-for-byte deterministic, so `--check` can run in CI. It establishes that `claims.json` says what the ledger says, and nothing about whether the ledger is right.

## Evidence strength

`E-03` asks whether a `verified` claim carries evidence *at all*. That was never
enough on its own: it counts items without asking what any of them establishes,
so a single citation of a file that merely exists satisfied it.

The ladder, weakest first, with the default applied when an item does not
declare `strength:`:

| Strength | Establishes | Default for |
|---|---|---|
| `existence` | a file, symbol or interface is present | `documentation`, `git`, `schema` |
| `implementation` | an active code path, or committed configuration | `implementation`, `configuration`, `infrastructure` |
| `behavioural` | an executed test asserts the behaviour | `test` |
| `operational` | the running system was directly observed | `observation` |
| `deployed` | production configuration or telemetry | — |
| `independent` | external audit or certification | — |

**`E-11`** — `verified` requires `behavioural` or better. Below that the
supportable status is `implemented_unverified`, which the vocabulary already
provides for exactly this case.

**`E-12`** — no publishable status (`verified`, `implemented_unverified`,
`partial`) may rest *entirely* on `documentation` or `git` evidence. Documentation
is a claim to be verified; a commit shows a change was made, not that it survived.

Both also appear as conditional subschemas in `evidence.schema.json`, so a ledger
fails `E-01` on the same grounds even where these checks are ported to another
language.

### Declaring a weaker strength

The default maps from the evidence *type*, and a type cannot distinguish a live
code path from a dormant one. Where the citation is weaker than its type implies,
say so:

```yaml
  - type: implementation
    path: src/Ports/IEvidenceStore.cs
    symbol: IEvidenceStore
    strength: existence      # interface only; nothing binds an implementation
    explanation: …
```

There is no mechanism preventing an assessor declaring a strength the citation
does not deserve — the ledger is written by hand, and this check reads the
ledger. What it removes is the *silent* case: `verified` can no longer be
reached by accident, only by an assertion someone made on the record.

## Evidence that describes a moment

Evidence does not decay at one rate. An executed test describes the code at a
commit, and stays true of that code. An observation of the running system, or of
deployed configuration, describes a moment, and the next deploy can change it
without touching a line the ledger cites. A deployed setting observed three
releases ago is not evidence about this one.

So each evidence item can carry `observed_on`, and strengths with their own
window are judged by it. The defaults are 30 days for `operational` and
`deployed`. Every other strength falls back to `max_claim_age_days`. Override
them under `settings.freshness_days_by_strength`. `E-13` warns if the
configuration lets an observation outlive a test.

```yaml
      - type: observation
        observed_on: "2026-10-14"     # the day someone looked, not the day the entry was edited
        explanation: An unauthenticated request to production returned 401.
```

`observed_on` is separate from the entry's `last_validated` on purpose. If the
entry date were used, re-validating an entry for an unrelated reason would
silently re-date an observation nobody repeated. Outside a release, an undated
observation falls back to `last_validated` and is reported as info. Under
`--release` it is an error.

**`--release`** turns `E-13` into a gate for every `operational` or `deployed`
item supporting a publishable entry. The item must be dated and inside its
window, and with `--since <date of the previous release>` it must also have been
observed after that release. Each finding has two fixes: re-observe the item and
re-date it, or remove it (or declare the weaker strength it still has) and
downgrade the claim if `verified` no longer has `behavioural` support.
`prompts/release-validation.md` Step 2a is the procedure.

The check reads a date. It cannot tell a real re-observation from a date
someone moved, and the prompt says so as a rule. What it does remove is the
silent case: an observation can no longer age past a release without anyone
being asked about it.

## A verdict carries its prompt

The skill's prompts assign statuses and write wording. Those are verdicts, and a
verdict is not interpretable without the question that produced it. Adding a
single option to a judge prompt has been measured silently changing 2 verdicts
out of 32, and one of the two was a real vulnerability that stopped being
reported. Nothing in either run's summary looked abnormal. Without the prompt
on record, a later reader cannot tell a re-derivation from a re-interpretation:
the code changing and the question changing produce the same row.

So an entry can carry `provenance`:

```yaml
    provenance:
      produced_by: prompt
      skill_version: "0.3.0"
      prompt_file: release-validation.md
      prompt_version: "0.3.0"        # declared by a human; readable; can be forgotten
      prompt_sha256: 114a48…         # derived from the text; cannot be forgotten
      model: <model id>
      produced_on: "2026-10-19"
      subject_commit: 50e2c2f
```

`prompt_identity.py` prints this block. Don't type it by hand. The fingerprint is
the SHA-256 of the prompt file with line endings normalised to LF, and
`prompt-registry.yaml` maps each fingerprint the skill has shipped to its file and
declared version. The registry lives in `validation/`, apart from the prompts, so
it can never be swept into a hash of its own.

`E-14` checks that:

- a `produced_by: prompt` entry carries all four identity fields (error),
- the fingerprint, if registered, agrees with the declared file and version (error), since a disagreement means the version was forgotten,
- the fingerprint is registered at all (warning, *unattributable*), since an unregistered one is a prompt that changed without anyone saying so,
- every installed prompt is registered (warning), so a local edit is caught before it produces anything,
- `subject_dirty: true` is reported (warning), because an uncommitted tree is no revision.

**Why provenance is not required on every entry by default.** The rule is meant
to bind claims a prompt produced. A validator reading a ledger cannot tell a
prompt-written entry from a hand-written one, because nothing in an unlabelled
entry says which it is. A blanket requirement would fail every existing ledger,
including entries people wrote by hand, and still could not catch a prompt-produced
entry that someone labelled `human`. So the enforceable form is conditional: if
an entry says a prompt produced it, the identity must be complete and must agree
with itself. The prompts tell the model to record provenance on every entry it
changes. An entry with no provenance is counted in an info line. A repository
whose ledger records provenance throughout sets `settings.require_provenance: true`,
and from then on a missing block is an error.

Prompts from before 0.3.0 are deliberately not registered. Entries they produced
carry no fingerprint, and inventing one for a text nobody recorded would be the
dishonesty the rule exists to prevent.

## A promise is not a fact

Questions a reader brings to a trust wall come in three kinds, recorded on each
entry as `claim_kind`:

| `claim_kind` | What it is | May be a claim? |
|---|---|---|
| `evidenced` (default) | A fact the ledger records | Yes, with the status its evidence supports |
| `configured` | Behaviour set in code or config | Only with `behavioural` evidence or stronger. A setting in a file is intent, not behaviour. |
| `commitment` | A promise or decision: written data-handling terms, a release to pin to, keeping a product out of scope | **Never.** At most a statement from the team. |

- **`E-15`** — a commitment never holds `verified`, `implemented_unverified` or
  `partial`, because those describe implementation. It names an `owner`. If it is
  `public_safe`, it carries `provenance: {produced_by: human}`, because a drafted
  promise is generated text asserting something no evidence supports. A public
  `configured` entry needs behavioural proof. A public `evidenced` entry resting
  only on configuration gets a warning suggesting `configured`.
- **`T-15`** — no published claim rests on a commitment, or on unproven configured
  behaviour, and a claim's stated `claim_kind` matches the ledger.
- **`T-16`** — a commitment is published only under `team_statements` in
  `claims.json`, with `presented_as: statement_from_team` and wording and owner
  matching the ledger exactly. On a page, its wording must sit within
  `team_statement_context_lines` of the label ("Statement from the team") and of
  no `Status:` or `Evidence:` marker.

The page scan looks for verbatim wording, so a reworded commitment escapes it.
That is the same reason pages are generated from the ledger and never edited by
hand (`T-04`). The bigger gap is the one in the table above: a promise recorded
as `evidenced` is invisible to all three rules. Labelling it is the assessor's
job, and `prompts/trust-wall-refresh.md` Step 3a tells the model to do it.

## Why the `R-*` rules exist at all

The first repository this ran against had a verified authorisation control silently reverted by a merge. No test asserted the property, so nothing failed, and the control was gone for a day before anyone noticed. An `R-*` rule was written to detect that exact shape.

It is a backstop, not a substitute: **the durable fix is a regression test asserting the behaviour.** A static check can spot a known-bad shape; only a test can prove a behaviour. If you find yourself writing an `R-*` rule where a test would do, write the test.

---

## Field-level PII and the processor register

Two ways an evidence-backed Foundation can still drift specifically around
personal data, and the two checks that close them:

**A classification section that lists categories but not fields.** *"Personal
identifiers: name, email"* describes a shape, not the actual columns. A new
field can land — a government health identifier, a date of birth — and nothing
fails, because nothing was checking. `data.classifications[].fields` (see
`foundation.schema.json`) traces each class to concrete `path` + `symbol`
evidence, the same way every other Foundation claim is traced. `F-10` checks
those paths resolve. The `pii_coverage` conformance kind goes the other
direction: it scans your source for field names that *look* like PII and warns
when one isn't named anywhere in the data section — a check the Foundation
cannot run on itself, since it only knows what it was told.

Both directions are needed. `F-10` catches a stale reference in the Foundation;
`pii_coverage` catches a Foundation that was never updated for a change to the
code. Neither proves correctness — `pii_coverage` is a name match, and a badly
named field defeats it as easily as a well-named one satisfies it. Treat a hit
as "go classify or exclude this", not as a verdict.

**An outbound data flow to a third party with no record of it.**
`privacy.processors` is a register: name, category, what data leaves, why the
sharing is appropriate (`basis`), and evidence. `F-11` requires every entry to
be complete and its evidence to resolve — the same discipline applied to every
other claim. This is Foundation-level bookkeeping, not an audit: it does not
by itself demonstrate a lawful basis exists, only that one has been stated and
can be checked against its evidence. Cloud hosting, payment processing, an LLM
provider and an identity provider are all processors; list them even though
only some read as "integrations" in the architectural sense.

---

## Infrastructure the Foundation never mentions

Every other rule here works by falsification: a claim is made, and evidence
either carries it or contradicts it. That leaves one thing structurally
invisible. A Foundation cannot contradict a claim nobody made, so a network
posture that was never written down passes every check by never being asserted.
Silence is not a status in the vocabulary, and it is the state most security
findings actually live in.

`infra_posture` inverts the direction for that case. It reads a captured
infrastructure snapshot — the committed output of `az`, `gcloud`, `kubectl`,
`terraform show -json` or equivalent — and for each posture found in it, asks
whether the Foundation's `boundaries` or `security` sections mention it at all.
An undeclared posture becomes a finding. A declared one does not, whatever the
Foundation says about it: "we accept this until Phase 2" is an account, and
accounting for a posture is all this rule asks for.

It reads a snapshot rather than calling a cloud CLI on purpose. A validator that
shells out needs credentials, a network and a particular cloud, and stops being
reproducible — the same run against the same commit could disagree with itself.
The snapshot is evidence: captured once, committed, reviewable in a diff, and
subject to the same staleness questions as any other evidence.

What a finding establishes is narrow. The snapshot contains something; the
Foundation does not mention it. Not that the posture is wrong — a database open
to a cloud's whole service range can be a considered decision — and not that a
mentioned posture is adequately controlled. It says nobody wrote it down.

Refresh the snapshot on the same cadence as the Foundation. A stale one reports
the posture of a system that no longer exists, which is worse than no rule at
all, because it reads as a pass.

## A rule whose target is missing is not a pass

If a rule's `files:` globs match nothing, the validator emits a **warning saying the check was skipped**, not silence. A renamed entry point should not quietly turn a security check into a no-op.

## Adding a rule

1. Add it to `validation-rules.yaml` with an ID, severity, and an explicit `establishes:` statement saying what it does *not* prove.
2. Pick a `kind:` — `text`, `config_secrets`, `mock_binding`, `pii_coverage` or
   `infra_posture`. Most rules are `text`.
3. Prefer warnings for anything needing human judgement — a noisy error trains people to ignore the tool.

You should not need to edit Python to add a rule. If you do, the kind you need is probably worth adding to the skill rather than to one repository.
