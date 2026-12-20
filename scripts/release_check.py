#!/usr/bin/env python3
"""Build the tree a release would publish, and refuse it if it is not fit to.

The public repository is an output: one commit per release, holding only the
paths in ALLOWLIST, written by nothing except a release. This script builds that
tree and runs the checks a release must pass. It publishes nothing and contacts
nothing.

Usage:  python3 scripts/release_check.py                 build from HEAD
        python3 scripts/release_check.py --tag v0.3.1    build from a tag, and require the versions to equal it
        python3 scripts/release_check.py --worktree      build from the working tree, uncommitted changes included
        ... --out DIR                                    where to build (default: dist/intransic-skill)
Exit:   0 = fit to publish, 1 = a check failed, 2 = could not run

What passing means: the versions agree, every shipped prompt is registered under
its fingerprint, no shipped file matches scripts/release-denylist.txt, and the
manifests parse. It does not mean the content is right, and it cannot see a
finding from a real system that is worded unlike the deny-list.

Standard library only, except PyYAML for the prompt registry (development-only,
the same dependency the validators have).
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Everything a release ships. A path not listed here never leaves this repository.
ALLOWLIST = [
    ".claude-plugin/marketplace.json",
    "intransic-skills",
    "README.md",
    "LICENSE",
    "CHANGELOG.md",
]

SKILL = Path("intransic-skills/skills/intransic")
TEXT_SUFFIXES = {".md", ".yaml", ".yml", ".json", ".py", ".txt", ""}


def git(*args: str) -> str:
    return subprocess.run(["git", "-C", str(ROOT), *args],
                          capture_output=True, text=True, check=True).stdout


def build_from_ref(ref: str, out: Path) -> None:
    data = subprocess.run(["git", "-C", str(ROOT), "archive", "--format=tar", ref, *ALLOWLIST],
                          capture_output=True, check=True).stdout
    with tarfile.open(fileobj=io.BytesIO(data)) as tar:
        tar.extractall(out, filter="data")


def build_from_worktree(out: Path) -> None:
    listed = git("ls-files", "-co", "--exclude-standard", "-z", "--", *ALLOWLIST)
    for rel in filter(None, listed.split("\0")):
        src = ROOT / rel
        if src.is_file():
            dst = out / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--tag")
    ap.add_argument("--worktree", action="store_true")
    ap.add_argument("--out", default="dist/intransic-skill")
    args = ap.parse_args()
    if args.tag and args.worktree:
        print("error: --tag and --worktree are different sources; pass one", file=sys.stderr)
        return 2

    out = (ROOT / args.out).resolve()
    if ROOT.resolve() not in out.parents:
        print(f"error: --out must be inside the repository, got {out}", file=sys.stderr)
        return 2
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)

    try:
        if args.worktree:
            source = "the working tree, uncommitted changes included"
            build_from_worktree(out)
        else:
            ref = args.tag or "HEAD"
            source = f"{ref} ({git('rev-parse', '--short', ref + '^{commit}').strip()})"
            build_from_ref(ref, out)
            if git("status", "--porcelain", "--", *ALLOWLIST).strip():
                print("note: the working tree has uncommitted changes that are NOT in this build")
    except subprocess.CalledProcessError as exc:
        print(f"error: git failed: {exc.stderr.strip() if exc.stderr else exc}", file=sys.stderr)
        return 2

    files = sorted(p for p in out.rglob("*") if p.is_file())
    print(f"Built {len(files)} files from {source}\n   into {out.relative_to(ROOT)}/\n")

    failures: list[str] = []

    def check(name: str, problems: list[str]) -> None:
        print(f"  {'FAIL' if problems else 'ok  '}  {name}")
        for p in problems:
            print(f"          {p}")
        failures.extend(problems)

    # 1. Manifests parse, and every version agrees.
    versions: dict[str, str] = {}
    problems: list[str] = []
    try:
        plugin = json.loads((out / "intransic-skills/.claude-plugin/plugin.json").read_text())
        market = json.loads((out / ".claude-plugin/marketplace.json").read_text())
        versions["plugin.json"] = plugin["version"]
        versions["marketplace.json"] = market["plugins"][0]["version"]
        for key in ("name", "license"):
            if plugin.get(key) != market["plugins"][0].get(key):
                problems.append(f"{key} differs: plugin.json {plugin.get(key)!r}, "
                                f"marketplace.json {market['plugins'][0].get(key)!r}")
    except (OSError, ValueError, KeyError, IndexError) as exc:
        problems.append(f"manifest unreadable: {exc!r}")
    m = re.search(r"^## \[(\d+\.\d+\.\d+)\]", (out / "CHANGELOG.md").read_text(), re.M)
    versions["CHANGELOG.md, newest entry"] = m.group(1) if m else "none found"

    registry: dict = {}
    try:
        import yaml  # type: ignore
        registry = yaml.safe_load((out / SKILL / "validation/prompt-registry.yaml").read_text())
        versions["prompt-registry.yaml skill_version"] = str(registry["skill_version"])
    except ImportError:
        print("error: PyYAML is needed to read the prompt registry "
              "(pip install -r intransic-skills/skills/intransic/validation/requirements.txt)",
              file=sys.stderr)
        return 2
    except (OSError, KeyError, TypeError) as exc:
        problems.append(f"prompt registry unreadable: {exc!r}")
    if args.tag:
        versions["the tag"] = args.tag.removeprefix("v")
    if len(set(versions.values())) > 1:
        problems += [f"{where}: {v}" for where, v in versions.items()]
    check(f"versions agree ({', '.join(sorted(set(versions.values())))})", problems)

    # 2. Every shipped prompt is registered under its fingerprint, for this release.
    problems = []
    release = versions.get("plugin.json", "")
    entries = registry.get("prompts", []) if isinstance(registry, dict) else []
    for prompt in sorted((out / SKILL / "prompts").glob("*.md")):
        digest = hashlib.sha256(prompt.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
        hit = [e for e in entries if e.get("sha256") == digest and e.get("file", "").endswith(prompt.name)]
        if not hit:
            problems.append(f"{prompt.name}: fingerprint {digest[:12]}… is not registered. "
                            "The text changed: bump its version and add a registry entry.")
        elif release not in [str(v) for v in hit[0].get("skill_versions", [])]:
            problems.append(f"{prompt.name}: registered, but its skill_versions does not list {release}")
    check("every prompt is registered for this release", problems)

    # 3. Nothing shipped matches the deny-list.
    patterns = []
    for line in (ROOT / "scripts/release-denylist.txt").read_text().splitlines():
        if line.strip() and not line.lstrip().startswith("#"):
            patterns.append(re.compile(line.strip(), re.I))
    problems = []
    for f in files:
        if f.suffix not in TEXT_SUFFIXES:
            continue
        try:
            lines = f.read_text(encoding="utf-8").splitlines()
        except UnicodeDecodeError:
            continue
        for n, line in enumerate(lines, 1):
            for pat in patterns:
                if pat.search(line):
                    problems.append(f"{f.relative_to(out)}:{n}: matches /{pat.pattern}/")
    check(f"no shipped file matches the deny-list ({len(patterns)} patterns)", problems)

    # 4. Nothing shipped that a build leaves behind.
    junk = [str(f.relative_to(out)) for f in files
            if f.name == ".DS_Store" or "__pycache__" in f.parts or f.suffix == ".pyc"]
    check("no build or editor leftovers", junk)

    # 5. The listing icon exists. Its size is checked by `claude plugin validate`.
    icon = out / "intransic-skills/.claude-plugin/icon.png"
    check("the plugin has a listing icon", [] if icon.is_file() else [f"missing {icon.relative_to(out)}"])

    print()
    if failures:
        print(f"NOT fit to publish: {len(failures)} problem(s).")
        return 1
    print("Fit to publish, as far as these checks go. Also run:  claude plugin validate "
          f"{out.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
