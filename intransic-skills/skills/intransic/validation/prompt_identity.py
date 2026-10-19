#!/usr/bin/env python3
"""Print the provenance block for a ledger entry produced by an Intransic prompt,
or check that every installed prompt is registered (rule E-14).

A status a model assigned means "the claim holds, under the question we asked".
Recording only the first half makes a later re-derivation indistinguishable from
a re-interpretation: the code changing and the prompt changing produce the same
row. This records the second half.

Two identifiers, doing different jobs:
  prompt_version   declared by a human in prompt-registry.yaml. Readable; can be forgotten.
  prompt_sha256    derived from the prompt text. Cannot be forgotten.

An unregistered fingerprint is a prompt that changed without anyone saying so.

Usage:  python3 intransic/validation/prompt_identity.py intransic/prompts/<name>.md [--model M]
        python3 intransic/validation/prompt_identity.py --check
Exit:   0 = ok, 1 = unregistered prompt (with --check, or the named prompt), 2 = missing file
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import (  # type: ignore  # noqa: E402
    REPO_ROOT, load_prompt_registry, load_rules, prompt_paths, prompt_sha256,
)


def _git(*args: str) -> str | None:
    try:
        out = subprocess.run(["git", "-C", str(REPO_ROOT), *args],
                             capture_output=True, text=True, check=True)
    except (OSError, subprocess.CalledProcessError):
        return None
    return out.stdout.strip()


def check(prompts_dir: Path, registry: dict | None) -> int:
    if registry is None:
        print("ERROR: no prompt registry found", file=sys.stderr)
        return 2
    bad = 0
    for p in sorted(prompts_dir.glob("*.md")):
        rec = registry["by_sha"].get(prompt_sha256(p))
        if rec is None:
            bad += 1
            print(f"  UNREGISTERED  {p.name}  {prompt_sha256(p)}")
        elif rec.get("file") != p.name:
            bad += 1
            print(f"  MISFILED      {p.name}  fingerprint is registered as {rec.get('file')}")
        else:
            print(f"  ok            {p.name}  version {rec.get('version')}")
    return 1 if bad else 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("prompt", nargs="?", help="path to the prompt file that was followed")
    ap.add_argument("--model", default="", help="model that ran the prompt")
    ap.add_argument("--check", action="store_true",
                    help="verify every installed prompt is registered")
    args = ap.parse_args()

    prompts_dir, registry_path = prompt_paths(load_rules())
    registry = load_prompt_registry(registry_path)

    if args.check:
        return check(prompts_dir, registry)
    if not args.prompt:
        ap.error("name a prompt file, or pass --check")

    path = Path(args.prompt)
    if not path.is_file():
        print(f"ERROR: prompt not found: {path}", file=sys.stderr)
        return 2
    sha = prompt_sha256(path)
    rec = (registry or {}).get("by_sha", {}).get(sha)

    commit = _git("rev-parse", "--short", "HEAD")
    # The subject is the code under assessment, not the assessment: the ledger,
    # Foundation and Trust Wall are being edited while this runs.
    dirty = bool(_git("status", "--porcelain", "--untracked-files=no", "--", ".",
                      ":(exclude)intransic", ":(exclude)foundation", ":(exclude)trust"))

    print("provenance:")
    print("  produced_by: prompt")
    print(f"  skill_version: \"{(registry or {}).get('skill_version', '') or 'UNKNOWN'}\"")
    print(f"  prompt_file: {path.name}")
    print(f"  prompt_version: \"{rec.get('version') if rec else 'UNREGISTERED'}\"")
    print(f"  prompt_sha256: {sha}")
    if args.model:
        print(f"  model: {args.model}")
    print(f"  produced_on: \"{date.today().isoformat()}\"")
    if commit:
        print(f"  subject_commit: {commit}")
    if dirty:
        print("  subject_dirty: true")

    if rec is None:
        print(f"\nWARNING: {path.name} matches no registered fingerprint. Statuses it produces "
              f"are unattributable until it is registered with a version.", file=sys.stderr)
        return 1
    if dirty:
        print("\nWARNING: the working tree has uncommitted changes. A status assessed "
              "against it is attributable to no revision.", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
