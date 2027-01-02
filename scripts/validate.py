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

# systemd unit names for `services` / `userServices` (#51). The app's
# scriptEngine.ts interpolates these into `systemctl enable` lines, so a
# shell metacharacter here would run in the user's generated script.
# Same pattern as the app's compile-catalog.mjs; keep the two in step.
SERVICE_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9@._-]*(\.service)?$")
SERVICE_KEYS = ("services", "userServices")

# Enum fields. These mirror the app's types (simplearch
# src/types/catalog.ts): PackageItem.source, Category.selectionType and
# Category.dependsOn.condition. The app's getActiveCategories() treats an
# unknown condition as "always visible", so a typo here would silently
# un-gate a category; keep these in step with that evaluator. Tuples, not
# sets: a list or object in the JSON is then reported, not a TypeError.
PACKAGE_SOURCES = ("repo", "aur")
SELECTION_TYPES = ("single", "multi")
DEPENDS_CONDITIONS = ("includes", "equals", "not-equals")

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
    category_packages = {}  # category id -> set of package ids
    depends = []  # (file name, category id, dependsOn), checked at the end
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
        pkg_ids = category_packages.setdefault(data["id"], set())
        if data["selectionType"] not in SELECTION_TYPES:
            err(f"{f.name}: selectionType {data['selectionType']!r} not one "
                f"of {list(SELECTION_TYPES)}")
        if "dependsOn" in data:
            depends.append((f.name, data["id"], data["dependsOn"]))
        if not isinstance(data["packages"], list) or not data["packages"]:
            err(f"{f.name}: packages must be a non-empty array")
            continue
        for pkg in data["packages"]:
            total_packages += 1
            # Missing keys are reported and the entry's other checks still
            # run; only the checks that read a missing key are skipped, so
            # one run lists every problem in the entry (#9).
            pmissing = REQUIRED_PACKAGE_KEYS - pkg.keys()
            if pmissing:
                err(f"{f.name}: package {pkg.get('id', '?')!r} missing "
                    f"required keys {sorted(pmissing)}")
            if "id" in pkg:
                if pkg["id"] in pkg_ids:
                    err(f"{f.name}: duplicate package id {pkg['id']!r}")
                pkg_ids.add(pkg["id"])
            where = f"{f.name}: package {pkg.get('id', '?')!r}"
            if "source" in pkg and pkg["source"] not in PACKAGE_SOURCES:
                err(f"{where}: source {pkg['source']!r} not one of "
                    f"{list(PACKAGE_SOURCES)}")
            # A bad packageName is reported and the entry's other checks
            # still run, so one run lists every problem in it (#9).
            pname = pkg.get("packageName")
            pname_tokens = []
            if "packageName" not in pkg:
                pass  # already reported as a missing key
            elif not isinstance(pname, str) or not pname.split():
                err(f"{where}: packageName must be a non-empty string")
            else:
                pname_tokens = pname.split()
                for token in pname_tokens:
                    if not PACKAGE_NAME_RE.match(token):
                        err(f"{where}: packageName token {token!r} is not a "
                            f"valid package name (want "
                            f"{PACKAGE_NAME_RE.pattern})")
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
                            set(extra_tokens) & set(pname_tokens):
                        err(f"{where}: extraPackages duplicates a package "
                            f"already in packageName/extraPackages")
            for key in SERVICE_KEYS:
                # `key not in pkg`, not `is None`: a JSON null must fail
                # here too, as it does in the app's compile-catalog.mjs.
                if key not in pkg:
                    continue
                units = pkg[key]
                if not isinstance(units, list) or not units:
                    err(f"{where}: {key} must be a non-empty array of "
                        f"systemd unit names")
                    continue
                for unit in units:
                    if not isinstance(unit, str) or \
                            not SERVICE_NAME_RE.fullmatch(unit):
                        err(f"{where}: {key} token {unit!r} is not a valid "
                            f"systemd unit name (want "
                            f"{SERVICE_NAME_RE.pattern})")
            # Skipped when packageName itself is invalid: that error already
            # says what to fix, and the bundle count would only repeat it.
            name = pkg.get("name")
            if pname_tokens and isinstance(name, str) and " + " in name and \
                    len(pname_tokens) + len(extra_tokens) < 2 and \
                    pkg.get("id") not in ALLOWED_SINGLE_TOKEN_BUNDLES:
                err(f"{where}: bundle name {name!r} but only "
                    f"{pname!r} installs; the rest of the bundle is missing")
            if "name" in pkg and (not isinstance(name, str) or
                                  not name.strip()):
                err(f"{where}: name must be a non-empty string")
            if isinstance(name, str):
                norm_name = re.sub(r"[^a-z0-9]", "", name.lower())
                if norm_name in seen_names and \
                        norm_name not in ALLOWED_DUPLICATE_NAMES:
                    err(f"{where}: duplicate software name {name!r} "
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
    for fname, cat_id, dep in depends:
        validate_depends_on(fname, cat_id, dep, category_packages)
    return len(files), total_packages


def validate_depends_on(fname, cat_id, dep, category_packages):
    """dependsOn = {category, value?, condition?}, as the app types it:
    value is a package id (or list of ids) in the target category;
    condition defaults to "includes" in the app when absent."""
    where = f"{fname}: dependsOn"
    if not isinstance(dep, dict) or "category" not in dep:
        err(f"{where} must be an object with a 'category' key, got {dep!r}")
        return
    target = dep["category"]
    if target == cat_id:
        err(f"{where}: category {target!r} depends on itself")
        return
    if not isinstance(target, str) or target not in category_packages:
        err(f"{where}: category {target!r} is not an existing category id")
        return
    if "value" in dep:
        value = dep["value"]
        values = value if isinstance(value, list) else [value]
        if not values or not all(isinstance(v, str) for v in values):
            err(f"{where}: value must be a package id or a non-empty list "
                f"of package ids, got {value!r}")
        else:
            for v in values:
                if v not in category_packages[target]:
                    err(f"{where}: value {v!r} is not a package id in "
                        f"category {target!r}")
    if "condition" in dep and dep["condition"] not in DEPENDS_CONDITIONS:
        err(f"{where}: condition {dep['condition']!r} not one of "
            f"{list(DEPENDS_CONDITIONS)}")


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
