#!/usr/bin/env python3
"""Validate SimpleArch content: category JSON shape, duplicate
detection across the catalog, and guide references.

Standalone (stdlib only) so content PRs are gated without the website
repo. The website build re-validates by compiling the catalog; this
catches breakage earlier, in the repo where the change is made.
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CATEGORIES = ROOT / "categories"
GUIDE = ROOT / "guides" / "simplearch-guide"

REQUIRED_CATEGORY_KEYS = {
    "id", "name", "shortDesc", "detailedDesc", "icon",
    "phase", "order", "selectionType", "optional", "packages",
}
REQUIRED_PACKAGE_KEYS = {"id", "name", "packageName", "source", "description"}
FILENAME_RE = re.compile(r"^(\d{2})-([a-z0-9-]+)\.json$")
REF_RE = re.compile(r"""(?:src|href)\s*=\s*["']([^"']+)["']""")

# Duplicate detection: the same software must not enter the catalog
# twice under different ids/categories. No legitimate duplicates exist
# today; if one ever does (e.g. same package offered for two genuinely
# different purposes), add its packageName/name/url here with a comment
# explaining why, instead of weakening the checks.
ALLOWED_DUPLICATE_PACKAGE_NAMES = set()
ALLOWED_DUPLICATE_NAMES = set()
ALLOWED_DUPLICATE_URLS = set()
URL_KEYS = ("websiteUrl", "githubUrl")

# Bundle guard: an entry named as a bundle ("X + Y") must install all
# of it. Tokens come from packageName (space-separated, all from
# `source`) plus extraPackages (per-token source for mixed repo+AUR
# bundles, schema added 2026-12-23). Single-token bundles silently
# installed only X (found 2026-12-23). Allowlisted: the Mode 2
# selector concept, not a package.
ALLOWED_SINGLE_TOKEN_BUNDLES = {
    "mode-2-minimal-recommended",  # selector concept, not installable
}
PACKAGE_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9@._+-]*$")

errors = []


def err(msg):
    errors.append(msg)


def validate_categories():
    files = sorted(CATEGORIES.glob("*.json"))
    if not files:
        err("categories/: no category JSON files found")
        return 0, 0
    seen_ids = {}
    seen_package_names = {}
    seen_names = {}
    seen_urls = {}
    total_packages = 0
    for f in files:
        m = FILENAME_RE.match(f.name)
        if not m:
            err(f"{f.name}: filename must match NN-<id>.json")
            continue
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except Exception as e:  # noqa: BLE001 - report any parse failure
            err(f"{f.name}: invalid JSON: {e}")
            continue
        missing = REQUIRED_CATEGORY_KEYS - data.keys()
        if missing:
            err(f"{f.name}: missing required keys {sorted(missing)}")
            continue
        if data["id"] != m.group(2):
            err(f"{f.name}: id {data['id']!r} does not match filename")
        if data["id"] in seen_ids:
            err(f"{f.name}: duplicate category id {data['id']!r} "
                f"(also in {seen_ids[data['id']]})")
        seen_ids[data["id"]] = f.name
        if not isinstance(data["packages"], list) or not data["packages"]:
            err(f"{f.name}: packages must be a non-empty array")
            continue
        pkg_ids = set()
        for pkg in data["packages"]:
            total_packages += 1
            pmissing = REQUIRED_PACKAGE_KEYS - pkg.keys()
            if pmissing:
                err(f"{f.name}: package {pkg.get('id', '?')!r} missing "
                    f"required keys {sorted(pmissing)}")
                continue
            if pkg["id"] in pkg_ids:
                err(f"{f.name}: duplicate package id {pkg['id']!r}")
            pkg_ids.add(pkg["id"])
            where = f"{f.name}: package {pkg['id']!r}"
            pname = pkg["packageName"]
            if pname in seen_package_names and \
                    pname not in ALLOWED_DUPLICATE_PACKAGE_NAMES:
                err(f"{where}: duplicate packageName {pname!r} "
                    f"(also {seen_package_names[pname]})")
            seen_package_names.setdefault(pname, where)
            extra_tokens = []
            extras = pkg.get("extraPackages")
            if extras is not None:
                if not isinstance(extras, list) or not extras:
                    err(f"{where}: extraPackages must be a non-empty array "
                        f"of {{name, source}} objects")
                else:
                    for extra in extras:
                        if not isinstance(extra, dict) or \
                                set(extra) != {"name", "source"} or \
                                not isinstance(extra["name"], str) or \
                                not PACKAGE_NAME_RE.match(extra["name"]) or \
                                extra["source"] not in ("repo", "aur"):
                            err(f"{where}: invalid extraPackages entry "
                                f"{extra!r} (want {{name, source: repo|aur}})")
                        else:
                            extra_tokens.append(extra["name"])
                    if len(set(extra_tokens)) != len(extra_tokens) or \
                            set(extra_tokens) & set(pname.split()):
                        err(f"{where}: extraPackages duplicates a package "
                            f"already in packageName/extraPackages")
            if " + " in pkg["name"] and \
                    len(pname.split()) + len(extra_tokens) < 2 and \
                    pkg["id"] not in ALLOWED_SINGLE_TOKEN_BUNDLES:
                err(f"{where}: bundle name {pkg['name']!r} but only "
                    f"{pname!r} installs; the rest of the bundle is missing")
            norm_name = re.sub(r"[^a-z0-9]", "", pkg["name"].lower())
            if norm_name in seen_names and \
                    norm_name not in ALLOWED_DUPLICATE_NAMES:
                err(f"{where}: duplicate software name {pkg['name']!r} "
                    f"(also {seen_names[norm_name]})")
            seen_names.setdefault(norm_name, where)
            for key in URL_KEYS:
                url = pkg.get(key)
                if not url:
                    continue
                norm_url = url.strip().lower().rstrip("/")
                if norm_url in seen_urls and \
                        norm_url not in ALLOWED_DUPLICATE_URLS:
                    err(f"{where}: duplicate {key} {url!r} "
                        f"(also {seen_urls[norm_url]})")
                seen_urls.setdefault(norm_url, where)
    return len(files), total_packages


def validate_guide():
    index = GUIDE / "index.html"
    if not index.exists():
        err("guides/simplearch-guide/index.html: missing")
        return 0
    refs = 0
    for html in GUIDE.rglob("*.html"):
        text = html.read_text(encoding="utf-8", errors="replace")
        for ref in REF_RE.findall(text):
            if ref.startswith(("http://", "https://", "#", "mailto:",
                               "data:", "javascript:")):
                continue
            target = ref.split("#")[0].split("?")[0]
            if not target:
                continue
            refs += 1
            if not (html.parent / target).resolve().exists():
                err(f"{html.relative_to(ROOT)}: referenced file missing: {ref}")
    return refs


def main():
    n_cat, n_pkg = validate_categories()
    n_refs = validate_guide()
    if errors:
        print(f"FAILED: {len(errors)} problem(s):")
        for e in errors:
            print(f"  - {e}")
        return 1
    print(f"OK: {n_cat} categories, {n_pkg} packages, "
          f"{n_refs} guide references resolve.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
