#!/usr/bin/env python3
"""Validate the asset manifest and enforce classification for new assets.

Rules enforced (CI runs this on every push / pull request):
  1. manifest.json / IMAGE-MANIFEST.md are up to date with the files on disk
     (delegates to generate_manifest.py --check logic).
  2. Every asset in manifest.json exists on disk, and every image/video on
     disk is in the manifest (no silent additions/removals).
  3. Every asset has a known brand and a confirmed (non-empty) alt text,
     UNLESS it is listed in manifest-exceptions.json as a documented legacy
     exception. New assets are not in the exceptions file, so a new asset
     without brand/alt fails CI.
  4. Exceptions must be real: the path exists, the asset is actually still
     unclassified (stale exceptions must be removed), and each exception
     carries a reason. Exceptions are a shrinking legacy baseline, not a
     permanent bypass: do not add new assets to it.
  5. manifest-overrides.json entries reference existing assets, use an
     allowed brand, a non-empty alt when present, and a valid
     actual_or_illustrative value.

Exit code 0 = valid, 1 = violations (printed one per line).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from generate_manifest import (  # noqa: E402
    ALLOWED_BRANDS, MANIFEST_JSON, ROOT, build_manifest, render_markdown,
    MANIFEST_MD,
)

EXCEPTIONS = ROOT / "manifest-exceptions.json"
OVERRIDES = ROOT / "manifest-overrides.json"
VALID_ACTUALITY = {"actual", "illustrative", "unknown"}


def main() -> int:
    errors: list[str] = []

    # 1. Freshness
    fresh = build_manifest()
    fresh_json = json.dumps(fresh, ensure_ascii=False, indent=2) + "\n"
    if not MANIFEST_JSON.exists() or MANIFEST_JSON.read_text(encoding="utf-8") != fresh_json:
        errors.append("manifest.json is stale - run: python3 tools/generate_manifest.py")
    if not MANIFEST_MD.exists() or MANIFEST_MD.read_text(encoding="utf-8") != render_markdown(fresh):
        errors.append("IMAGE-MANIFEST.md is stale - run: python3 tools/generate_manifest.py")

    assets = {a["path"]: a for a in fresh["assets"]}

    # 2/3. Exceptions baseline
    exceptions: dict[str, dict] = {}
    if EXCEPTIONS.exists():
        try:
            data = json.loads(EXCEPTIONS.read_text(encoding="utf-8"))
            default_reason = (data.get("default_reason") or "").strip()
            for entry in data.get("exceptions", []):
                if default_reason and not (entry.get("reason") or "").strip():
                    entry = {**entry, "reason": default_reason}
                exceptions[entry["path"]] = entry
        except (json.JSONDecodeError, KeyError, TypeError) as exc:
            errors.append(f"manifest-exceptions.json is unreadable: {exc}")

    for path, entry in sorted(exceptions.items()):
        if path not in assets:
            errors.append(f"stale exception (asset not found, remove it): {path}")
            continue
        if not (entry.get("reason") or "").strip():
            errors.append(f"exception without a documented reason: {path}")
        a = assets[path]
        if a["brand"] != "unknown" and a["alt"]:
            errors.append(
                f"stale exception (asset is now classified, remove it): {path}")

    unclassified_new = []
    for path, a in sorted(assets.items()):
        if a["brand"] not in ALLOWED_BRANDS:
            errors.append(f"invalid brand '{a['brand']}': {path}")
        if a["actual_or_illustrative"] not in VALID_ACTUALITY:
            errors.append(f"invalid actual_or_illustrative '{a['actual_or_illustrative']}': {path}")
        missing = []
        if a["brand"] == "unknown":
            missing.append("brand")
        if not a["alt"]:
            missing.append("alt")
        if missing and path not in exceptions:
            unclassified_new.append(f"{path} (missing: {', '.join(missing)})")
    for item in unclassified_new:
        errors.append(
            "unclassified asset not covered by a legacy exception: " + item +
            " - add brand/alt in manifest-overrides.json and re-run the generator")

    # 5. Overrides sanity
    if OVERRIDES.exists():
        try:
            ov = json.loads(OVERRIDES.read_text(encoding="utf-8")).get("assets", {})
        except json.JSONDecodeError as exc:
            errors.append(f"manifest-overrides.json is unreadable: {exc}")
            ov = {}
        for path, entry in sorted(ov.items()):
            if path not in assets:
                errors.append(f"override for non-existent asset: {path}")
            if "brand" in entry and entry["brand"] not in ALLOWED_BRANDS:
                errors.append(f"override with invalid brand '{entry['brand']}': {path}")
            if "alt" in entry and not (entry["alt"] or "").strip():
                errors.append(f"override with empty alt (remove it or confirm text): {path}")
            if entry.get("actual_or_illustrative") not in (None, *VALID_ACTUALITY):
                errors.append(f"override with invalid actual_or_illustrative: {path}")

    if errors:
        print(f"INVALID: {len(errors)} problem(s):", file=sys.stderr)
        for e in errors:
            print(f"  - {e}", file=sys.stderr)
        return 1
    legacy = len(exceptions)
    print(f"OK: {len(assets)} assets valid; {legacy} documented legacy "
          f"exception(s) still unclassified; all other assets have brand + alt.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
