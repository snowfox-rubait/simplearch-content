#!/usr/bin/env python3
"""Validate SimpleArch content: category JSON shape + guide references.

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

errors = []


def err(msg):
    errors.append(msg)


def validate_categories():
    files = sorted(CATEGORIES.glob("*.json"))
    if not files:
        err("categories/: no category JSON files found")
        return 0, 0
    seen_ids = {}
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
