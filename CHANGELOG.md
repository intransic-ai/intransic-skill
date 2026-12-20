# Changelog

All notable changes to the Intransic skill are recorded here.

The version in `.claude-plugin/marketplace.json` and
`intransic-skills/.claude-plugin/plugin.json` must match the most recent
released entry below. A release is a git tag of the form `v<version>`.

## [0.3.1] — 2026-12-21

No rule, schema, validator or prompt changes. The prompt fingerprints are the
ones 0.3.0 shipped, and the registry lists them under both releases.

### Fixed

- **The policy templates carried another system's findings.**
  `templates/claim-policy.yaml` and `templates/publication-policy.yaml` are
  copied into every repository the process runs on. They still held specifics
  from the first repository the process was built on: a decision log of four
  dated publication decisions, and examples worded as findings in the
  reader's own repository. A new repository inherited a decision
  log describing decisions nobody there had made. The decision log now ships
  empty, with invented entries in a comment to show the form, and the examples
  are worded generally.
- **The install command in `README.md` named the wrong repository owner.** It
  read `intransic/intransic-skill`. It is `intransic-ai/intransic-skill`.

### Added

- **A listing icon** at `intransic-skills/.claude-plugin/icon.png`.

### If you installed 0.3.0 or earlier

Your `intransic/config/claim-policy.yaml` and
`intransic/config/publication-policy.yaml` may still hold the old examples and
decision log. Nothing reads the decision log, so no validator result changes.
Remove the entries that are not yours.

## [0.3.0] — 2026-12-01

Four places where the skill let a statement go further than its evidence:
an observation of the running system stayed valid as long as a test did, a
status a prompt produced carried no record of the prompt, a promise could
be published as if it were a checked fact, and a published claim's wording and
status were compared with the ledger only when the claim happened to cite its
own id.

### Added

- **Per-strength freshness, and release re-observation (`E-13`).** Evidence
  items gain `observed_on`. `operational` and `deployed` evidence is judged by
  its own date against a shorter window (30 days by default, configurable in
  `settings.freshness_days_by_strength`). Everything else keeps
  `max_claim_age_days`. The date is per item, not per entry, so re-validating
  an entry cannot silently re-date an observation nobody repeated.
  `validate_evidence.py --release [--since <previous release>]` makes `E-13`
  blocking. Any `operational` or `deployed` item behind a publishable claim
  that is undated, expired, or older than the previous release must be
  re-observed and re-dated, or dropped, with the claim downgraded.
  `prompts/release-validation.md` gains Step 2a, the procedure, and a rule
  against re-dating an observation that was not repeated. `E-13` also warns
  if the configuration lets an observation outlive a test.

- **Prompt identity on prompt-produced statuses (`E-14`).** Ledger entries gain
  `provenance`: `produced_by` (`prompt` | `human`) and, for a prompt,
  `skill_version`, `prompt_file`, `prompt_version` (declared by a human) and
  `prompt_sha256` (derived from the text), plus optional `model`,
  `produced_on`, `subject_commit` and `subject_dirty`. The new
  `validation/prompt-registry.yaml` maps every shipped prompt fingerprint to
  its file and version. It is kept apart from the prompts so it cannot hash
  itself. The new `validation/prompt_identity.py` prints the block to paste,
  and `--check` verifies the installed prompts. `E-14` errors on an incomplete
  identity or a fingerprint that contradicts its declared version, and warns
  on an unregistered fingerprint (*unattributable*), a locally edited
  installed prompt, or an assessment against an uncommitted tree. All four
  prompts now tell the model to record it. The trigger was a measured
  regression: adding one option to a judge prompt changed 2 of 32 verdicts,
  and one of them was a real vulnerability that stopped being reported.

- **Evidenced, configured, commitment (`E-15`, `T-15`, `T-16`).** Ledger
  entries gain `claim_kind`. A `commitment` (a promise or decision) never holds
  a publishable status, names an `owner`, and when public, carries
  `provenance: {produced_by: human}`, because a drafted promise is generated
  text asserting something no evidence supports. A `configured` entry is
  published only with behavioural evidence or stronger. `claims.json` gains
  `team_statements` (`presented_as: statement_from_team`), and a claim may
  state `claim_kind`, but never `commitment`. The trust-wall validator refuses
  a claim resting on a commitment or on unproven configured behaviour, and in
  public pages requires a commitment's wording to sit under the label
  "Statement from the team" with no `Status:` or `Evidence:` marker nearby.
  Publication policy gains `P-11`, `P-12` and `W-06`.
  `prompts/trust-wall-refresh.md` gains Step 3a.

- **`generate_claims.py`: `claims.json` is generated, as the process always
  said.** Before this release the skill said never to hand-edit `claims.json`,
  but it shipped nothing that generated the file, so every `claims.json` was
  written by hand. The new `validation/generate_claims.py` builds it from the
  ledger. It publishes as claims only entries that have a publishable status,
  are `public_safe`, have `public_wording`, are not deferred and are not
  commitments, and, for `configured`, are proven. Public commitments with an
  owner and human provenance go under `team_statements`. Each entry it holds
  back is printed with the reason. The output is deterministic, and `--check`
  fails if the file on disk differs, for use in CI. Fields the ledger does not
  hold (`verification_method`, `independently_audited`, `certified`) are carried
  over from the existing file, and `T-11` and `T-12` still apply to them. So
  are each claim's public `section` heading, unless `settings.claim_sections`
  maps the ledger category to one, and its position. Neither affects what is
  claimed. Run against two real trust packages written by hand, it reproduced
  every claim exactly. The only differences were defects in the hand-written
  files: a `foundation_version` two releases behind its ledger, and a system
  named by its repository name rather than its configured public name.
  `validation-rules.yaml` gains `paths.config` and `settings.claim_sections`. The refresh, release and
  change-review prompts, the publication-policy checklist and `SKILL.md` now
  call the generator.

- Every new rule is also expressed in `evidence.schema.json` or
  `trust-claim.schema.json` where JSON Schema can express it, matching how
  `E-11` and `E-12` were done.

### Changed

- **`T-04` compares every published claim with its own ledger entry.** It used
  to run inside the loop over a claim's `evidence` list, and only when an
  evidence id equalled the claim id. A claim citing other entries was never
  compared, so its wording could say anything. Now each claim's id must
  resolve to a ledger entry, and the claim's wording **and status** must match
  that entry. Status is new: `T-05` only asks whether the ledger's status is
  publishable, so before this a claim the ledger had downgraded to
  `implemented_unverified` could still say `verified`. The stated
  `claim_kind` check in `T-15` had the same condition and is fixed the same
  way. A hand-edited claim of this shape passed 0.2.2's validator with no
  errors.

- **Phase 4 is "Produce the trust package"**, not "Produce the Trust Wall".
  It writes files the repository publishes itself. A hosted, third-party
  observed trust wall is a different thing, and the old heading let a reader
  take one for the other. File names and prompt names are unchanged.

- **Ownership.** The skill and its IP are owned by **Intransic Holdings Pty
  Ltd**, not Intransic Data Pty Ltd as 0.2.1 recorded. Licence copyright,
  plugin author and marketplace owner updated. The 0.2.1 entry below is left
  as it was released.

### Not done, deliberately

- **Provenance is not mandatory by default.** A validator cannot tell a
  prompt-written entry from a hand-written one, so a blanket requirement would
  fail every existing ledger without catching a prompt-written entry labelled
  `human`. The enforceable form is conditional: an entry that says a prompt
  produced it must carry a complete identity that agrees with itself. Absence
  is counted in an info line. `settings.require_provenance: true` makes it
  mandatory for a repository whose ledger records it throughout.
- **Prompts from before 0.3.0 are not registered.** Entries they produced carry
  no fingerprint, and back-filling one would invent provenance nobody recorded.
- **`T-14` still uses one window.** A published claim's freshness is bounded by
  its ledger entry, which `E-13` now judges per item.
- **No release-assessment schema.** The release report records its prompt
  identity in its header, but reports are not machine-validated.
- **Unlabelled promises are not detected.** A commitment recorded as
  `evidenced` is invisible to `E-15`, `T-15` and `T-16`. The rules keep
  labelled commitments off the claim path, and the prompts tell the model to
  label them.

### Compatibility

Every new field is optional, and every new setting has a built-in default. An
existing 0.2.x ledger gains warnings and info lines but no new errors, with one
exception: under `--release`, undated `operational` and `deployed` evidence
behind a publishable claim blocks until it is re-observed and dated.

An existing `claims.json` can fail the corrected `T-04` where 0.2.2 passed it:
a claim whose id is not a ledger entry, or whose wording or status differs
from that entry. Each of these is a claim that was never checked. Run
`generate_claims.py` and review what it prints as withheld. If a claim you
expected is missing, fix the ledger entry, not the generated file.

## [0.2.2] — 2026-09-18

### Added

- **`infra_posture` conformance kind.** Reads a committed infrastructure
  snapshot and flags any posture the Foundation's `boundaries` or `security`
  sections never mention — a database reachable over the public internet, a
  firewall rule admitting a whole cloud, TLS below 1.2, an application
  authenticating as a server admin. Every other rule works by falsifying a
  claim, which leaves undeclared posture structurally invisible: a Foundation
  cannot contradict a claim nobody made. Declaring a posture satisfies the rule
  even if the declaration accepts it — accounting for it is the bar. Reads a
  snapshot rather than shelling out to a cloud CLI, so validation stays
  reproducible and cloud-agnostic. Documented in `validation/README.md`, with a
  worked four-posture example in `templates/validation-rules.yaml`.

## [0.2.1] — 2026-08-09

### Changed

- **Ownership.** The skill is owned by **Intransic Data Pty Ltd**
  (`intransic.com`). Licence copyright, plugin author, marketplace owner,
  homepage and repository URLs updated.

- **The origin story is de-identified.** It previously named the subject
  repository and described the dropped enforcement attribute by attribute. That
  is a disclosure about a running production service, not an illustration: it
  published the system, the vulnerability class, and — since no test asserts the
  property yet — confirmation that the gap remains open. The mechanism, the
  timing and the lesson are unchanged; the target is gone. `README.md` and
  `reference/process.md`.

## [0.2.0] — 2026-08-09

Two inconsistencies in 0.1.0, both cases where the skill stated a discipline it
did not enforce.

### Added

- **Evidence strength ladder** — `existence` · `implementation` · `behavioural` ·
  `operational` · `deployed` · `independent`, with a per-type default and an
  optional `strength:` field on each evidence item. Recorded in `SKILL.md`,
  `validation-rules.yaml` and `validation/README.md`.
- **`E-11`** — `verified` requires at least one evidence item of `behavioural`
  strength or better. 0.1.0 required only that *some* evidence existed (`E-03`),
  so a single citation of a file that merely exists satisfied it. The claim in
  the origin story could have been marked `verified` on exactly that basis: the
  rate-limit attributes were in source, and nothing executed asserted them.
  Below `behavioural`, the supportable status is `implemented_unverified`,
  which the vocabulary already provided.
- **`E-12`** — no publishable status may rest entirely on `documentation` or
  `git` evidence. `SKILL.md` said "documentation is a claim to be verified,
  never evidence"; nothing stopped a ledger entry being supported by
  documentation alone.
- Both rules also as conditional subschemas in `evidence.schema.json`, so a
  ledger fails on the same grounds where the validators are ported.

### Changed

- **Foundation authority split into two questions.** 0.1.0 said the Foundation
  "outranks every other document in the repository" *and* that implementation
  outranks documentation — which conflict, and would let a stale Foundation
  overrule working code. Now: implementation and executed tests are
  authoritative on **what is currently true**; the Foundation is authoritative
  on **what must remain true** (`change_constraints`, domain invariants). Where
  they disagree, that is a contradiction to record and resolve deliberately,
  never a silent win for either side. `README.md`, `SKILL.md`,
  `reference/process.md`.
- `validate_evidence.py` covers `E-01..E-12`; `_common.py` gains the strength
  model (`EVIDENCE_STRENGTHS`, `DEFAULT_STRENGTH_BY_TYPE`, `evidence_strength`,
  `meets_strength`).
- `prompts/trust-wall-refresh.md` and `prompts/release-validation.md` state the
  strength requirement at the points where a status is upgraded.
- `validation/README.md` records what `E-11` cannot establish: it reads the
  ledger, so it checks that behavioural evidence was *cited*, not that the test
  *passed*.

## [0.1.0] — 2026-08-09

First packaged release. Extracted from a run of the process against a
production .NET backend in July 2026.

### Added

- `skills/intransic/SKILL.md` — entry point, authority order, status
  vocabulary, operating rules, execution sequence.
- `skills/intransic/reference/process.md` — the full ten-phase process.
- `skills/intransic/prompts/` — change review, release validation, trust wall
  refresh, repository review.
- `skills/intransic/templates/` — `intransic.config.yaml`, claim policy,
  publication policy, validation rules.
- `skills/intransic/schemas/` — foundation, evidence and trust-claim JSON
  schemas.
- `skills/intransic/validation/` — `validate_foundation.py`,
  `validate_evidence.py`, `validate_trust_wall.py` and shared helpers.
- Claude Code plugin packaging: marketplace and plugin manifests.

### Changed

- Distribution moved from a manual `cp -R` into `~/.claude/skills/` to
  installation through the Claude Code plugin marketplace. The skill now lives
  at `intransic-skills/skills/intransic/` rather than `intransic-skills/intransic/`.
