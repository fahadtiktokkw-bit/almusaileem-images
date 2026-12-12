#!/usr/bin/env python3
"""Generate the unified asset manifest for this repository.

Scans every image/video asset in the repo (no file is moved or renamed),
classifies it cautiously from its path/name, merges human-curated overrides
from manifest-overrides.json, and writes:

  * manifest.json       - machine-readable manifest, one entry per asset
  * IMAGE-MANIFEST.md   - human-readable summary generated from the same data

Usage:
  python3 tools/generate_manifest.py           # regenerate both files
  python3 tools/generate_manifest.py --check   # fail if committed files are stale

Stdlib only, deterministic output (sorted paths, no timestamps), so the
--check result is identical locally and in CI.

Classification policy (deliberately conservative):
  * brand comes from explicit brand tokens in the path/name, else "unknown".
  * alt text is NEVER invented: it only comes from manifest-overrides.json.
    Assets without a curated alt get alt="" and status "needs_alt".
  * actual_or_illustrative is "illustrative" only when the name says so
    (illustrated/render/mockup/...), "actual" only when the name explicitly
    says so (owner-confirmed/actual-photo/...), otherwise "unknown".
    A human can confirm either value per-asset in manifest-overrides.json.
"""
from __future__ import annotations

import json
import re
import struct
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MANIFEST_JSON = ROOT / "manifest.json"
MANIFEST_MD = ROOT / "IMAGE-MANIFEST.md"
OVERRIDES = ROOT / "manifest-overrides.json"

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg", ".avif", ".bmp", ".tif", ".tiff", ".ico"}
VIDEO_EXTS = {".mp4", ".mov", ".webm", ".m4v"}
SKIP_DIRS = {".git", ".github", "tools", "__pycache__", "node_modules"}

ALLOWED_BRANDS = {
    "almusaileem",          # المسيليم للأصباغ والديكور
    "almaghair",            # المغاير لتشييد المباني
    "tajdeed-hamamat",      # تجديد حمامات الكويت
    "sabbagh-kuwait",       # صباغ الكويت
    "stone-substitute",     # بديل الحجر
    "microcement-kuwait",   # المايكروسمنت الكويتي
    "dar-wa-ikhtiyar",      # دار واختيار الكويت
    "alkhattaba",           # خطابة الكويت أم عبدالعزيز
    "marja-services",       # مرجع لخدمات الكويت
    "unknown",
}

# Ordered: specific brands first, generic "almusaileem" last, because this
# repository itself is named after Almusaileem and many paths mention it
# even when the asset belongs to another brand.
BRAND_RULES = [
    ("almaghair", ["almaghair", "al-maghair", "المغاير"]),
    ("tajdeed-hamamat", ["tajdeed", "hamamat", "تجديد-حمامات", "تجديد_حمامات"]),
    ("dar-wa-ikhtiyar", ["darwakhtiyar", "dar-wa-ikhtiyar", "دار-واختيار"]),
    ("alkhattaba", ["alkhattaba", "khattaba", "خطابة", "الخطابة"]),
    ("marja-services", ["marja-services", "marja_services", "مرجع-لخدمات", "مرجع_لخدمات"]),
    ("stone-substitute", ["stonesubstitute", "stone-substitute", "stone_substitute",
                          "stone-alternative", "stone_alternative", "بديل-الحجر", "بديل_الحجر"]),
    ("sabbagh-kuwait", ["sabbagh", "painter-kuwait", "painter_kuwait", "painterkwt", "صباغ"]),
    ("microcement-kuwait", ["microcement-kuwait", "microcement_kuwait", "المايكروسمنت-الكويتي"]),
    ("almusaileem", ["almusaileem", "almusailem", "almisilem", "المسيليم"]),
]

ILLUSTRATIVE_TOKENS = ["illustrat", "render", "mockup", "ai-generated", "ai_generated",
                       "generated-image", "تصميم-توضيحي", "توضيحي"]
ACTUAL_TOKENS = ["owner-confirmed", "owner_confirmed", "actual-photo", "actual_photo",
                 "real-photo", "real_photo", "project-photo", "project_photo",
                 "صورة-فعلية", "صورة_فعلية", "مشروع-فعلي"]

USAGE_RULES = [
    ("carousel", ["carousel", "كاروسيل"]),
    ("story", ["story", "stories", "ستوري"]),
    ("reel", ["reel", "ريل"]),
    ("logo", ["logo", "شعار"]),
    ("icon", ["icon", "favicon", "أيقونة"]),
    ("banner", ["banner", "cover", "header", "بانر", "غلاف"]),
    ("web", ["docs/", "website", "web-", "موقع"]),
]


def classify_brand(rel_path: str) -> str:
    low = rel_path.lower()
    for brand, tokens in BRAND_RULES:
        if any(tok in low for tok in tokens):
            return brand
    return "unknown"


def classify_actuality(rel_path: str) -> str:
    low = rel_path.lower()
    if any(tok in low for tok in ILLUSTRATIVE_TOKENS):
        return "illustrative"
    if any(tok in low for tok in ACTUAL_TOKENS):
        return "actual"
    return "unknown"


def classify_usage(rel_path: str, asset_type: str) -> str:
    low = rel_path.lower()
    for usage, tokens in USAGE_RULES:
        if any(tok in low for tok in tokens):
            return usage
    return "video" if asset_type == "video" else "unknown"


# --- dimensions / duration, stdlib header parsing only ---------------------

def image_dimensions(path: Path):
    try:
        data = path.read_bytes()[:262144]
    except OSError:
        return None
    ext = path.suffix.lower()
    try:
        if ext == ".png" and data[:8] == b"\x89PNG\r\n\x1a\n":
            w, h = struct.unpack(">II", data[16:24])
            return {"width": w, "height": h}
        if ext == ".gif" and data[:6] in (b"GIF87a", b"GIF89a"):
            w, h = struct.unpack("<HH", data[6:10])
            return {"width": w, "height": h}
        if ext == ".bmp" and data[:2] == b"BM":
            w, h = struct.unpack("<ii", data[18:26])
            return {"width": abs(w), "height": abs(h)}
        if ext in (".jpg", ".jpeg"):
            i = 2
            while i + 9 < len(data):
                if data[i] != 0xFF:
                    i += 1
                    continue
                marker = data[i + 1]
                if marker in (0xC0, 0xC1, 0xC2):
                    h, w = struct.unpack(">HH", data[i + 5:i + 9])
                    return {"width": w, "height": h}
                if marker in (0xD8, 0xD9) or 0xD0 <= marker <= 0xD7:
                    i += 2
                    continue
                seg = struct.unpack(">H", data[i + 2:i + 4])[0]
                i += 2 + seg
            return None
        if ext == ".webp" and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
            chunk = data[12:16]
            if chunk == b"VP8X":
                w = int.from_bytes(data[24:27], "little") + 1
                h = int.from_bytes(data[27:30], "little") + 1
                return {"width": w, "height": h}
            if chunk == b"VP8L":
                bits = int.from_bytes(data[21:25], "little")
                return {"width": (bits & 0x3FFF) + 1, "height": ((bits >> 14) & 0x3FFF) + 1}
            if chunk == b"VP8 ":
                w = struct.unpack("<H", data[26:28])[0] & 0x3FFF
                h = struct.unpack("<H", data[28:30])[0] & 0x3FFF
                return {"width": w, "height": h}
            return None
        if ext == ".svg":
            text = data.decode("utf-8", "ignore")
            m = re.search(r'viewBox\s*=\s*"[\d.\-]+\s+[\d.\-]+\s+([\d.]+)\s+([\d.]+)"', text)
            if m:
                return {"width": int(float(m.group(1))), "height": int(float(m.group(2)))}
            mw = re.search(r'<svg[^>]*\bwidth\s*=\s*"([\d.]+)', text)
            mh = re.search(r'<svg[^>]*\bheight\s*=\s*"([\d.]+)', text)
            if mw and mh:
                return {"width": int(float(mw.group(1))), "height": int(float(mh.group(1)))}
            return None
    except (struct.error, IndexError, ValueError):
        return None
    return None


def _mp4_boxes(f, end):
    while f.tell() + 8 <= end:
        start = f.tell()
        header = f.read(8)
        if len(header) < 8:
            return
        size, typ = struct.unpack(">I", header[:4])[0], header[4:8]
        header_len = 8
        if size == 1:
            size = struct.unpack(">Q", f.read(8))[0]
            header_len = 16
        elif size == 0:
            size = end - start
        if size < header_len:
            return
        yield typ, start + header_len, start + size
        f.seek(start + size)


def video_info(path: Path):
    """Return (dimensions|None, duration_seconds|None) for MP4/MOV via mvhd/tkhd."""
    if path.suffix.lower() not in (".mp4", ".mov", ".m4v"):
        return None, None
    dims, duration = None, None
    try:
        with path.open("rb") as f:
            total = path.stat().st_size
            for typ, body, box_end in _mp4_boxes(f, total):
                if typ != b"moov":
                    continue
                f.seek(body)
                for typ2, body2, end2 in _mp4_boxes(f, box_end):
                    if typ2 == b"mvhd":
                        f.seek(body2)
                        raw = f.read(min(end2 - body2, 32))
                        version = raw[0]
                        if version == 1:
                            timescale, dur = struct.unpack(">IQ", raw[20:32])
                        else:
                            timescale, dur = struct.unpack(">II", raw[12:20])
                        if timescale:
                            duration = round(dur / timescale, 3)
                    elif typ2 == b"trak" and dims is None:
                        f.seek(body2)
                        for typ3, body3, end3 in _mp4_boxes(f, end2):
                            if typ3 == b"tkhd" and end3 - body3 >= 8:
                                f.seek(end3 - 8)
                                w_raw, h_raw = struct.unpack(">II", f.read(8))
                                w, h = w_raw >> 16, h_raw >> 16
                                if w and h:
                                    dims = {"width": w, "height": h}
                break
    except (OSError, struct.error, IndexError):
        return dims, duration
    return dims, duration


# --- manifest building ------------------------------------------------------

def load_overrides() -> dict:
    if not OVERRIDES.exists():
        return {}
    data = json.loads(OVERRIDES.read_text(encoding="utf-8"))
    return data.get("assets", {})


def iter_assets():
    for path in sorted(ROOT.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(ROOT)
        if any(part in SKIP_DIRS for part in rel.parts):
            continue
        ext = path.suffix.lower()
        if ext in IMAGE_EXTS:
            yield path, rel.as_posix(), "image"
        elif ext in VIDEO_EXTS:
            yield path, rel.as_posix(), "video"


def build_manifest() -> dict:
    overrides = load_overrides()
    assets = []
    for path, rel, asset_type in iter_assets():
        ov = overrides.get(rel, {})
        brand = ov.get("brand") or classify_brand(rel)
        alt = (ov.get("alt") or "").strip()
        actuality = ov.get("actual_or_illustrative") or classify_actuality(rel)
        usage = ov.get("usage") or classify_usage(rel, asset_type)
        if asset_type == "image":
            dims, duration = image_dimensions(path), None
        else:
            dims, duration = video_info(path)
        flags = []
        if not alt:
            flags.append("needs_alt")
        if brand == "unknown":
            flags.append("needs_brand")
        if actuality == "unknown":
            flags.append("needs_actuality_review")
        # status reflects brand/alt completeness; actuality review is a flag only.
        core = [f for f in flags if f in ("needs_alt", "needs_brand")]
        if not core:
            status = "ok"
        elif len(core) == 1:
            status = core[0]
        else:
            status = "needs_alt_and_brand"
        assets.append({
            "path": rel,
            "brand": brand,
            "alt": alt,
            "asset_type": asset_type,
            "actual_or_illustrative": actuality,
            "dimensions": dims,
            "duration_seconds": duration,
            "size_bytes": path.stat().st_size,
            "usage": usage,
            "status": status,
            "flags": flags,
        })
    by_brand = Counter(a["brand"] for a in assets)
    by_status = Counter(a["status"] for a in assets)
    by_type = Counter(a["asset_type"] for a in assets)
    return {
        "schema_version": 1,
        "generated_by": "tools/generate_manifest.py",
        "note": "Generated file - do not edit by hand. Curate alt/brand in manifest-overrides.json, then re-run the generator.",
        "asset_count": len(assets),
        "counts": {
            "by_type": dict(sorted(by_type.items())),
            "by_brand": dict(sorted(by_brand.items())),
            "by_status": dict(sorted(by_status.items())),
            "needs_alt": sum(1 for a in assets if "needs_alt" in a["flags"]),
            "needs_brand": sum(1 for a in assets if "needs_brand" in a["flags"]),
            "total_size_bytes": sum(a["size_bytes"] for a in assets),
        },
        "assets": assets,
    }


def render_markdown(manifest: dict) -> str:
    c = manifest["counts"]
    lines = [
        "# IMAGE-MANIFEST — فهرس الأصول",
        "",
        "> ملف مولّد آليًا بواسطة `tools/generate_manifest.py` — لا تحرّره يدويًا.",
        "> الفهرس الكامل لكل أصل (المسار، البراند، ALT، النوع، الأبعاد/المدة، الحجم، الاستخدام، الحالة) في [`manifest.json`](manifest.json).",
        "",
        "## ملخص",
        "",
        f"- إجمالي الأصول: **{manifest['asset_count']}** "
        f"(صور: {c['by_type'].get('image', 0)}، فيديو: {c['by_type'].get('video', 0)})",
        f"- الحجم الإجمالي: **{c['total_size_bytes'] / 1048576:.1f} MiB**",
        f"- أصول بلا ALT مؤكد (`needs_alt`): **{c['needs_alt']}**",
        f"- أصول بلا براند مؤكد (`needs_brand`): **{c['needs_brand']}**",
        "",
        "## حسب البراند",
        "",
        "| البراند | العدد |",
        "|---|---:|",
    ]
    for brand, n in c["by_brand"].items():
        lines.append(f"| `{brand}` | {n} |")
    lines += ["", "## حسب الحالة", "", "| الحالة | العدد |", "|---|---:|"]
    for status, n in c["by_status"].items():
        lines.append(f"| `{status}` | {n} |")
    lines += [
        "",
        "## قواعد التصنيف",
        "",
        "- البراند يُستنتج بحذر من مسار/اسم الملف؛ عند الشك يبقى `unknown` مع `needs_brand` — لا يُنسب أصل لبراند بالظن، ولا تُخلط البراندات.",
        "- ALT لا يُختلق: يأتي فقط من `manifest-overrides.json` بعد تأكيد بشري. الأصول القديمة بلا ALT مؤكد تبقى `alt: \"\"` مع `needs_alt`.",
        "- `actual_or_illustrative`: قيمة `actual` فقط لما يثبت أنه مشروع فعلي (اسم صريح أو تأكيد في overrides)، و`illustrative` لما يصرّح الاسم بأنه توضيحي/تصميم، وغير ذلك `unknown`.",
        "- لا يُنقل أي ملف ولا يُحذف ولا يُعاد تسميته حتى لا تنكسر الروابط المنشورة.",
        "",
        "## التوليد والتحقق",
        "",
        "```bash",
        "python3 tools/generate_manifest.py          # إعادة توليد manifest.json وIMAGE-MANIFEST.md",
        "python3 tools/generate_manifest.py --check  # فشل إن كان الفهرس المرفوع غير محدّث",
        "python3 tools/validate_manifest.py          # تحقق: براند/ALT للأصول الجديدة + الاستثناءات",
        "```",
        "",
        "الأصول القديمة غير المصنّفة مسجّلة في `manifest-exceptions.json` كاستثناءات موثّقة حتى لا ينكسر CI فورًا؛ أي أصل جديد خارج الاستثناءات يجب أن يكون له براند معروف وALT مؤكد في `manifest-overrides.json` قبل الدمج.",
        "",
    ]
    return "\n".join(lines)


def main(argv) -> int:
    manifest = build_manifest()
    json_text = json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=False) + "\n"
    md_text = render_markdown(manifest)
    if "--check" in argv:
        stale = []
        for path, text in ((MANIFEST_JSON, json_text), (MANIFEST_MD, md_text)):
            current = path.read_text(encoding="utf-8") if path.exists() else None
            if current != text:
                stale.append(path.name)
        if stale:
            print(f"STALE: {', '.join(stale)} not up to date. "
                  "Run: python3 tools/generate_manifest.py", file=sys.stderr)
            return 1
        print(f"OK: manifest up to date ({manifest['asset_count']} assets).")
        return 0
    MANIFEST_JSON.write_text(json_text, encoding="utf-8")
    MANIFEST_MD.write_text(md_text, encoding="utf-8")
    c = manifest["counts"]
    print(f"Wrote manifest.json + IMAGE-MANIFEST.md: {manifest['asset_count']} assets "
          f"({c['by_type']}), needs_alt={c['needs_alt']}, needs_brand={c['needs_brand']}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
