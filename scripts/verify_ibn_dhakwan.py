from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
RIWAYA_DIR = ROOT / "diffs" / "ibn_dhakwan"
POEM_FILE = ROOT / "meta" / "poems" / "shatibiyyah.json"

HARAKAT_RE = re.compile("[\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06ed\u0640]")
WAQF_ONLY_RE = re.compile("[\u06d6-\u06db\u06dd\u06de\\s]+")
TRAILING_WAQF_RE = re.compile("[\\s\u06d6-\u06db\u06dd\u06de]+$")

FAWATIH_RA_LOCS = {"10:1:1", "11:1:1", "12:1:1", "13:1:1", "14:1:1", "15:1:1"}
FAWATIH_HM_LOCS = {"40:1:1", "41:1:1", "42:1:1", "43:1:1", "44:1:1", "45:1:1", "46:1:1"}

# موضع الزخرف 43:38:3 فيه خلاف فرش (جَاءَانَا بالتثنية) بجانب الإمالة، نتركه للتدقيق الخاص
SKIP_AUTO_IMALAH_LOCS = {"43:38:3"}

# كلمات دالة على خلاف حقيقي تمنع الحذف التلقائي لمدخلات feature_only
REAL_DIFF_GUARD_WORDS = (
    "إمالة",
    "امالة",
    "إدغام",
    "ادغام",
    "تسهيل",
    "إبدال",
    "ابدال",
    "إشمام",
    "اشمام",
    "بفتح الياء",
    "فتح الياء",
    "سكت",
    "بتشديد",
    "بتخفيف",
    "بالتاء",
    "بالنون",
    "بالجمع",
    "بالإفراد",
    "بحذف",
    "بزيادة",
    "تقليل",
    "نقل",
    "بضم الميم",
    "بصلة",
)


def bare(text: str) -> str:
    s = unicodedata.normalize("NFC", text or "")
    s = HARAKAT_RE.sub("", s)
    return s.replace("ٱ", "ا").replace("أ", "ا").replace("إ", "ا").replace("آ", "ا").strip()


def strip_waqf(text: str) -> str:
    return TRAILING_WAQF_RE.sub("", unicodedata.normalize("NFC", text or "")).strip()


def canonical_ortho(text: str) -> str:
    s = unicodedata.normalize("NFC", text or "")
    s = WAQF_ONLY_RE.sub("", s)
    s = s.replace("\u0640", "")
    s = s.replace("\u0671", "ا")
    s = s.replace("\u0622", "ا\u0653")
    s = s.replace("\u06e4", "\u0653")
    s = s.replace("\u06e1", "\u0652")
    s = re.sub("وا\u06df$", "وا\u0652", s)
    s = s.replace("\u08f0", "\u064b").replace("\u08f1", "\u064c").replace("\u08f2", "\u064d")
    s = re.sub("(\u0650\u0651?|\u0651\u0650)\u0649(?!\u0670)", "\\1\u064a", s)
    return unicodedata.normalize("NFC", s)


def load_shatibiyyah() -> dict[int, str]:
    doc = json.loads(POEM_FILE.read_text(encoding="utf-8"))
    return {
        int(b["number"]): f"{b['sadr']} ... {b['ajuz']}"
        for b in doc.get("bayts", [])
    }


def is_hafs_identical_madd_noise(e: dict[str, Any], var_text: str) -> bool:
    """
    حذف تعليقات (4 حركات) المطابقة لحفص فقط عندما يكون المدخل feature_only
    مصنفاً كفرش ونصّه مطابق لحفص وملاحظته خالية من أي خلاف حقيقي.
    """
    if e.get("status") == "verified":
        return False
    if e.get("op") != "feature_only" or e.get("category") != "farsh":
        return False
    if canonical_ortho(e.get("base_text", "")) != canonical_ortho(var_text):
        return False
    note = e.get("reviewer_notes", "") or ""
    if "4 حركات" not in note:
        return False
    return not any(kw in note for kw in REAL_DIFF_GUARD_WORDS)


def upgrade_certain_usul(
    loc: str, base_text: str, e: dict[str, Any]
) -> tuple[str, str, list[str], int, str] | None:
    """
    ترقية أصول ابن ذكوان المقطوع بها إلى نص عثماني مضبوط + شاهد الشاطبية الدقيق.
    تُرجع (rule_id, new_uthmani_text, usul_tags, bayt_number, note).
    """
    clean_base = strip_waqf(base_text)
    b_bare = bare(clean_base)
    note_old = e.get("reviewer_notes", "") or ""
    tags_old = set(((e.get("variants") or [{}])[0]).get("usul_tags") or [])

    # 1. إدغام الذال في التاء في (اتخذتم / أخذتم / اتخذت / أخذت) — بيت 282
    if "خذت" in b_bare and "ذ\u0652ت" in clean_base:
        new_txt = re.sub("ذ\u0652ت([\u064e-\u0650])", "ذت\u0651\\1", clean_base)
        if new_txt != clean_base:
            return (
                "idgham_akhadhtum",
                unicodedata.normalize("NFC", new_txt),
                ["idgham_mutaqaribayn"],
                282,
                "إدغام الذال في التاء مطّرداً لابن ذكوان في (اتخذتم / أخذتم) وإفرادهما، بخلاف إظهار حفص وابن كثير.",
            )

    # 2. إدغام الثاء في التاء في (لبثت / لبثتم) — بيت 281
    if "لبثت" in b_bare and "ث\u0652ت" in clean_base:
        new_txt = re.sub("ث\u0652ت([\u064e-\u0650])", "ثت\u0651\\1", clean_base)
        if new_txt != clean_base:
            return (
                "idgham_labitht",
                unicodedata.normalize("NFC", new_txt),
                ["idgham_mutaqaribayn"],
                281,
                "إدغام الثاء في التاء مطّرداً لابن ذكوان في (لَبِثْتَ / لَبِثْتُ / لَبِثْتُمْ)، بخلاف إظهار حفص ونافع وابن كثير.",
            )

    # 3. إمالة (جَاءَ) و(شَاءَ) الماضيين حيث وقعا — بيت 318
    if (
        loc not in SKIP_AUTO_IMALAH_LOCS
        and ("imalah" in tags_old or "إمالة" in note_old or "امالة" in note_old)
        and re.match("^(?:[وفل])?(?:جاء|شاء)", b_bare)
    ):
        new_txt = re.sub("([جش])\u064e(ا\u0653)", "\\1\u065c\\2", clean_base, count=1)
        if new_txt != clean_base:
            return (
                "imalah_jaa_shaa",
                unicodedata.normalize("NFC", new_txt),
                ["imalah"],
                318,
                "إمالة ألف الفعل الماضي (جَاءَ / شَاءَ) حيث وقع لابن ذكوان، بخلاف فتح حفص.",
            )

    # 4. إمالة (فَزَادَهُمُ) الموضع الأول بالبقرة (2:10:4) بلا خلف — بيت 319
    if loc == "2:10:4" and "زَا" in clean_base:
        new_txt = clean_base.replace("ز\u064eا", "ز\u065cا", 1)
        return (
            "imalah_zad_baqarah",
            unicodedata.normalize("NFC", new_txt),
            ["imalah"],
            319,
            "إمالة ألف (فَزَادَهُمُ) الموضع الأول بالبقرة لابن ذكوان بلا خلف، بخلاف فتح حفص.",
        )

    # 5. إمالة (التَّوْرَاة) حيث وقعت — بيت 544
    if ("تورىة" in b_bare or "توراة" in b_bare) and "ر\u064eى\u0670" in clean_base:
        new_txt = clean_base.replace("ر\u064eى\u0670", "ر\u065cى\u0670", 1)
        return (
            "imalah_tawrah",
            unicodedata.normalize("NFC", new_txt),
            ["imalah"],
            544,
            "إمالة ألف (التَّوْرَاة) مطّرداً لابن ذكوان مع الكسائي وأبي عمرو، بخلاف فتح حفص.",
        )

    # 6. إمالة راء فواتح السور (الٓر / الٓمٓر) — بيت 736
    if loc in FAWATIH_RA_LOCS and clean_base.endswith("ر"):
        return (
            "fawatih_ra",
            unicodedata.normalize("NFC", clean_base + "\u065c"),
            ["imalah"],
            736,
            "إمالة ألف (راء) في فواتح السور (الٓر / الٓمٓر) لابن ذكوان، بخلاف فتح حفص.",
        )

    # 7. إمالة حاء (حمٓ) في السبع الحواميم — بيت 738
    if loc in FAWATIH_HM_LOCS and clean_base.startswith("ح"):
        return (
            "fawatih_hm",
            unicodedata.normalize("NFC", "ح\u065c" + clean_base[1:]),
            ["imalah"],
            738,
            "إمالة ألف (حاء) في (حمٓ) لابن ذكوان مع صحبة، بخلاف فتح حفص.",
        )

    return None


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(
        description="Purge Hafs-identical feature_only madd noise, upgrade certain Ibn Dhakwan usul, and export remaining drafts with notes."
    )
    parser.add_argument("--summary-md", type=Path, default=None)
    args = parser.parse_args()

    bayts = load_shatibiyyah()
    stats: Counter[str] = Counter()
    rule_hits: Counter[str] = Counter()
    deleted_noise_by_word: Counter[str] = Counter()
    remaining_feature_only: list[tuple[int, str, str, str, str]] = []
    remaining_replace: list[tuple[int, str, str, str, str]] = []

    for sid in range(1, 115):
        p = RIWAYA_DIR / f"{sid:03d}.json"
        if not p.exists():
            continue
        doc = json.loads(p.read_text(encoding="utf-8"))
        entries: list[dict[str, Any]] = doc.get("entries", [])
        kept: list[dict[str, Any]] = []
        changed = False
        existing_keys = {(e["loc"], e["category"]) for e in entries}

        for e in entries:
            loc = e["loc"]
            v0 = (e.get("variants") or [{}])[0]
            base_text = e.get("base_text", "")
            var_text = v0.get("text", "")

            if e.get("status") == "verified":
                stats["status_verified"] += 1
                kept.append(e)
                continue

            # 1. حذف تعليقات (4 حركات) المطابقة لحفص
            if is_hafs_identical_madd_noise(e, var_text):
                stats["deleted_madd_noise"] += 1
                deleted_noise_by_word[strip_waqf(base_text)] += 1
                existing_keys.discard((loc, e["category"]))
                changed = True
                continue

            # 2. ترقية وتوثيق أصول ابن ذكوان اليقينية إلى replace بضبط عثماني
            upgraded = upgrade_certain_usul(loc, base_text, e)
            if upgraded:
                rule_id, new_txt, new_tags, bayt_num, note = upgraded
                if bayt_num not in bayts:
                    raise RuntimeError(f"Bayt {bayt_num} missing in shatibiyyah.json")
                old_key = (loc, e["category"])
                new_key = (loc, "usul")
                if e["category"] != "usul" and new_key not in existing_keys:
                    existing_keys.discard(old_key)
                    e["category"] = "usul"
                    existing_keys.add(new_key)
                e["op"] = "replace"
                v0["text"] = new_txt
                v0["usul_tags"] = new_tags
                e["evidence"] = {
                    "poem": "shatibiyyah",
                    "bayt_number": bayt_num,
                    "bayt_text": bayts[bayt_num],
                }
                e["status"] = "verified"
                e["reviewer_notes"] = note
                changed = True
                stats["newly_verified"] += 1
                stats["status_verified"] += 1
                rule_hits[f"{rule_id} (bayt {bayt_num})"] += 1
                kept.append(e)
                continue

            # 3. البواقي للمراجعة الدقيقة
            stats["status_draft"] += 1
            short_note = " ".join((e.get("reviewer_notes") or "").split())[:95]
            if e.get("op") == "feature_only":
                remaining_feature_only.append((sid, loc, e["category"], base_text, short_note))
            else:
                remaining_replace.append((sid, loc, e["category"], base_text, var_text))
            kept.append(e)

        if changed:
            doc["entries"] = kept
            p.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            stats["files_updated"] += 1

    lines = [
        "## Ibn Dhakwan Deep Clean & Usul Upgrade Report (Pass 2 — Surahs 001–114)",
        "",
        f"- **Hafs-identical `feature_only` (4-harakah madd) noise deleted:** **{stats['deleted_madd_noise']}**",
        f"- **Newly upgraded & verified (`usul` with Uthmani marks):** **{stats['newly_verified']}**",
        f"- **Total `verified` in Ibn Dhakwan now:** **{stats['status_verified']}**",
        f"- **Remaining `draft` total:** **{stats['status_draft']}** (`feature_only`: {len(remaining_feature_only)}, `replace`: {len(remaining_replace)})",
        f"- **Files updated:** {stats['files_updated']}",
        "",
        "### Newly Verified Usul Breakdown",
    ]
    for rk, cnt in rule_hits.most_common():
        lines.append(f"- `{rk}`: **{cnt}**")

    if deleted_noise_by_word:
        lines.append("")
        lines.append("### Top Deleted Hafs-Identical Noise Words (top 25)")
        for w, cnt in deleted_noise_by_word.most_common(25):
            lines.append(f"- `{w}`: {cnt}")

    # تصدير بواقي feature_only مع ملاحظاتها لاكتشاف الإزاحات والفروق المحبوسة
    fo_batches = [
        ("Batch FO-1: Remaining feature_only Surahs 001–018", 1, 18),
        ("Batch FO-2: Remaining feature_only Surahs 019–114", 19, 114),
    ]
    for title, lo, hi in fo_batches:
        chunk = [r for r in remaining_feature_only if lo <= r[0] <= hi]
        lines.append("")
        lines.append(f"### {title} ({len(chunk)} entries)")
        lines.append("```text")
        for _, loc, cat, b_txt, note in chunk:
            lines.append(f"{loc} | {cat} | {b_txt} | {note}")
        lines.append("```")

    # تصدير بواقي replace
    rep_batches = [
        ("Batch R-1: Remaining replace Surahs 001–018", 1, 18),
        ("Batch R-2: Remaining replace Surahs 019–114", 19, 114),
    ]
    for title, lo, hi in rep_batches:
        chunk = [r for r in remaining_replace if lo <= r[0] <= hi]
        lines.append("")
        lines.append(f"### {title} ({len(chunk)} entries)")
        lines.append("```text")
        for _, loc, cat, b_txt, v_txt in chunk:
            lines.append(f"{loc} | {cat} | {b_txt} -> {v_txt}")
        lines.append("```")

    report = "\n".join(lines) + "\n"
    print(report)
    if args.summary_md:
        args.summary_md.write_text(report, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
