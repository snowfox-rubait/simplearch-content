#!/usr/bin/env python3
"""Check that every catalog package token exists where its entry says (#15).

validate.py checks token shape; this checks existence. A repo token must
be a package name, a provides entry or a group in the Arch sync DBs
(core, extra, multilib); an AUR token must be an AUR package. A token
found only on the other side is a source mismatch and fails too: pacman
or paru would abort the user's whole transaction on it.

Tokens: every space-separated word of `packageName` (with the entry's
`source`) and every `extraPackages` entry (with its own `source`).

Exit codes, so a red run says at a glance which kind it is:
  0  every token resolves
  1  bad catalog: missing token, source mismatch, selector allowlist drift
  2  could not reach the mirror or the AUR: nothing was decided

Stdlib only, like validate.py. Sync DBs are cached per UTC date under
$SIMPLEARCH_VERIFY_CACHE (default ~/.cache/simplearch-verify), so reruns
on one day do not download them again. ARCH_MIRROR and AUR_RPC_URL
override the endpoints.

Run: python3 scripts/verify_tokens.py
"""
import datetime
import json
import os
import sys
import tarfile
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CATEGORIES = ROOT / "categories"

REPOS = ("core", "extra", "multilib")
ARCH_MIRROR = os.environ.get("ARCH_MIRROR",
                             "https://geo.mirror.pkgbuild.com").rstrip("/")
AUR_RPC_URL = os.environ.get("AUR_RPC_URL",
                             "https://aur.archlinux.org/rpc/v5/info")
CACHE_ROOT = Path(os.environ.get(
    "SIMPLEARCH_VERIFY_CACHE",
    Path.home() / ".cache" / "simplearch-verify"))
AUR_BATCH = 100  # tokens per AUR RPC info request
TIMEOUT = 60
USER_AGENT = "simplearch-content-verify-tokens"

# Selector-concept entries: not software, their packageName is a
# placeholder. This mirrors the app's src/lib/installable.ts
# (CONCEPT_CATEGORY_IDS + PLACEHOLDER_PACKAGE_NAMES), whose excluded-id
# list is pinned in the app's tests/logic.test.ts. Keep the three in
# step. An entry in a concept category, or with a placeholder token, that
# is not listed here fails, so a new concept entry is added on purpose.
CONCEPT_CATEGORY_IDS = ("installation-mode", "desktop-architecture")
PLACEHOLDER_PACKAGE_NAMES = (
    "none", "minimal-base", "desktop-postinstall", "replace-existing",
    "ancient-hardware", "hand-assembled", "full-de",
)
SELECTOR_CONCEPT_IDS = (
    "mode-2-minimal-recommended",
    "mode-4-ancient-hardware",
    "arch-hand-assembled",
    "arch-full-de",
    "no-dm",
)


class Unreachable(Exception):
    """The mirror or the AUR could not be reached or gave a bad answer."""


def collect_tokens(categories_dir=None):
    """Return (tokens, errors) for the catalog.

    tokens: list of (where, token, source), where = "file: package 'id'".
    errors: selector-allowlist problems (unlisted concept entries, stale
    allowlist ids). Entries with a malformed shape are left to validate.py.
    """
    categories_dir = categories_dir or CATEGORIES
    tokens, errors, seen_concepts = [], [], set()
    for f in sorted(Path(categories_dir).glob("*.json")):
        data = json.loads(f.read_text(encoding="utf-8"))
        for pkg in data.get("packages", []):
            pid = pkg.get("id")
            where = f"{f.name}: package {pid!r}"
            pname = pkg.get("packageName")
            names = pname.split() if isinstance(pname, str) else []
            if pid in SELECTOR_CONCEPT_IDS:
                seen_concepts.add(pid)
                continue
            concept = data.get("id") in CONCEPT_CATEGORY_IDS or \
                any(n in PLACEHOLDER_PACKAGE_NAMES for n in names)
            if concept:
                errors.append(
                    f"{where}: selector-concept entry (category "
                    f"{data.get('id')!r}, packageName {pname!r}) is not in "
                    f"SELECTOR_CONCEPT_IDS; add it there on purpose, in step "
                    f"with the app's src/lib/installable.ts")
                continue
            if pkg.get("source") in ("repo", "aur"):
                tokens.extend((where, n, pkg["source"]) for n in names)
            for extra in pkg.get("extraPackages") or []:
                if isinstance(extra, dict) and \
                        extra.get("source") in ("repo", "aur") and \
                        isinstance(extra.get("name"), str):
                    tokens.append((where, extra["name"], extra["source"]))
    for pid in SELECTOR_CONCEPT_IDS:
        if pid not in seen_concepts:
            errors.append(f"SELECTOR_CONCEPT_IDS: {pid!r} is not in the "
                          f"catalog any more; remove it from the allowlist")
    return tokens, errors


def parse_sync_db(fileobj):
    """Read an Arch sync DB tarball; return (names, provides, groups).

    Each package has a `desc` file of %FIELD% blocks. Provides may carry a
    version (`foo=1.2`) or a soname, so the part before '=' is kept.
    """
    names, provides, groups = set(), set(), set()
    with tarfile.open(fileobj=fileobj, mode="r:*") as tar:
        for member in tar:
            if not member.isfile() or not member.name.endswith("/desc"):
                continue
            fields, key = {}, None
            text = tar.extractfile(member).read().decode("utf-8", "replace")
            for line in text.splitlines():
                if line.startswith("%") and line.endswith("%"):
                    key = line.strip("%")
                    fields[key] = []
                elif line and key:
                    fields[key].append(line)
            names.update(fields.get("NAME", []))
            provides.update(p.split("=", 1)[0]
                            for p in fields.get("PROVIDES", []))
            groups.update(fields.get("GROUPS", []))
    return names, provides, groups


def _get(url):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            return resp.read()
    except (urllib.error.URLError, OSError) as e:
        raise Unreachable(f"could not reach {url}: {e}") from e


def load_repo_sets():
    """Download (or reuse today's cached) sync DBs; return the union sets."""
    cache = CACHE_ROOT / datetime.datetime.now(
        datetime.timezone.utc).strftime("%Y-%m-%d")
    cache.mkdir(parents=True, exist_ok=True)
    names, provides, groups = set(), set(), set()
    for repo in REPOS:
        path = cache / f"{repo}.db"
        if not path.exists():
            data = _get(f"{ARCH_MIRROR}/{repo}/os/x86_64/{repo}.db")
            tmp = path.with_suffix(".part")
            tmp.write_bytes(data)
            tmp.replace(path)
        try:
            with path.open("rb") as fh:
                n, p, g = parse_sync_db(fh)
        except tarfile.TarError as e:
            path.unlink()
            raise Unreachable(f"{repo}.db from {ARCH_MIRROR} is not a "
                              f"readable sync DB: {e}") from e
        names |= n
        provides |= p
        groups |= g
    return names, provides, groups


def aur_lookup(tokens):
    """Return the subset of `tokens` that are AUR package names."""
    found, tokens = set(), sorted(set(tokens))
    for i in range(0, len(tokens), AUR_BATCH):
        query = urllib.parse.urlencode(
            [("arg[]", t) for t in tokens[i:i + AUR_BATCH]])
        raw = _get(f"{AUR_RPC_URL}?{query}")
        try:
            answer = json.loads(raw)
        except ValueError as e:
            raise Unreachable(f"AUR RPC gave non-JSON: {e}") from e
        if answer.get("type") == "error" or "results" not in answer:
            raise Unreachable(f"AUR RPC error: {answer.get('error', answer)}")
        found.update(r["Name"] for r in answer["results"])
    return found


def check(tokens, repo_sets, aur_names):
    """Return one error per token that does not resolve from its source."""
    names, provides, groups = repo_sets
    in_repos = names | provides | groups
    errors = []
    for where, token, source in tokens:
        repo_hit, aur_hit = token in in_repos, token in aur_names
        if source == "repo" and not repo_hit:
            errors.append(
                f"{where}: token {token!r} is labelled repo but is only on "
                f"the AUR (source mismatch)" if aur_hit else
                f"{where}: token {token!r} is labelled repo but is not in "
                f"core/extra/multilib (name, provides or group) nor the AUR")
        elif source == "aur" and repo_hit:
            # Fails even if the AUR still has it: paru resolves repo
            # packages first, and an AUR copy of a moved package is stale.
            errors.append(
                f"{where}: token {token!r} is labelled aur but is in the "
                f"official repos (source mismatch)")
        elif source == "aur" and not aur_hit:
            errors.append(
                f"{where}: token {token!r} is labelled aur but is not an AUR "
                f"package nor in core/extra/multilib")
    return errors


def main():
    tokens, errors = collect_tokens()
    try:
        repo_sets = load_repo_sets()
        in_repos = repo_sets[0] | repo_sets[1] | repo_sets[2]
        # AUR: every aur token, plus repo tokens missing from the repos
        # (to tell "AUR-only" apart from "exists nowhere").
        ask = {t for _, t, s in tokens if s == "aur" or t not in in_repos}
        aur_names = aur_lookup(ask)
    except Unreachable as e:
        print(f"UNREACHABLE (exit 2, no token was judged): {e}")
        return 2
    errors += check(tokens, repo_sets, aur_names)
    if errors:
        print(f"FAILED: {len(errors)} problem(s):")
        for e in errors:
            print(f"  - {e}")
        return 1
    n_repo = sum(1 for t in tokens if t[2] == "repo")
    print(f"OK: {len(tokens)} tokens resolve ({n_repo} repo, "
          f"{len(tokens) - n_repo} aur); {len(SELECTOR_CONCEPT_IDS)} "
          f"selector-concept entries skipped.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
