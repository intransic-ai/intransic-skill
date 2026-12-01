# Prompt — Trust Wall Refresh

Update the public Trust Wall to reflect current evidence. **Update only claims whose evidence changed. Preserve stable evidence IDs. Downgrade where support has weakened.**

---

## Inputs
- Repository changes since `intransic.config.yaml` → `known_state.assessed_commit`
- `intransic/internal/evidence-ledger.yaml`, `trust/`, `intransic/config/publication-policy.yaml`

---

## Instructions

### Step 0 — Record the prompt
```bash
python3 intransic/validation/prompt_identity.py intransic/prompts/trust-wall-refresh.md --model <model>
```
Paste the printed block as `provenance` on every ledger entry whose status or wording you change (`E-14`). A status you set is a verdict this prompt produced, and is not interpretable later without it. If it prints `UNREGISTERED`, say so in the output: nothing this run changes can be attributed to a known prompt.

### Step 1 — Scope the refresh
Identify changes since the last validation. A claim needs revisiting only if a change touched its supporting evidence — implementation, test, configuration or schema. **Do not rewrite claims whose evidence is untouched.** Churn destroys the traceability the ledger exists to provide.

### Step 2 — Re-verify affected claims
For each affected claim:
1. Does the cited implementation still exist and behave as described?
2. Does the cited test still exist and **still pass**?
3. Does the cited configuration still hold the cited value?
4. Has anything appeared that *contradicts* it?

Re-verify by execution and inspection — not by reading the previous assessment.

When you repeat an `operational` or `deployed` observation, set that item's `observed_on` to today. Leave it alone if you did not look again. Those strengths carry a shorter freshness window than tests (`E-13`), and the date is what the window is measured from.

### Step 3 — Apply status changes

| Situation | Action |
|---|---|
| Evidence unchanged | Leave the claim alone; update `last_validated` only if genuinely re-checked |
| Evidence strengthened (test added, observation made) | Upgrade, e.g. `implemented_unverified` → `verified` — only once `behavioural` evidence or better exists (`E-11`) |
| Evidence weakened (test now failing, control removed) | **Downgrade immediately** |
| Evidence contradicted | Set `contradicted`, `public_safe: false`, **remove from the Trust Wall**, log in the contradiction register |
| Capability removed | Mark `deprecated` or delete; remove the public claim |

**Downgrade rules:**
- A previously verified claim whose test now fails is **not** still verified.
- A claim whose only remaining support is that the code still exists is `implemented_unverified`, not `verified` — deleting a test downgrades the claim it carried.
- A control removed by a later change is **not** still verified — even if a commit message says it was implemented. Verify current code, never history.
- When in doubt, downgrade. Under-claiming is recoverable; over-claiming is not.

### Step 3a — Keep commitments off the wall
Not every statement a reader wants is a fact. Each ledger entry is one of three kinds, recorded as `claim_kind`:

| Kind | What it is | On the wall |
|---|---|---|
| `evidenced` (default) | A fact the ledger records | A claim, with status and evidence |
| `configured` | Behaviour set in code or config | A claim **only if** the ledger proves the behaviour: `behavioural` evidence or stronger. A setting in a file is intent, not behaviour. Otherwise treat it as a commitment. |
| `commitment` | A promise or a decision: terms the team will honour, a release to pin to, keeping something out of scope | **Never a claim.** At most a statement from the team. |

For a commitment:
- **Do not draft its wording.** A drafted promise is generated text asserting something no evidence supports. Record the question in the ledger with `public_safe: false` and no `public_wording`, and leave it for a named person to answer. List it in your output under `AWAITING THE TEAM`.
- Once a person has written the wording, they set `public_safe: true`, `owner`, and `provenance: {produced_by: human, author: …}`. `E-15` refuses a public commitment that a prompt produced.
- It is published in `claims.json` under `team_statements`, not `claims`, with `presented_as: statement_from_team`. On a page it sits under the label **Statement from the team**, with its owner and date, and with no `Status:` or `Evidence:` marker. `T-15` refuses a claim resting on a commitment, and `T-16` refuses a team statement that is unlabelled or carries a verification marker.
- Its status is never `verified`, `implemented_unverified` or `partial`, because those describe implementation. Use `planned` for a commitment to future work, otherwise `unknown`.

If a claim you are refreshing turns out to be a commitment that was published as a fact, **withdraw it from `claims` and disclose the withdrawal** (Step 6), even if the team stands behind it. It can come back as a statement from the team.

### Step 4 — Preserve identifiers
**Never renumber an evidence ID.** External readers may reference them. If a claim is withdrawn, retire its ID — do not reuse it. If a claim is split, keep the original ID for the primary claim and allocate a new one for the remainder.

### Step 5 — Check for newly publishable claims
Has anything previously withheld become publishable? Check especially claims deferred pending another fix (`publication_deferred_until` in the ledger). If the blocking condition has cleared **and been re-verified**, restore the public wording.

### Step 6 — Disclose material new limitations
If the refresh reveals a new gap, add it to `trust/limitations.md`. Do not quietly drop a claim — a reader who saw it before deserves to know it was withdrawn. If a claim was withdrawn because of an unremediated security finding, follow publication policy `P-04`: withhold the specifics, but ensure `limitations.md` still discloses that a withheld category exists.

### Step 7 — Regenerate and validate
Regenerate `trust/claims.json` from the ledger — **never hand-edit it**, and never hand-edit claim wording in `trust/*.md` (rule `T-04` will fail):

```bash
python3 intransic/validation/generate_claims.py
```

It prints every entry it held back, with the reason. Check that list against your WITHDRAWN and AWAITING THE TEAM sections: an entry you expected on the wall that appears there is a ledger problem to fix in the ledger, not in `claims.json`. Then:

```bash
python3 intransic/validation/validate_evidence.py
python3 intransic/validation/validate_foundation.py
python3 intransic/validation/validate_trust_wall.py
```

Update `last_validated` across `trust/` and `known_state.assessed_commit` in the config.

---

## Output format

```
TRUST WALL REFRESH
Commit range: <from>..<to>        Date: <date>
Prompt: trust-wall-refresh.md <prompt_version> sha256 <prompt_sha256>

CLAIMS REVIEWED:   <n>       UNCHANGED: <n>

UPGRADED
  <ID>: <old> → <new> — <new evidence>

DOWNGRADED
  <ID>: <old> → <new> — <what weakened>

WITHDRAWN
  <ID>: <reason> — <disclosed in limitations? yes/no>

NEWLY PUBLISHED
  <ID>: <status> — <evidence that unblocked it>

TEAM STATEMENTS
  <ID>: published | withdrawn — owner <owner>
AWAITING THE TEAM
  <ID>: <the commitment question — no drafted answer>

NEW LIMITATIONS DISCLOSED
  <items added to limitations.md>

VALIDATION
  <results; deviations from expected failures>

NET: <n> published (was <n>)
```

---

## Rules

1. **Verify current code, never commit history.** A fix present in history may have been reverted — this occurred on 2026-07-25, and publishing from history would have produced a false public claim.
2. **Removal requires disclosure.** Silently dropping a claim is a form of misrepresentation.
3. **Never publish to fill a gap.** A shorter, fully-supported wall beats a comprehensive one with a weak claim in it.
4. **Preserve wording discipline.** Public wording lives in the ledger; pages are generated from it.
5. **A promise is not a fact.** A commitment never appears as a verified claim. If it appears at all, it is labelled as a statement from the team, in a person's words.
