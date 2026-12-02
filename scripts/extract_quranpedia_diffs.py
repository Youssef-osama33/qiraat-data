from __future__ import annotations

import argparse
import difflib
import gzip
import json
import re
import sys
import unicodedata
import urllib.request
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
BASE_DIR = ROOT / "text" / "hafs_base"
DIFFS_DIR = ROOT / "diffs"
USER_AGENT = "qiraat-data-extractor/0.2.1 (+https://github.com/Youssef-osama33/qiraat-data)"
AUTO_NOTE_MARKER = "Auto-extracted draft from Quranpedia"

RIWAYA_MUSHAF_MAP: dict[str, int] = {
    "warsh_azraq": 4,
    "bazzi": 5,
    "duri_abu_amr": 6,
    "qaloon": 7,
    "qunbul": 8,
    "shubah": 9,
    "susi": 10,
}

# رموز ممنوعة في validate.py
FORBIDDEN_CHARS_RE = re.compile(r"[\u200b\ufeff\u200e\u200f\u00a0]")
# علامات الوقف والسجدة فقط — مع الإبقاء على U+06DC (السين الصغيرة فوق الصاد لقنبل)
WAQF_AND_ORNAMENTS_RE = re.compile(r"[\u06d6-\u06db\u06de\u06e9\u08cc]")
# همزة الوصل في خطوط ورش وقالون والسوسي (Arabic Extended-B)
EXT_B_WASL_RE = re.compile(r"[\u0870-\u087f][\u06ec\u065c]?")
# همزة الوصل في خط الدوري (ا + حركة اختيارية + ۬ أو ۪)
DURI_WASL_RE = re.compile(r"((?:^|[وفبكل][\u064e-\u0650]?))ا[\u064e-\u0650]?[\u06ec\u06ea]")
# فتحة على ألف الوصل قبل اللام في الدوري (مثل كَاَلْفَرَاشِ -> كَٱلْفَرَاشِ)
DURI_AL_WASL_RE = re.compile(r"((?:^|[وفبكل][\u064e-\u0650]?))ا[\u064e-\u0650](?=ل)")
# هيكل الكلمات التي يسقط فيها الخط المغربي الفتحة والشدّة على اللام رسماً فقط
MAGHRIBI_LAM_SKELETONS = {
    "الله", "والله", "فالله", "بالله", "تالله", "لله", "ولله", "فلله",
    "الذي", "والذي", "فالذي", "كالذي", "بالذي", "للذي",
    "الذين", "والذين", "فالذين", "بالذين", "للذين",
    "التي", "والتي", "فالتي", "بالتي", "للتي",
    "اليل", "واليل", "فاليل", "باليل", "الليل", "والليل", "بالليل", "كالليل",
}
# حركات وتشكيل عام لاستخراج الهيكل الساكن للمحاذاة
HARAKAT_RE = re.compile(
    r"[\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06ed\u08d3-\u08ff\u0640]"
)


def fetch_json(url: str, timeout: int = 45) -> Any:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
    if url.endswith(".gz"):
        raw = gzip.decompress(raw)
    return json.loads(raw.decode("utf-8"))


def clean_display_word(word: str) -> str:
    """تنظيف الكلمة إلى Unicode عثماني قياسي خالٍ من رموز الخطوط الخاصة والرموز الممنوعة."""
    s = unicodedata.normalize("NFC", word)
    s = FORBIDDEN_CHARS_RE.sub("", s)
    s = WAQF_AND_ORNAMENTS_RE.sub("", s)
    s = EXT_B_WASL_RE.sub("ٱ", s)
    s = DURI_WASL_RE.sub(r"\1ٱ", s)
    s = DURI_AL_WASL_RE.sub(r"\1ٱ", s)
    # التنوين المتتابع في خطوط مجمع الملك فهد (U+08F0..F2، وU+0657 فتح، وU+065E ضم) -> تنوين قياسي
    s = s.replace("\u08f0", "\u064b").replace("\u08f1", "\u064c").replace("\u08f2", "\u064d")
    s = s.replace("\u0657", "\u064b")  # تنوين فتح متتابع في مصحفي الدوري وقنبل
    s = s.replace("\u065e", "\u064c")  # تنوين ضم متتابع في مصحفي الدوري وقنبل
    # ياء أردية -> ألف مقصورة، وياء متبوعة بألف خنجرية في الخط المغربي -> ىٰ
    s = s.replace("\u06d2", "ى")
    s = s.replace("ي\u0670", "ى\u0670")
    # سكون مجمع الملك فهد -> سكون قياسي
    s = s.replace("\u06e1", "\u0652")
    # إزالة رمز التنوين المتتابع في KFGQPC (ًۭ ٌۭ ٍۭ) مع الإبقاء على ميم الإقلاب الحقيقية
    s = re.sub(r"([\u064b\u064c\u064d])\u06ed", r"\1", s)
    # إزالة أي بقايا غير قياسية من Arabic Extended-A/B
    s = re.sub(r"[\u0870-\u08ff]", "", s)
    return unicodedata.normalize("NFC", s.strip())


def skeleton_key(word: str) -> str:
    """هيكل صوامت الكلمة للمحاذاة الآمنة بين الروايات رغم اختلاف التشكيل أو عدّ الآي."""
    s = clean_display_word(word)
    s = HARAKAT_RE.sub("", s)
    s = (
        s.replace("ٱ", "ا")
        .replace("أ", "ا")
        .replace("إ", "ا")
        .replace("آ", "ا")
        .replace("ى", "ي")
        .replace("ئ", "ي")
        .replace("ؤ", "و")
        .replace("ة", "ه")
    )
    return s


def strict_compare_key(word: str, context_base: str = "") -> str:
    """مفتاح مقارنة يعزل فروق الخط الصرفة مع الحفاظ على فروق القراءة."""
    s = clean_display_word(word)
    # توحيد رمز الكسرتين/الصلة المتتابع U+0656 حسب سياق الكلمة الأصلية
    if "\u0656" in s:
        if "\u064d" in context_base:
            s = s.replace("\u0656", "\u064d")
        elif "\u06e6" in context_base:
            s = s.replace("\u0656", "\u0650\u06e6")
    # توحيد موضع تنوين الفتح في الخط المغربي (مِهَٰداً -> مِهَٰدًا، حَبّاً -> حَبًّا) ثم إعادة ترتيب NFC
    s = s.replace("ا\u064b", "\u064bا").replace("ى\u064b", "\u064bى")
    s = unicodedata.normalize("NFC", s)
    # فكّ آ الناتجة عن NFC إلى (ا + مدّ) لتوحيد التعامل مع المدّ المنفصل والمتصل
    s = s.replace("\u0622", "ا\u0653")
    # توحيد همزة الوصل مع الألف العارية
    s = s.replace("ٱ", "ا")
    # إزالة التطويل وعلامات الإقلاب الطرفية والصفر المستدير والسكون
    s = s.replace("\u0640", "")
    s = s.replace("\u06e2", "")
    # الإبقاء على U+06ED إن سبق الألف المقصورة (علامة تقليل في خط الدوري) وإزالته إن كان إقلاباً/متتابعاً
    s = re.sub(r"\u06ed(?!ى)", "", s)
    s = s.replace("\u06df", "").replace("\u06e0", "")
    s = s.replace("\u0652", "")
    return s


def is_orthographic_noise(base_uthmani: str, rw_tok: str) -> bool:
    """استبعاد الفروق الخطية الصرفة (تطابق مفتاح المقارنة أو سقوط فتحة وشدّة اللام في الخط المغربي)."""
    b_clean = clean_display_word(base_uthmani)
    b_key = strict_compare_key(b_clean, b_clean)
    r_key = strict_compare_key(rw_tok, b_clean)
    if b_key == r_key:
        return True
    if skeleton_key(b_clean) in MAGHRIBI_LAM_SKELETONS:
        b_norm = re.sub(r"ل[\u064e\u0651]+(?=[لهذتي])", "ل", b_key)
        r_norm = re.sub(r"ل[\u064e\u0651]+(?=[لهذتي])", "ل", r_key)
        if b_norm == r_norm:
            return True
    return False


def classify_entry(
    riwaya_id: str, base_uthmani: str, rw_tok: str
) -> tuple[str, list[str]]:
    """تصنيف أولي تلقائي بين الأصول الواضحة والفرش (يبقى status=draft للمراجعة)."""
    b_clean = clean_display_word(base_uthmani)
    r_clean = clean_display_word(rw_tok)
    b_key = strict_compare_key(b_clean, b_clean)
    r_key = strict_compare_key(r_clean, b_clean)

    # 1. قصر المد المنفصل أو صلة كبرى (حذف علامة المدّ في آخر الكلمة فقط)
    if b_key.endswith("\u0653") and b_key[:-1] == r_key:
        return "usul", ["madd_munfasil_qasr"]

    # 2. صلة ميم الجمع (الصغرى والكبرى قبل الهمز مثل عَلَيْهِمُۥ ووَخَلَقْنَٰكُمُۥٓ)
    if b_key.endswith("م") and r_key in (
        b_key + "\u064f\u06e5",
        b_key + "\u064f\u06e5\u0653",
        b_key + "\u064fو",
        b_key + "\u064fو\u0653",
    ):
        return "usul", ["meem_jam_silah"]

    # 3. النقل في ورش (مثل ٱلْأَرْضَ -> ٱلَارْضَ، ٱلْإِنسَٰنِ -> ٱلِانسَٰنِ)
    if riwaya_id == "warsh_azraq":
        if re.search(r"ل\u0652?[أإ]", b_clean) and not re.search(r"[أإ]", r_clean):
            return "usul", ["naql"]

    # 4. إبدال الهمز الساكن (ورش والسوسي مثل يُؤْمِنُونَ -> يُومِنُونَ، مَأْكُولٍ -> مَاكُولٍ)
    if riwaya_id in ("warsh_azraq", "susi"):
        if re.search(r"[أؤئ]\u0652", b_clean) and not re.search(r"[أؤئ]", r_clean):
            return "usul", ["ibdal"]

    # 5. الإمالة والتقليل حسب اصطلاح كل مصحف من مصاحف مجمع الملك فهد
    if riwaya_id == "duri_abu_amr":
        if "\u06ea" in r_key and "\u06ea" not in b_key:
            return "usul", ["imalah"]
        if "\u06edى" in r_key and "\u06edى" not in b_key:
            return "usul", ["taqlil"]
    elif riwaya_id == "susi":
        if "\u065c" in r_key and "\u065c" not in b_key:
            return "usul", ["imalah"]
        if "\u06ea" in r_key and "\u06ea" not in b_key:
            return "usul", ["taqlil"]
    elif riwaya_id == "warsh_azraq":
        if "\u065c" in r_key and "\u065c" not in b_key:
            return "usul", ["taqlil"]
    elif ("\u065c" in r_key and "\u065c" not in b_key) or (
        "\u06ea" in r_key and "\u06ea" not in b_key
    ):
        return "usul", ["imalah"]

    return "farsh", []


def finalize_variant_text(base_uthmani: str, rw_tok: str) -> str:
    """ضبط عرض الكلمة النهائية عند الحفظ."""
    s = clean_display_word(rw_tok)
    if "\u0656" in s and "\u064d" in base_uthmani:
        s = s.replace("\u0656", "\u064d")
    return unicodedata.normalize("NFC", s)


def is_auto_draft_file(path: Path) -> bool:
    """يتحقق أن الملف مسودة مولّدة آلياً بالكامل لحماية الملفات المحررة يدوياً أو المراجَعة."""
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return False
    entries = doc.get("entries", [])
    if not entries:
        return True
    return all(
        e.get("status") == "draft"
        and AUTO_NOTE_MARKER in (e.get("reviewer_notes") or "")
        for e in entries
    )


def tokenize_surah_text(mushaf_data: dict[str, Any], surah_id: int) -> list[str]:
    surah = next(s for s in mushaf_data["surahs"] if s["id"] == surah_id)
    tokens: list[str] = []

    if surah_id == 1:
        first_ayah_tokens = [
            t for raw in surah["ayahs"][0]["text"].split() if (t := clean_display_word(raw))
        ]
        if first_ayah_tokens and skeleton_key(first_ayah_tokens[0]) != "بسم":
            bism = mushaf_data.get("bismillah") or ""
            for raw in bism.split():
                t = clean_display_word(raw)
                if t:
                    tokens.append(t)

    for ayah in surah["ayahs"]:
        for raw in ayah["text"].split():
            t = clean_display_word(raw)
            if t:
                tokens.append(t)

    # إزالة البسملة المدرجة خطأً في مطلع آية 1 لغير الفاتحة في المصدر (مثل سورة القدر 97 في قنبل)
    if surah_id != 1 and len(tokens) >= 4:
        if [skeleton_key(t) for t in tokens[:4]] == ["بسم", "الله", "الرحمن", "الرحيم"]:
            tokens = tokens[4:]

    return tokens


def extract_surah_diffs(
    base_surah: dict[str, Any],
    qp_hafs_tokens: list[str],
    riwaya_tokens: list[str],
    riwaya_id: str,
    mushaf_id: int,
    dump_version: str,
) -> tuple[list[dict[str, Any]], list[str]]:
    base_words = [w for a in base_surah["ayahs"] for w in a["words"]]
    base_skels = [skeleton_key(w["uthmani"]) for w in base_words]
    riwaya_skels = [skeleton_key(t) for t in riwaya_tokens]
    qp_hafs_skels = [skeleton_key(t) for t in qp_hafs_tokens]

    qp_hafs_by_idx: dict[int, str] = {}
    hafs_matcher = difflib.SequenceMatcher(None, base_skels, qp_hafs_skels, autojunk=False)
    for tag, i1, i2, j1, j2 in hafs_matcher.get_opcodes():
        if tag == "equal" or (tag == "replace" and (i2 - i1) == (j2 - j1)):
            for offset in range(i2 - i1):
                qp_hafs_by_idx[i1 + offset] = qp_hafs_tokens[j1 + offset]

    matcher = difflib.SequenceMatcher(None, base_skels, riwaya_skels, autojunk=False)
    entries: list[dict[str, Any]] = []
    seen_keys: set[tuple[str, str]] = set()
    warnings: list[str] = []
    note = (
        f"{AUTO_NOTE_MARKER} (https://quranpedia.net, "
        f"dump {dump_version}, mushafs-{mushaf_id}); pending Shatibiyyah verification."
    )

    def add_entry(
        base_word: dict[str, Any], op: str, raw_variant: str, extra_note: str = ""
    ) -> None:
        base_text = base_word["uthmani"]
        variant_text = finalize_variant_text(base_text, raw_variant) if op == "replace" else raw_variant
        if not variant_text:
            return
        if op == "replace":
            if unicodedata.normalize("NFC", variant_text) == unicodedata.normalize("NFC", base_text):
                return
            category, usul_tags = classify_entry(riwaya_id, base_text, variant_text)
        else:
            category, usul_tags = "farsh", []

        key = (base_word["loc"], category)
        if key in seen_keys:
            warnings.append(
                f"Duplicate ({base_word['loc']}, {category}) skipped for op={op} text='{variant_text}'"
            )
            return
        seen_keys.add(key)

        entries.append(
            {
                "loc": base_word["loc"],
                "op": op,
                "category": category,
                "base_text": base_text,
                "variants": [
                    {
                        "text": variant_text,
                        "condition": "always",
                        "usul_tags": usul_tags,
                    }
                ],
                "evidence": {
                    "poem": "shatibiyyah",
                    "bayt_number": None,
                    "bayt_text": "",
                },
                "status": "draft",
                "reviewer_notes": f"{note} {extra_note}".strip(),
            }
        )

    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            for offset in range(i2 - i1):
                bi = i1 + offset
                bw = base_words[bi]
                rw_tok = riwaya_tokens[j1 + offset]
                qp_tok = qp_hafs_by_idx.get(bi)

                if qp_tok and strict_compare_key(rw_tok, bw["uthmani"]) == strict_compare_key(qp_tok, bw["uthmani"]):
                    continue
                if is_orthographic_noise(bw["uthmani"], rw_tok):
                    continue
                add_entry(bw, "replace", rw_tok)

        elif tag == "replace":
            if (i2 - i1) == (j2 - j1):
                for offset in range(i2 - i1):
                    bw = base_words[i1 + offset]
                    rw_tok = riwaya_tokens[j1 + offset]
                    if not is_orthographic_noise(bw["uthmani"], rw_tok):
                        add_entry(bw, "replace", rw_tok)
            else:
                b_slice = " ".join(base_words[k]["uthmani"] for k in range(i1, i2))
                r_slice = " ".join(riwaya_tokens[k] for k in range(j1, j2))
                loc_hint = base_words[i1]["loc"] if i1 < len(base_words) else f"{base_surah['surah_id']}:?"
                warnings.append(
                    f"Multi-word mismatch at {loc_hint}: base=[{b_slice}] vs {riwaya_id}=[{r_slice}]"
                )

        elif tag == "delete":
            for bi in range(i1, i2):
                bw = base_words[bi]
                add_entry(bw, "delete", bw["uthmani"], "(deleted word)")

        elif tag == "insert":
            anchor_idx = max(0, i1 - 1)
            bw = base_words[anchor_idx]
            inserted_text = " ".join(riwaya_tokens[j1:j2])
            add_entry(bw, "insert", inserted_text, "(inserted after anchor)")

    return entries, warnings


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(
        description="Extract word-level draft diffs from official Quranpedia dumps."
    )
    parser.add_argument(
        "--riwayat",
        default="all",
        help="Comma-separated riwaya IDs or 'all' (default: all 7 mushafs).",
    )
    parser.add_argument(
        "--write",
        action="store_true",
        help="Write generated draft JSON files to diffs/ (default is dry-run).",
    )
    parser.add_argument(
        "--overwrite-drafts",
        action="store_true",
        help="Safely overwrite existing auto-extracted draft files while preserving curated/reviewed files.",
    )
    args = parser.parse_args()

    selected = (
        list(RIWAYA_MUSHAF_MAP.keys())
        if args.riwayat.strip().lower() == "all"
        else [r.strip() for r in args.riwayat.split(",") if r.strip()]
    )
    for r in selected:
        if r not in RIWAYA_MUSHAF_MAP:
            print(f"Error: unknown riwaya '{r}'. Valid: {', '.join(RIWAYA_MUSHAF_MAP)}")
            return 1

    index = json.loads((BASE_DIR / "index.json").read_text(encoding="utf-8"))
    surah_ids = [s["surah_id"] for s in index["surahs"]]
    base_surahs = {
        sid: json.loads((BASE_DIR / f"{sid:03d}.json").read_text(encoding="utf-8"))
        for sid in surah_ids
    }

    manifest = fetch_json("https://quranpedia.net/dumps/manifest.json")
    dump_version = str(manifest.get("version", "unknown"))
    mode_label = "WRITE" + (" (overwrite-drafts)" if args.overwrite_drafts else "") if args.write else "DRY-RUN"
    print(f"Quranpedia dump version: {dump_version} | mode: {mode_label}")

    qp_hafs = fetch_json("https://quranpedia.net/dumps/mushafs-1.json.gz")["data"]
    qp_hafs_tokens_by_surah = {
        sid: tokenize_surah_text(qp_hafs, sid) for sid in surah_ids
    }

    written_count = 0
    preserved_count = 0

    for riwaya_id in selected:
        mid = RIWAYA_MUSHAF_MAP[riwaya_id]
        mushaf = fetch_json(f"https://quranpedia.net/dumps/mushafs-{mid}.json.gz")["data"]

        farsh_count = 0
        usul_count = 0
        total_warnings: list[str] = []
        rare_chars: Counter[str] = Counter()
        samples: dict[int, list[dict[str, Any]]] = {}

        for sid in surah_ids:
            r_tokens = tokenize_surah_text(mushaf, sid)
            entries, warns = extract_surah_diffs(
                base_surahs[sid],
                qp_hafs_tokens_by_surah[sid],
                r_tokens,
                riwaya_id,
                mid,
                dump_version,
            )
            for e in entries:
                if e["category"] == "usul":
                    usul_count += 1
                else:
                    farsh_count += 1
                for ch in e["variants"][0]["text"]:
                    cp = ord(ch)
                    if cp not in range(0x0621, 0x0656) and cp not in (0x0670, 0x0671, 0x06E5, 0x06E6):
                        rare_chars[f"U+{cp:04X}"] += 1

            total_warnings.extend(warns)
            if sid in (1, 78):
                samples[sid] = entries

            if args.write:
                out_dir = DIFFS_DIR / riwaya_id
                out_dir.mkdir(parents=True, exist_ok=True)
                out_file = out_dir / f"{sid:03d}.json"
                if out_file.exists():
                    if not (args.overwrite_drafts and is_auto_draft_file(out_file)):
                        preserved_count += 1
                        continue
                payload = {
                    "schema_version": "1.0.0",
                    "riwaya_id": riwaya_id,
                    "surah_id": sid,
                    "source_poem": "shatibiyyah",
                    "entries": entries,
                }
                out_file.write_text(
                    json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8",
                )
                written_count += 1

        total = farsh_count + usul_count
        top_rare = ", ".join(f"{k}:{v}" for k, v in rare_chars.most_common(5)) or "NONE"
        print(
            f"\n=== {riwaya_id} (mushafs-{mid}) | total={total} (farsh={farsh_count}, usul={usul_count}) | warnings={len(total_warnings)} | rare=[{top_rare}] ==="
        )
        for sid in (1, 78):
            s_entries = samples.get(sid, [])
            preview = ", ".join(
                f"{e['loc']}[{e['category'][0]}]({e['base_text']}->{e['variants'][0]['text']})"
                for e in s_entries[:6]
            )
            print(f"  s{sid:03d} ({len(s_entries)}): {preview or 'NONE'}")

    if args.write:
        print(f"\nDone: wrote {written_count} file(s), preserved {preserved_count} curated/existing file(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
