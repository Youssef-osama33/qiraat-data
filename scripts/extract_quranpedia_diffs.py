from __future__ import annotations

import argparse
import difflib
import gzip
import json
import re
import sys
import unicodedata
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
BASE_DIR = ROOT / "text" / "hafs_base"
DIFFS_DIR = ROOT / "diffs"
USER_AGENT = "qiraat-data-extractor/0.2 (+https://github.com/Youssef-osama33/qiraat-data)"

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
# علامات الوقف والسجدة والربع (لا تغيّر نص القراءة)
WAQF_AND_ORNAMENTS_RE = re.compile(r"[\u06d6-\u06dc\u06de\u06e9\u08cc]")
# حروف Arabic Extended-B الخاصة بهمزة الوصل في خطوط مجمع الملك فهد (ورش/قالون/السوسي)
EXT_B_WASL_RE = re.compile(r"[\u0870-\u087f][\u06ec\u065c]?")
# همزة وصل منقوطة في الدوري (ا + حركة اختيارية + ۬)
DURI_WASL_RE = re.compile(r"ا[\u064e-\u0650]?\u06ec")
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
    s = DURI_WASL_RE.sub("ٱ", s)
    # تنوين مفتوح (Arabic Extended-A) -> تنوين قياسي
    s = s.replace("\u08f0", "\u064b").replace("\u08f1", "\u064c").replace("\u08f2", "\u064d")
    # ياء أردية -> ألف مقصورة قياسية
    s = s.replace("\u06d2", "ى")
    # سكون مجمع الملك فهد -> سكون قياسي لتوحيد النمط مع hafs_base
    s = s.replace("\u06e1", "\u0652")
    # إزالة أي بقايا من نطاق Extended-B أو Extended-A غير القياسي
    s = re.sub(r"[\u0870-\u08ff]", "", s)
    return s.strip()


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


def compare_key(word: str) -> str:
    """مفتاح مقارنة يعزل فروق الرسم/الخط الصرفة (مثل التطويل وعلامات الإقلاب والسكون المدوّر) عن فروق القراءة."""
    s = clean_display_word(word)
    # إزالة التطويل وعلامات الإقلاب/الصفر المستدير وتوحيد المدّ الطفيف
    s = s.replace("\u0640", "")
    s = s.replace("\u06e2", "").replace("\u06ed", "")
    s = s.replace("\u06df", "").replace("\u06e0", "")
    # في بعض المصاحف تُكتب الألف الخنجرية بعد ياء/ألف مقصورة، نُبقي عليها لأنها تكشف فروقاً مثل مالك/ملك
    # لكن نُوحّد السكون على الحروف الساكنة في الإدغام/الإخفاء بمقارنة لاحقة عند اللزوم
    s = s.replace("\u0652", "")
    s = s.replace("\u0651", "")
    return unicodedata.normalize("NFC", s)


def strict_compare_key(word: str) -> str:
    """مقارنة أدق تُبقي على الشدّة لكشف فروق التشديد والتخفيف (مثل يُكَذِّبُونَ / يَكْذِبُونَ)."""
    s = clean_display_word(word)
    s = s.replace("\u0640", "")
    s = s.replace("\u06e2", "").replace("\u06ed", "")
    s = s.replace("\u06df", "").replace("\u06e0", "")
    s = s.replace("\u0652", "")
    return unicodedata.normalize("NFC", s)


def tokenize_surah_text(mushaf_data: dict[str, Any], surah_id: int) -> list[str]:
    surah = next(s for s in mushaf_data["surahs"] if s["id"] == surah_id)
    tokens: list[str] = []

    # في سورة الفاتحة: المصاحف التي لا تعدّ البسملة آية تضعها في حقل bismillah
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

    # خريطة مساعدة لمطابقة كل موضع في hafs_base مع مقابله في mushafs-1 لتقليل ضوضاء الرسم
    qp_hafs_by_idx: dict[int, str] = {}
    hafs_matcher = difflib.SequenceMatcher(None, base_skels, qp_hafs_skels, autojunk=False)
    for tag, i1, i2, j1, j2 in hafs_matcher.get_opcodes():
        if tag == "equal" or (tag == "replace" and (i2 - i1) == (j2 - j1)):
            for offset in range(i2 - i1):
                qp_hafs_by_idx[i1 + offset] = qp_hafs_tokens[j1 + offset]

    matcher = difflib.SequenceMatcher(None, base_skels, riwaya_skels, autojunk=False)
    entries: list[dict[str, Any]] = []
    warnings: list[str] = []
    note = (
        f"Auto-extracted draft from Quranpedia (https://quranpedia.net, "
        f"dump {dump_version}, mushafs-{mushaf_id}); pending Shatibiyyah verification."
    )

    def add_entry(
        base_word: dict[str, Any], op: str, variant_text: str, extra_note: str = ""
    ) -> None:
        base_text = base_word["uthmani"]
        if op == "replace" and unicodedata.normalize("NFC", variant_text) == unicodedata.normalize("NFC", base_text):
            return
        entries.append(
            {
                "loc": base_word["loc"],
                "op": op,
                "category": "farsh",
                "base_text": base_text,
                "variants": [
                    {
                        "text": variant_text,
                        "condition": "always",
                        "usul_tags": [],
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

                # لو الكلمة مطابقة لمصحف حفص داخل Quranpedia (نفس الأسرة) تخطّها فوراً
                if qp_tok and strict_compare_key(rw_tok) == strict_compare_key(qp_tok):
                    continue
                # فحص الفرق الحقيقي ضد hafs_base بعد تطبيع فروق الخط
                if strict_compare_key(rw_tok) != strict_compare_key(bw["uthmani"]):
                    # استبعاد حالة فرق الشدّة الإدغامية فقط إذا تطابق بدون شدّة وتطابق مع حفص
                    if qp_tok and compare_key(rw_tok) == compare_key(qp_tok) and compare_key(rw_tok) == compare_key(bw["uthmani"]):
                        continue
                    add_entry(bw, "replace", rw_tok)

        elif tag == "replace":
            if (i2 - i1) == (j2 - j1):
                for offset in range(i2 - i1):
                    bw = base_words[i1 + offset]
                    rw_tok = riwaya_tokens[j1 + offset]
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
        "--overwrite",
        action="store_true",
        help="Overwrite existing files in diffs/ (default: preserve existing files).",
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
    print(f"Quranpedia dump version: {dump_version} | mode: {'WRITE' if args.write else 'DRY-RUN'}")

    qp_hafs = fetch_json("https://quranpedia.net/dumps/mushafs-1.json.gz")["data"]
    qp_hafs_tokens_by_surah = {
        sid: tokenize_surah_text(qp_hafs, sid) for sid in surah_ids
    }

    written_count = 0
    skipped_existing = 0

    for riwaya_id in selected:
        mid = RIWAYA_MUSHAF_MAP[riwaya_id]
        mushaf = fetch_json(f"https://quranpedia.net/dumps/mushafs-{mid}.json.gz")["data"]

        total_entries = 0
        total_warnings: list[str] = []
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
            total_entries += len(entries)
            total_warnings.extend(warns)
            if sid in (1, 101):
                samples[sid] = entries

            if args.write:
                out_dir = DIFFS_DIR / riwaya_id
                out_dir.mkdir(parents=True, exist_ok=True)
                out_file = out_dir / f"{sid:03d}.json"
                if out_file.exists() and not args.overwrite:
                    skipped_existing += 1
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

        print(
            f"\n=== {riwaya_id} (mushafs-{mid}) | 38 surahs | entries={total_entries} | warnings={len(total_warnings)} ==="
        )
        for w in total_warnings[:5]:
            print(f"  WARN: {w}")
        for sid in (1, 101):
            s_entries = samples.get(sid, [])
            preview = ", ".join(
                f"{e['loc']}({e['base_text']} -> {e['variants'][0]['text']})"
                for e in s_entries[:6]
            )
            print(f"  Surah {sid:03d} ({len(s_entries)}): {preview or 'NONE'}")

    if args.write:
        print(f"\nDone: wrote {written_count} file(s), preserved {skipped_existing} existing file(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
