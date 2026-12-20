# Intransic

A repository accumulates claims. Documents describing capabilities that were
never finished, filenames asserting completion, roadmap entries that read as
statements of fact, an interface that implies an implementation behind it. Some
of those claims are true. The rest just persist, and nothing in an ordinary
codebase distinguishes the two.

Intransic is a retrospective process that sorts them, records what supports each
one, and refuses to publish anything the support does not carry.

## The core idea

**Every claim traces to executable evidence** — recorded in an evidence ledger,
and graded by what it actually establishes.

That grading is the part that does the work. A file, a symbol or an attribute in
source shows the code is *present*; only an executed test, a direct observation,
deployed configuration or an external audit shows the behaviour *holds*. A claim
supported by existence alone is `implemented_unverified`, never `verified`, and
the validators enforce the boundary rather than trusting the assessor to feel it.

Public wording lives in that ledger beside its evidence, and the public trust
package is **generated** from it. So a claim cannot drift away from what
supports it through editing, and a claim whose evidence weakens is downgraded
rather than carried forward.

When sources disagree about **what is currently true**, authority runs:
**implementation → executed tests → direct observation → configuration and
schema → infrastructure → documentation last.** Documentation is a claim to be
verified, never evidence.

About **what must remain true**, the Foundation is authoritative — it holds the
ratified invariants and change constraints. Where the two disagree, that is a
contradiction to record and resolve, not a silent win for either.

## What it produces

| Artefact | What it is |
| --- | --- |
| `foundation/` | Canonical description of the system — identity, boundaries, invariants, constraints that must remain true. Authoritative over what must remain true; implementation and executed tests outrank it on what currently is. |
| `intransic/internal/` | Evidence ledger, contradiction register, risk register, maturity map, documentation drift. Internal only. |
| `trust/` | Restrained public trust package, generated from the ledger. |
| `intransic/validation/` | Checks that fail when a claim outruns its evidence. |
| `AGENTS.md` | Operating guide for agents and contributors working in the repository. |

## What's here

| Path | What it is |
| --- | --- |
| [`intransic-skills/`](./intransic-skills/) | The Claude Code plugin |
| [`intransic-skills/skills/intransic/`](./intransic-skills/skills/intransic/) | The skill itself — process, prompts, templates, schemas, validators |
| [`.claude-plugin/marketplace.json`](./.claude-plugin/marketplace.json) | Marketplace manifest, so the plugin can be installed by name |

## Install

In Claude Code:

```
/plugin marketplace add intransic-ai/intransic-skill
```

```
/plugin install intransic@intransic
```

Then, in any repository: *"run the Intransic foundation process here"*, or ask
for a change review, a release validation, or a trust wall refresh.

To remove it: `/plugin uninstall intransic@intransic`.

The validators need Python 3.9+ with PyYAML and jsonschema. They are
**development-only** dependencies and must never be added to an application's
own manifest.

## What a passing validation run means

**"Nothing is claimed that the evidence does not support."** Nothing more.

It does not mean the system is secure, correct, private or compliant. It does
not mean a cited file contains what its explanation claims, that deployed
configuration matches committed configuration, or that no secret has leaked —
the config scan reads the working tree, and a secret removed from `HEAD` remains
in git history.

A trust process that overstates its own assurance has failed at the only thing
it does.

## Origin

Built by running the process against a production .NET backend in July 2026,
then extracting the reusable parts.

That first run is also the argument for the process. An access-control property
had been live-tested and confirmed closed that morning. By the afternoon, while
pinning evidence for that same claim, it was found to be absent — an unrelated
merge had rewritten the file and dropped the enforcement. Nothing failed,
because no test asserted any of it.

Had the trust wall been generated from commit history, or from the assessor's
own verified-that-morning note, it would have published a false security claim
about a live gap.

The durable lesson is recorded in the skill: **a security property not asserted
by a test will eventually be removed by someone who does not know it matters.**

The evidence-strength rule follows directly from it. The enforcement was in
source, which is `implementation` strength, and nothing executed asserted it —
so under `E-11` that claim could never have been marked `verified` in the first
place. The worst available outcome becomes a Trust Wall saying *implemented, not
independently verified*, which is both true and much less dangerous.

The subject repository is not named, and the detail is kept at the level the
lesson needs. Publishing which system, and which specific enforcement, would be
a disclosure about a running production service — not an illustration.
