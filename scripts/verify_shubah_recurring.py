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
SHUBAH_DIR = ROOT / "diffs" / "shubah"
POEM_FILE = ROOT / "meta" / "poems" / "shatibiyyah.json"

HARAKAT_RE = re.compile(r"[\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06ed\u0640]")


def bare(text: str) -> str:
    """إزالة الحركات فقط مع الحفاظ على التمييز بين الهمزة على واو (ؤ) والواو (و)."""
    s = unicodedata.normalize("NFC", text or "")
    s = HARAKAT_RE.sub("", s)
    return s.replace("ٱ", "ا").replace("أ", "ا").replace("إ", "ا").replace("آ", "ا").strip()


def load_shatibiyyah() -> dict[int, str]:
    doc = json.loads(POEM_FILE.read_text(encoding="utf-8"))
    return {
        int(b["number"]): f"{b['sadr']} ... {b['ajuz']}"
        for b in doc.get("bayts", [])
    }


def match_recurring_rule(
    base_text: str, var_text: str
) -> tuple[str, str, list[str], int, str] | None:
    """
    إرجاع (rule_id, category, usul_tags, bayt_number, reviewer_note)
    فقط للمطّردات المقطوع بها لشعبة مع تحقق صارم من نص حفص ونص شعبة معاً.
    """
    b_nfc = unicodedata.normalize("NFC", base_text)
    v_nfc = unicodedata.normalize("NFC", var_text)
    b_bare = bare(b_nfc)
    v_bare = bare(v_nfc)

    # 1. إدغام الذال في التاء في (اتخذتم / أخذتم / اتخذت / أخذت) — بيت 282
    if "خذت" in b_bare and re.search(r"ذت[\u064e-\u0650]?\u0651|ذت\u0651", v_nfc):
        return (
            "idgham_akhadhtum",
            "usul",
            ["idgham_mutaqaribayn"],
            282,
            "إدغام الذال في التاء مطّرداً لشعبة في (اتخذتم / أخذتم) وإفرادهما، بخلاف إظهار حفص وابن كثير.",
        )

    # 2. هُزُوًا / كُفُوًا -> هُزُؤًا / كُفُؤًا — بيت 459
    if ("هزوا" in b_bare and "هزؤا" in v_bare) or ("كفوا" in b_bare and "كفؤا" in v_bare):
        return (
            "huzu_kufu",
            "farsh",
            [],
            459,
            "قراءة شعبة بالهمز وضم ما قبله (هُزُؤًا / كُفُؤًا) مطّرداً حيث وردت، بخلاف واو حفص.",
        )

    # 3. جِبْرِيلَ -> جَبْرَئِلَ — بيت 470
    if "جبريل" in b_bare and "جبرئل" in v_bare:
        return (
            "jibril",
            "farsh",
            [],
            470,
            "قراءة شعبة بفتح الجيم والراء وهمزة مكسورة من غير ياء بعدها (جَبْرَئِلَ) حيث وقع.",
        )

    # 4. رَءُوفٌ -> رَؤُفٌ (القصر بحذف الواو) — بيت 485
    if ("رءوف" in b_bare or "رؤوف" in b_bare) and "رؤف" in v_bare:
        return (
            "rauf",
            "farsh",
            [],
            485,
            "قراءة شعبة بالقصر بحذف الواو (رَؤُف) مطّرداً حيث وقع في القرآن مع حمزة والكسائي وأبي عمرو.",
        )

    # 5. خُطُوَٰتِ -> خُطْوَٰتِ — بيت 492
    if "خطوت" in b_bare and "خُطْو" in v_nfc:
        return (
            "khutwat",
            "farsh",
            [],
            492,
            "قراءة شعبة بإسكان الطاء (خُطْوَٰتِ) مطّرداً حيث وقعت في القرآن.",
        )

    # 6. بُيُوت -> بِيُوت — بيت 501
    if "بُيُوت" in b_nfc and "بِيُوت" in v_nfc:
        return (
            "buyut",
            "farsh",
            [],
            501,
            "قراءة شعبة بكسر الباء في (بِيُوت) مطّرداً حيث وردت، بخلاف ضم حفص وأبي عمرو وورش.",
        )

    # 7. جُزْء -> جُزُء — بيت 522
    if "جُزْء" in b_nfc and "جُزُء" in v_nfc:
        return (
            "juzu",
            "farsh",
            [],
            522,
            "انفراد شعبة من السبعة بضم الزاي في (جُزُءًا / جُزُءٌ) مطّرداً حيث وردت.",
        )

    # 8. رِضْوَٰن -> رُضْوَٰن — بيت 546
    if "رِضْوَ" in b_nfc and "رُضْوَ" in v_nfc:
        return (
            "rudwan",
            "farsh",
            [],
            546,
            "قراءة شعبة بضم الراء في (رُضْوَٰن) مطّرداً في القرآن سوى الموضع الثاني من المائدة.",
        )

    # 9. مَيِّت / مَيِّتَة -> مَيْت / مَيْتَة — بيت 548
    if re.search(r"مَ?ي\u0651\u0650ت", b_nfc) and re.search(r"مَ?ي\u0652ت", v_nfc):
        return (
            "mayt",
            "farsh",
            [],
            548,
            "قراءة شعبة بإسكان الياء وتخفيفها (مَيْت / مَيْتَة) في المواضع المطّردة، بخلاف تشديد حفص.",
        )

    # 10. مِتُّمْ / مِتْنَا / مِتُّ -> مُتُّمْ / مُتْنَا / مُتُّ — بيت 572
    if re.search(r"م\u0650ت\u0651", b_nfc) and re.search(r"م\u064fت\u0651", v_nfc):
        return (
            "muttum",
            "farsh",
            [],
            572,
            "قراءة شعبة بضم الميم في (مُتُّمْ / مُتْنَا / مُتُّ) مطّرداً حيث وردت، بخلاف كسر حفص.",
        )

    # 11. عُيُون / غُيُوب / شُيُوخ -> عِيُون / غِيُوب / شِيُوخ — بيت 626
    if (
        ("عُيُون" in b_nfc and "عِيُون" in v_nfc)
        or ("غُيُوب" in b_nfc and "غِيُوب" in v_nfc)
        or ("شُيُوخ" in b_nfc and "شِيُوخ" in v_nfc)
    ):
        return (
            "uyun_ghuyub",
            "farsh",
            [],
            626,
            "قراءة شعبة بكسر الفاء في (عِيُون / غِيُوب / شِيُوخ) مع حمزة والكسائي، بخلاف ضم حفص.",
        )

    # 12. مَكَانَتِكُمْ -> مَكَانَاتِكُمْ — بيت 667
    if "مكانت" in b_bare and ("مكانات" in v_bare or "مَكَانَٰت" in v_nfc):
        return (
            "makanat",
            "farsh",
            [],
            667,
            "انفراد شعبة من السبعة بجمع (مَكَانَاتِكُمْ) مطّرداً حيث وردت في القرآن.",
        )

    # 13. لُؤْلُؤ -> لُولُؤ (إبدال الهمزة الأولى واواً) — بيت 222
    if "لؤلؤ" in b_bare and "لولؤ" in v_bare:
        return (
            "lulu_ibdal",
            "usul",
            ["ibdal"],
            222,
            "إبدال الهمزة الساكنة الأولى واواً لشعبة في (لُولُؤ) معرفةً ونكرةً مطّرداً.",
        )

    return None


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(
        description="Verify deterministic recurring Shubah rules (003-114) and export compact remaining draft list."
    )
    parser.add_argument("--summary-md", type=Path, default=None)
    args = parser.parse_args()

    bayts = load_shatibiyyah()
    stats: Counter[str] = Counter()
    rule_hits: Counter[str] = Counter()
    remaining_drafts: list[tuple[int, str, str, str, str, int | None]] = []

    for sid in range(1, 115):
        p = SHUBAH_DIR / f"{sid:03d}.json"
        if not p.exists():
            continue
        doc = json.loads(p.read_text(encoding="utf-8"))
        entries: list[dict[str, Any]] = doc.get("entries", [])
        changed = False

        # سورتا 001 و 002 مكتملتان بالفعل
        if sid in (1, 2):
            for e in entries:
                stats[f"status_{e.get('status', 'draft')}"] += 1
            continue

        existing_keys = {(e["loc"], e["category"]) for e in entries}

        for e in entries:
            v0 = (e.get("variants") or [{}])[0]
            base_text = e.get("base_text", "")
            var_text = v0.get("text", "")

            # ضبط الصفر المستدير العثماني على الألف الفارقة (واْ -> وا۟)
            if base_text.endswith("وا\u06df") and var_text.endswith("وا\u0652"):
                var_text = re.sub(r"وا\u0652$", "وا\u06df", var_text)
                v0["text"] = unicodedata.normalize("NFC", var_text)
                changed = True
                stats["alif_zero_fixed"] += 1

            if e.get("status") == "verified":
                stats["status_verified"] += 1
                continue

            matched = match_recurring_rule(base_text, var_text)
            if matched:
                rule_id, new_cat, new_tags, bayt_num, note = matched
                if bayt_num not in bayts:
                    raise RuntimeError(f"Bayt {bayt_num} missing in shatibiyyah.json")

                old_key = (e["loc"], e["category"])
                new_key = (e["loc"], new_cat)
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
                remaining_drafts.append(
                    (sid, e["loc"], e["category"], base_text, var_text, bnum)
                )

        if changed:
            p.write_text(
                json.dumps(doc, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            stats["files_updated"] += 1

    lines = [
        "## Shubah Recurring Rules Verification (Surahs 003–114)",
        "",
        f"- **Newly verified (deterministic recurring rules):** {stats['newly_verified']}",
        f"- **Total `verified` in Shubah now:** {stats['status_verified']}",
        f"- **Remaining `draft` (for batch verification):** {stats['status_draft']}",
        f"- **Trailing `واْ -> وا۟` Uthmani fixes:** {stats['alif_zero_fixed']}",
        f"- **Files updated:** {stats['files_updated']}",
        "",
        "### Verified Rule Breakdown",
    ]
    for rk, cnt in rule_hits.most_common():
        lines.append(f"- `{rk}`: **{cnt}**")

    batches = [
        ("Batch A: Surahs 003–018", 3, 18),
        ("Batch B: Surahs 019–045", 19, 45),
        ("Batch C: Surahs 046–114", 46, 114),
    ]
    for title, lo, hi in batches:
        chunk = [r for r in remaining_drafts if lo <= r[0] <= hi]
        lines.append("")
        lines.append(f"### {title} ({len(chunk)} remaining entries)")
        lines.append("```text")
        for _, loc, cat, b_txt, v_txt, bnum in chunk:
            b_tag = f" [bayt:{bnum}]" if bnum else ""
            lines.append(f"{loc} | {cat} | {b_txt} -> {v_txt}{b_tag}")
        lines.append("```")

    report = "\n".join(lines) + "\n"
    print(report)
    if args.summary_md:
        args.summary_md.write_text(report, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
