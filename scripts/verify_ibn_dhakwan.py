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

HARAKAT_RE = re.compile(r"[\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06ed\u0640]")
# علامات الوقف فقط (مع الإبقاء التام على السكت U+06DC والصلة U+06E5/E6 والإمالة/الإشمام/التسهيل)
WAQF_ONLY_RE = re.compile(r"[\u06d6-\u06db\u06dd\u06de\s]+")

FAWATIH_RA_LOCS = {"10:1:1", "11:1:1", "12:1:1", "13:1:1", "14:1:1", "15:1:1"}
FAWATIH_HM_LOCS = {"40:1:1", "41:1:1", "42:1:1", "43:1:1", "44:1:1", "45:1:1", "46:1:1"}


def bare(text: str) -> str:
    """إزالة الحركات والوقف مع الحفاظ على التمييز بين الهمزات (ؤ، ئ، ء) والواو والياء."""
    s = unicodedata.normalize("NFC", text or "")
    s = HARAKAT_RE.sub("", s)
    return s.replace("ٱ", "ا").replace("أ", "ا").replace("إ", "ا").replace("آ", "ا").strip()


def canonical_ortho(text: str) -> str:
    """
    توحيد فروق الترميز البصرية الصرفة فقط بدون المساس بأي فرق قراءة أو تشكيل أو مد أو إمالة أو إدغام.
    """
    s = unicodedata.normalize("NFC", text or "")
    # حذف علامات الوقف والمسافات والتطويل فقط
    s = WAQF_ONLY_RE.sub("", s)
    s = s.replace("\u0640", "")
    # توحيد همزة الوصل والألف الممدودة وعلامة المد والسكون العثماني
    s = s.replace("\u0671", "ا")
    s = s.replace("\u0622", "ا\u0653")
    s = s.replace("\u06e4", "\u0653")
    s = s.replace("\u06e1", "\u0652")
    # توحيد الصفر المستدير في الألف الفارقة آخر الكلمة (وا۟ == واْ)
    s = re.sub(r"وا\u06df$", "وا\u0652", s)
    # توحيد أشكال التنوين العثماني
    s = s.replace("\u08f0", "\u064b").replace("\u08f1", "\u064c").replace("\u08f2", "\u064d")
    # توحيد الياء غير المنقوطة (ى) بالمنقوطة (ي) فقط إذا سبقتها كسرة (مع أو بدون شدة) ولم تتبعها ألف خنجرية
    s = re.sub(r"(\u0650\u0651?)\u0649(?!\u0670)", r"\1\u064a", s)
    # إعادة التطبيع لتوحيد ترتيب الحركات وعلامة المد والألف الخنجرية
    return unicodedata.normalize("NFC", s)


def has_imalah_mark(text: str) -> bool:
    return ("\u06ea" in text) or ("\u065c" in text)


def load_shatibiyyah() -> dict[int, str]:
    doc = json.loads(POEM_FILE.read_text(encoding="utf-8"))
    return {
        int(b["number"]): f"{b['sadr']} ... {b['ajuz']}"
        for b in doc.get("bayts", [])
    }


def match_recurring_rule(
    loc: str, base_text: str, var_text: str
) -> tuple[str, str, list[str], int, str] | None:
    """
    إرجاع (rule_id, category, usul_tags, bayt_number, reviewer_note)
    للمطّردات المقطوع بها لابن ذكوان فقط مع مراعاة ترتيب الحركات والشدة في NFC.
    """
    b_nfc = unicodedata.normalize("NFC", base_text or "")
    v_nfc = unicodedata.normalize("NFC", var_text or "")
    b_bare = bare(b_nfc)
    v_bare = bare(v_nfc)

    # 1. إدغام الذال في التاء في (اتخذتم / أخذتم / اتخذت / أخذت) — بيت 282
    if "خذت" in b_bare and re.search(r"ذت(?:[\u064e-\u0650]?\u0651|\u0651)", v_nfc):
        return (
            "idgham_akhadhtum",
            "usul",
            ["idgham_mutaqaribayn"],
            282,
            "إدغام الذال في التاء مطّرداً لابن ذكوان في (اتخذتم / أخذتم) وإفرادهما، بخلاف إظهار حفص وابن كثير.",
        )

    # 2. إمالة (جَاءَ) و(شَاءَ) الماضيين حيث وقعا — بيت 318
    if has_imalah_mark(v_nfc) and re.match(r"^(?:[وفلبأ])?(?:جاء|شاء)", b_bare):
        return (
            "imalah_jaa_shaa",
            "usul",
            ["imalah"],
            318,
            "إمالة ألف الفعل الماضي (جَاءَ / شَاءَ) حيث وقع لابن ذكوان، بخلاف فتح حفص.",
        )

    # 3. إمالة (زَادَ) الماضي — بيت 319
    if has_imalah_mark(v_nfc) and re.match(r"^(?:[وفل])?زاد", b_bare):
        note = (
            "إمالة ألف (فَزَادَهُمُ) الموضع الأول بالبقرة لابن ذكوان بلا خلف، بخلاف فتح حفص."
            if loc == "2:10:6"
            else "إمالة ألف الفعل الماضي (زَادَ) لابن ذكوان بخلف عنه (والإمالة هي الوجه المثبت هنا)، بخلاف فتح حفص."
        )
        return ("imalah_zad", "usul", ["imalah"], 319, note)

    # 4. هُزُوًا / كُفُوًا -> هُزُؤًا / كُفُؤًا — بيت 459
    if ("هزوا" in b_bare and "هزؤا" in v_bare) or ("كفوا" in b_bare and "كفؤا" in v_bare):
        return (
            "huzu_kufu",
            "farsh",
            [],
            459,
            "قراءة ابن ذكوان بضم ما قبل الهمز والهمز (هُزُؤًا / كُفُؤًا) مطّرداً حيث وردت، بخلاف واو حفص.",
        )

    # 5. بُيُوت -> بِيُوت — بيت 501
    if "بُيُوت" in b_nfc and "بِيُوت" in v_nfc:
        return (
            "buyut",
            "farsh",
            [],
            501,
            "قراءة ابن ذكوان بكسر الباء في (بِيُوت) مطّرداً حيث وردت، بخلاف ضم حفص وأبي عمرو وورش.",
        )

    # 6. إمالة (التَّوْرَاة) حيث وقعت — بيت 544
    if has_imalah_mark(v_nfc) and ("تورىة" in b_bare or "توراة" in b_bare):
        return (
            "imalah_tawrah",
            "usul",
            ["imalah"],
            544,
            "إمالة ألف (التَّوْرَاة) مطّرداً لابن ذكوان مع الكسائي وأبي عمرو، بخلاف فتح حفص.",
        )

    # 7. مَيِّت -> مَيْت — بيت 548
    if re.search(r"م\u064e?ي(?:\u0651\u0650|\u0650\u0651)ت", b_nfc) and re.search(
        r"م\u064e?ي\u0652ت", v_nfc
    ):
        return (
            "mayt",
            "farsh",
            [],
            548,
            "قراءة ابن ذكوان بإسكان الياء وتخفيفها (مَيْت) في المواضع المطّردة مع نفر وشعبة، بخلاف تشديد حفص.",
        )

    # 8. زَكَرِيَّا -> زَكَرِيَّاء — بيت 551
    if "زكريا" in b_bare and "زكرياء" in v_bare:
        return (
            "zakariyya",
            "farsh",
            [],
            551,
            "قراءة ابن ذكوان بالمد والهمز في (زَكَرِيَّاء) مطّرداً حيث ورد، بخلاف حذف الهمز لحفص وحمزة والكسائي.",
        )

    # 9. مِتُّمْ / مِتْنَا / مِتُّ / مِتَّ -> مُتُّمْ / مُتْنَا / مُتُّ / مُتَّ — بيت 572
    if re.search(r"م\u0650ت(?:[\u064e-\u0650]?\u0651|\u0652)", b_nfc) and re.search(
        r"م\u064fت(?:[\u064e-\u0650]?\u0651|\u0652)", v_nfc
    ):
        return (
            "muttum",
            "farsh",
            [],
            572,
            "قراءة ابن ذكوان بضم الميم في (مُتُّمْ / مُتْنَا / مُتُّ / مُتَّ) مطّرداً مع نفر وشعبة، بخلاف كسر حفص.",
        )

    # 10. تَذَكَّرُونَ -> تَذَّكَّرُونَ — بيت 675
    if re.search(r"ت\u064eذ\u064eك", b_nfc) and re.search(
        r"ت\u064eذ(?:\u064e\u0651|\u0651\u064e)ك", v_nfc
    ):
        return (
            "tadhakkarun",
            "farsh",
            [],
            675,
            "قراءة ابن ذكوان بتشديد الذال (تَذَّكَّرُونَ) مع الجمهور، بخلاف تخفيف حفص وحمزة والكسائي.",
        )

    # 11. تَلْقَفُ / تَلْقَفْ -> تَلَقَّفُ / تَلَقَّفْ — بيت 692
    if re.search(r"ت\u064eل\u0652ق\u064eف", b_nfc) and re.search(
        r"ت\u064eل\u064eق(?:\u064e\u0651|\u0651\u064e)ف", v_nfc
    ):
        return (
            "talaqqafu",
            "farsh",
            [],
            692,
            "قراءة ابن ذكوان بفتح اللام وتشديد القاف (تَلَقَّفُ / تَلَقَّفْ) مع الجمهور، بخلاف تخفيف حفص.",
        )

    # 12. إمالة راء فواتح السور (الٓر / الٓمٓر) — بيت 736
    if loc in FAWATIH_RA_LOCS and has_imalah_mark(v_nfc):
        return (
            "fawatih_ra",
            "usul",
            ["imalah"],
            736,
            "إمالة ألف (راء) في فواتح السور (الٓر / الٓمٓر) لابن ذكوان، بخلاف فتح حفص.",
        )

    # 13. إمالة حاء (حمٓ) في السبع الحواميم — بيت 738
    if loc in FAWATIH_HM_LOCS and has_imalah_mark(v_nfc):
        return (
            "fawatih_hm",
            "usul",
            ["imalah"],
            738,
            "إمالة ألف (حاء) في (حمٓ) لابن ذكوان مع صحبة، بخلاف فتح حفص.",
        )

    return None


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(
        description="Purge Unicode-only false positives, verify recurring Ibn Dhakwan rules, and export clean drafts."
    )
    parser.add_argument("--summary-md", type=Path, default=None)
    args = parser.parse_args()

    bayts = load_shatibiyyah()
    stats: Counter[str] = Counter()
    rule_hits: Counter[str] = Counter()
    deleted_samples: list[str] = []
    remaining_usul: list[tuple[int, str, str, str, list[str], int | None]] = []
    remaining_farsh: list[tuple[int, str, str, str, int | None]] = []

    for sid in range(1, 115):
        p = RIWAYA_DIR / f"{sid:03d}.json"
        if not p.exists():
            continue
        doc = json.loads(p.read_text(encoding="utf-8"))
        entries: list[dict[str, Any]] = doc.get("entries", [])
        kept_entries: list[dict[str, Any]] = []
        changed = False
        existing_keys = {(e["loc"], e["category"]) for e in entries}

        for e in entries:
            loc = e["loc"]
            v0 = (e.get("variants") or [{}])[0]
            base_text = e.get("base_text", "")
            var_text = v0.get("text", "")

            # حذف فروق الترميز البصرية الصرفة (فقط للمسودات replace بدون وسم أصول أدائي)
            if (
                e.get("status") != "verified"
                and e.get("op") == "replace"
                and not (v0.get("usul_tags") or [])
                and canonical_ortho(base_text) == canonical_ortho(var_text)
            ):
                stats["deleted_unicode_noise"] += 1
                if len(deleted_samples) < 40:
                    deleted_samples.append(f"{loc} | {base_text} == {var_text}")
                changed = True
                continue

            # ضبط الصفر المستدير العثماني على الألف الفارقة (واْ -> وا۟)
            if base_text.endswith("وا\u06df") and var_text.endswith("وا\u0652"):
                var_text = re.sub(r"وا\u0652$", "وا\u06df", var_text)
                v0["text"] = unicodedata.normalize("NFC", var_text)
                changed = True
                stats["alif_zero_fixed"] += 1

            if e.get("status") == "verified":
                stats["status_verified"] += 1
                kept_entries.append(e)
                continue

            matched = match_recurring_rule(loc, base_text, var_text)
            if matched:
                rule_id, new_cat, new_tags, bayt_num, note = matched
                if bayt_num not in bayts:
                    raise RuntimeError(f"Bayt {bayt_num} missing in shatibiyyah.json")

                old_key = (loc, e["category"])
                new_key = (loc, new_cat)
                if new_cat != e["category"] and new_key not in existing_keys:
                    existing_keys.discard(old_key)
                    e["category"] = new_cat
                    existing_keys.add(new_key)

                if new_tags:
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
            else:
                stats["status_draft"] += 1
                bnum = (e.get("evidence") or {}).get("bayt_number")
                tags = list(v0.get("usul_tags") or [])
                if e.get("category") == "usul":
                    remaining_usul.append((sid, loc, base_text, var_text, tags, bnum))
                else:
                    remaining_farsh.append((sid, loc, base_text, var_text, bnum))

            kept_entries.append(e)

        if changed:
            doc["entries"] = kept_entries
            p.write_text(
                json.dumps(doc, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            stats["files_updated"] += 1

    lines = [
        "## Ibn Dhakwan Clean Audit & Recurring Verification (Pass 1 — Surahs 001–114)",
        "",
        f"- **Unicode/orthographic false positives deleted:** **{stats['deleted_unicode_noise']}**",
        f"- **Newly verified (deterministic recurring rules):** **{stats['newly_verified']}**",
        f"- **Total `verified` in Ibn Dhakwan now:** **{stats['status_verified']}**",
        f"- **Remaining `draft` total:** **{stats['status_draft']}** (`usul`: {len(remaining_usul)}, `farsh`: {len(remaining_farsh)})",
        f"- **Trailing `واْ -> وا۟` Uthmani fixes:** {stats['alif_zero_fixed']}",
        f"- **Files updated:** {stats['files_updated']}",
        "",
        "### Verified Rule Breakdown",
    ]
    for rk, cnt in rule_hits.most_common():
        lines.append(f"- `{rk}`: **{cnt}**")

    if deleted_samples:
        lines.append("")
        lines.append(f"### Sample Deleted Unicode False Positives (first {len(deleted_samples)})")
        lines.append("```text")
        lines.extend(deleted_samples)
        lines.append("```")

    lines.append("")
    lines.append(f"### Batch U: Remaining Usul Drafts ({len(remaining_usul)} entries)")
    lines.append("```text")
    for _, loc, b_txt, v_txt, tags, bnum in remaining_usul:
        t_str = ",".join(tags) if tags else "-"
        b_tag = f" [bayt:{bnum}]" if bnum else ""
        lines.append(f"{loc} | {t_str} | {b_txt} -> {v_txt}{b_tag}")
    lines.append("```")

    farsh_batches = [
        ("Batch F1: Farsh Surahs 001–007", 1, 7),
        ("Batch F2: Farsh Surahs 008–018", 8, 18),
        ("Batch F3: Farsh Surahs 019–036", 19, 36),
        ("Batch F4: Farsh Surahs 037–114", 37, 114),
    ]
    for title, lo, hi in farsh_batches:
        chunk = [r for r in remaining_farsh if lo <= r[0] <= hi]
        lines.append("")
        lines.append(f"### {title} ({len(chunk)} entries)")
        lines.append("```text")
        for _, loc, b_txt, v_txt, bnum in chunk:
            b_tag = f" [bayt:{bnum}]" if bnum else ""
            lines.append(f"{loc} | {b_txt} -> {v_txt}{b_tag}")
        lines.append("```")

    report = "\n".join(lines) + "\n"
    print(report)
    if args.summary_md:
        args.summary_md.write_text(report, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
