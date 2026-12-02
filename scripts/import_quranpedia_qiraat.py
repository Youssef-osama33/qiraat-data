from __future__ import annotations

import argparse
import gzip
import json
import re
import sys
import unicodedata
import urllib.request
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
BASE_DIR = ROOT / "text" / "hafs_base"
META_DIR = ROOT / "meta"
DIFFS_DIR = ROOT / "diffs"

QIRAAT_URL = "https://quranpedia.net/dumps/qiraat.json.gz"
USER_AGENT = "qiraat-data-importer/0.2 (+https://github.com/Youssef-osama33/qiraat-data)"

TARGET_RIWAYAT = {
    "hisham",
    "ibn_dhakwan",
    "khalaf_hamzah",
    "khallad",
    "abu_harith",
    "duri_kisai",
    "ibn_wardan",
    "ibn_jammaz",
    "ruways",
    "rawh",
    "ishaq",
    "idris",
}
TARGET_SURAHS = set(range(2, 78))

FORBIDDEN_RE = re.compile(r"[\u200b\ufeff\u200e\u200f\u00a0]")
WAQF_RE = re.compile(r"[\u06d6-\u06db\u06de\u06e9]")
STAGGERED_TANWEEN_RE = re.compile(r"([\u064b\u064c\u064d])\u06ed")
HARAKAT_RE = re.compile(
    r"[\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06ed\u08d3-\u08ff\u0640]"
)
PUNCT_RE = re.compile(r"[^\u0621-\u065f\u0670\u0671\u06d6-\u06ed\s]")

# إزالة العبارات المنفية (بلا سكت، دون نقل، عدم الإشمام، ترك الإدغام، لا إمالة...) قبل استنتاج الوسوم
NEGATED_TERM_RE = re.compile(
    r"(?:^|\s)(?:و|ف|ب)?"
    r"(?:لا|بلا|بدون|من\s+دون|دون|بغير|من\s+غير|غير|عدم|بعدم|مع\s+عدم|ترك|بترك|ليس\s+فيه|ليس\s+فيها)"
    r"\s+(?:ال)?"
    r"(?:سكت\w*|نقل\w*|اشمام\w*|امال\w*|تقليل\w*|ادغام\w*|تسهيل\w*|ابدال\w*|ادخال\w*|صل[هت]\w*|اخفاء\w*|قصر\w*|مد\w*|تشديد\w*|فتح\w*)"
)


def fetch_json_url(url: str, timeout: int = 45) -> Any:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
    if url.endswith(".gz"):
        raw = gzip.decompress(raw)
    return json.loads(raw.decode("utf-8"))


def clean_note_text(text: str) -> str:
    s = unicodedata.normalize("NFC", text or "")
    s = FORBIDDEN_RE.sub("", s)
    s = STAGGERED_TANWEEN_RE.sub(r"\1", s)
    s = re.sub(r"\s+", " ", s)
    return s.strip()


def clean_quran_token(text: str) -> str:
    s = clean_note_text(text)
    s = WAQF_RE.sub("", s)
    s = PUNCT_RE.sub("", s)
    s = s.replace("\u06e1", "\u0652")
    return unicodedata.normalize("NFC", s.strip())


def norm_name(text: str) -> str:
    s = HARAKAT_RE.sub("", text or "")
    s = re.sub(r"[أإآٱ]", "ا", s)
    s = s.replace("ى", "ي").replace("ة", "ه")
    return re.sub(r"\s+", " ", s).strip()


def strip_negated_terms(norm_desc: str) -> str:
    prev = None
    cur = norm_desc
    while cur != prev:
        prev = cur
        cur = NEGATED_TERM_RE.sub(" ", cur)
    return re.sub(r"\s+", " ", cur).strip()


def map_rawi_to_id(rawi: dict[str, Any]) -> str | None:
    r_name = norm_name(rawi.get("name", ""))
    r_full = norm_name(rawi.get("full_name", ""))
    qiraa = rawi.get("qiraa") or {}
    q_text = norm_name(f"{qiraa.get('short_name', '')} {qiraa.get('full_name', '')}")

    if "حفص" in r_name:
        return "hafs_asim"
    if "شعب" in r_name:
        return "shubah"
    if "قالون" in r_name:
        return "qaloon"
    if "ورش" in r_name:
        return "warsh_azraq"
    if "بزي" in r_name:
        return "bazzi"
    if "قنبل" in r_name:
        return "qunbul"
    if "سوسي" in r_name:
        return "susi"
    if "دوري" in r_name:
        if "كسائ" in q_text or "كساي" in q_text or "كسائ" in r_full:
            return "duri_kisai"
        return "duri_abu_amr"
    if "هشام" in r_name:
        return "hisham"
    if "ذكوان" in r_name:
        return "ibn_dhakwan"
    if "خلف" in r_name:
        return "khalaf_hamzah"
    if "خلاد" in r_name:
        return "khallad"
    if "حارث" in r_name or "ليث" in r_name:
        return "abu_harith"
    if "وردان" in r_name:
        return "ibn_wardan"
    if "جماز" in r_name:
        return "ibn_jammaz"
    if "رويس" in r_name:
        return "ruways"
    if "روح" in r_name:
        return "rawh"
    if "اسحاق" in r_name:
        return "ishaq"
    if "ادريس" in r_name:
        return "idris"
    return None


def skeleton(word: str, strip_medial_alif: bool = False) -> str:
    s = clean_quran_token(word)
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
    if strip_medial_alif and len(s) > 2:
        s = s[0] + s[1:-1].replace("ا", "") + s[-1]
    return s


def tokens_match(a: str, b: str) -> bool:
    if not a or not b:
        return False
    sa, sb = skeleton(a), skeleton(b)
    if sa == sb:
        return True
    if skeleton(a, True) == skeleton(b, True):
        return True
    if sa.replace("و", "ا") == sb.replace("و", "ا"):
        return True
    return False


def locate_phrase_words(
    flat_words: list[tuple[int, dict[str, Any]]],
    target_ayah: int,
    phrase: str,
) -> list[dict[str, Any]]:
    raw_tokens = [t for t in (clean_quran_token(x) for x in phrase.split()) if t]
    if not raw_tokens:
        return []

    n = len(raw_tokens)
    best_span: list[dict[str, Any]] = []
    best_dist = 10**9

    for i in range(0, len(flat_words) - n + 1):
        start_ayah = flat_words[i][0]
        dist = abs(start_ayah - target_ayah)
        if dist > 6:
            continue

        matched = True
        for k in range(n):
            bw = flat_words[i + k][1]
            if not (
                tokens_match(raw_tokens[k], bw["imlaei"])
                or tokens_match(raw_tokens[k], bw["uthmani"])
            ):
                matched = False
                break

        if matched and dist < best_dist:
            best_dist = dist
            best_span = [flat_words[i + k][1] for k in range(n)]
            if dist == 0:
                break

    if best_span:
        return best_span

    first_tok = raw_tokens[0]
    for ayah_kufi, bw in flat_words:
        if abs(ayah_kufi - target_ayah) > 2:
            continue
        if tokens_match(first_tok, bw["imlaei"]) or tokens_match(first_tok, bw["uthmani"]):
            return [bw]

    return []


def split_qiraa_text(qiraa_text: str) -> tuple[str, str]:
    cleaned = clean_note_text(qiraa_text)
    m = re.match(r"^\(([^)]+)\)\s*(.*)$", cleaned)
    if m:
        return clean_note_text(m.group(1)), clean_note_text(m.group(2))
    return "", cleaned


def infer_usul_tags(desc: str, riwaya_id: str) -> list[str]:
    d_raw = norm_name(desc)
    # نلتقط "بلا غنة" قبل إزالة عبارات النفي لأنها وصف إيجابي للإدغام بغير غنة
    has_bila_ghunnah = bool(re.search(r"(?:بلا|بدون|دون|بغير|غير)\s+غنه", d_raw))
    d = strip_negated_terms(d_raw)

    tags: list[str] = []

    def add(t: str) -> None:
        if t not in tags:
            tags.append(t)

    # 1. الإدغام
    if re.search(r"(?:^|\s)(?:و|ف|ب)?(?:ال)?(?:ادغام|ادغم\w*)", d):
        if "كبير" in d:
            add("idgham_kabir")
        elif has_bila_ghunnah:
            add("idgham_bila_ghunnah")
        else:
            add("idgham_mutaqaribayn")

    # 2. السكت (بعد إزالة "بلا سكت" و"ترك السكت" و"دون سكت")
    if re.search(r"(?:^|\s)(?:و|ف|ب)?(?:ال)?سكت(?:ه|ا)?(?:\s|$)", d):
        if riwaya_id in ("khalaf_hamzah", "khallad", "idris", "ibn_wardan", "ibn_jammaz"):
            if "ال" in d.split() or "التعريف" in d:
                add("sakt_al")
            elif "مفصول" in d:
                add("sakt_mafsul")
            else:
                add("sakt")

    # 3. الإشمام (حصر إشمام الصاد زاياً في حمزة فقط؛ وعدم إسناده للدرة مطلقاً)
    if re.search(r"(?:^|\s)(?:و|ف|ب)?(?:ال)?(?:اشمام|اشم\w*)", d):
        if ("صاد" in d or "زاي" in d) and riwaya_id in ("khalaf_hamzah", "khallad"):
            add("ishmam_sad_zay")
        elif "صاد" not in d and "زاي" not in d:
            add("ishmam_kasrah_damm")

    # 4. الإمالة والتقليل
    if re.search(r"(?:^|\s)(?:و|ف|ب)?(?:ال)?امال\w*", d):
        add("imalah")
    if re.search(r"(?:^|\s)(?:و|ف|ب)?(?:ال)?تقليل(?:\s|$)", d) or "بين بين" in d:
        add("taqlil")

    # 5. الهمز
    if re.search(r"(?:^|\s)(?:و|ف|ب)?(?:ال)?(?:تسهيل|سهل\w*)", d):
        add("tashil")
    if re.search(r"(?:^|\s)(?:و|ف|ب)?(?:ال)?(?:ابدال|ابدل\w*)", d):
        add("ibdal")
    if re.search(r"(?:^|\s)(?:و|ف|ب)?(?:ال)?نقل(?:\s|$)", d):
        add("naql")
    if re.search(r"(?:^|\s)(?:و|ف|ب)?(?:ال)?(?:ادخال|ادخل\w*)", d):
        add("idkhal")

    # 6. صلة ميم الجمع (مطابقة كلمة "صلة" بدقة دون "وصل/وصلاً")
    if re.search(r"(?:^|\s)(?:و|ف|ب)?(?:ال)?صله(?:\s|$)", d) and "ميم" in d:
        add("meem_jam_silah")

    # 7. قصر المنفصل
    if re.search(r"(?:^|\s)(?:و|ف|ب)?(?:ال)?قصر(?:\s|$)", d) and ("منفصل" in d or "المد" in d):
        add("madd_munfasil_qasr")

    # 8. إخفاء النون عند الغين والخاء (خاص بأبي جعفر فقط)
    if (
        riwaya_id in ("ibn_wardan", "ibn_jammaz")
        and re.search(r"(?:^|\s)(?:و|ف|ب)?(?:ال)?اخفاء(?:\s|$)", d)
        and ("غين" in d or "خاء" in d)
    ):
        add("ikhfa_ghayn_kha")

    # 9. هاء الضمير
    if "هاء" in d or "الهاء" in d:
        if "ضم" in d:
            add("ha_damir_damm")
        elif "اسكان" in d or "سكن" in d:
            add("ha_damir_iskan")

    # 10. الياءات
    if "ياء" in d and ("اضاف" in d or "فتح" in d):
        add("ya_idafah_fath")
    if "ياء" in d and ("اثبات" in d or "اثبت" in d or "زائد" in d):
        add("ya_zawaid_ithbat")

    # 11. وقف حمزة
    if riwaya_id in ("khalaf_hamzah", "khallad") and "وقف" in d and "همز" in d:
        add("waqf_hamzah")

    return tags


def is_performance_only(tags: list[str]) -> bool:
    perf = {
        "sakt",
        "sakt_al",
        "sakt_mafsul",
        "imalah",
        "taqlil",
        "ishmam_sad_zay",
        "ishmam_kasrah_damm",
        "idgham_kabir",
        "idgham_bila_ghunnah",
        "idgham_mutaqaribayn",
        "ikhfa_ghayn_kha",
        "tashil",
        "madd_munfasil_qasr",
        "waqf_hamzah",
    }
    return bool(tags) and set(tags).issubset(perf)


def norm_compare_token(tok: str) -> str:
    s = clean_quran_token(tok)
    s = s.replace("ٱ", "ا").replace("\u0640", "").replace("\u0652", "")
    return unicodedata.normalize("NFC", s)


def probe_external_verse_counts() -> list[str]:
    out: list[str] = ["### External Verse Counts Sources Probe"]
    probes = [
        ("quranpedia manifest", "https://quranpedia.net/dumps/manifest.json"),
        ("github quranpedia/qiraat-ayah-map", "https://api.github.com/repos/quranpedia/qiraat-ayah-map/contents"),
        ("github quran-ws/qiraat-ayah-map", "https://api.github.com/repos/quran-ws/qiraat-ayah-map/contents"),
    ]
    for label, url in probes:
        try:
            data = fetch_json_url(url, timeout=20)
            if isinstance(data, list):
                names = [f"{item.get('name')} ({item.get('type')})" for item in data[:25]]
                out.append(f"- **{label}:** {', '.join(names)}")
            elif isinstance(data, dict):
                out.append(f"- **{label}:** keys={list(data.keys())} | snippet=`{json.dumps(data, ensure_ascii=False)[:350]}`")
        except Exception as exc:
            out.append(f"- **{label}:** unavailable ({exc})")
    return out


def audit_legacy_durrah_ishmam() -> list[str]:
    durrah_rids = {"ibn_wardan", "ibn_jammaz", "ruways", "rawh", "ishaq", "idris"}
    hits: list[str] = []
    for rid in sorted(durrah_rids):
        r_dir = DIFFS_DIR / rid
        if not r_dir.exists():
            continue
        for f in sorted(r_dir.glob("[0-9][0-9][0-9].json")):
            doc = json.loads(f.read_text(encoding="utf-8"))
            for e in doc.get("entries", []):
                tags = [t for v in (e.get("variants") or []) for t in (v.get("usul_tags") or [])]
                if "ishmam_sad_zay" in tags:
                    hits.append(
                        f"- `{rid}` `{e['loc']}`: `{e['base_text']}` -> `{e['variants'][0]['text']}` | note: {e.get('reviewer_notes', '')}"
                    )
    return hits


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(
        description="Import surahs 002-077 diffs for the 12 remaining riwayat from Quranpedia qiraat.json.gz."
    )
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--summary-md", type=Path, default=None)
    args = parser.parse_args()

    narrators_doc = json.loads((META_DIR / "narrators.json").read_text(encoding="utf-8"))
    poem_by_riwaya = {r["id"]: r["source_poem"] for r in narrators_doc["riwayat"]}

    flat_by_surah: dict[int, list[tuple[int, dict[str, Any]]]] = {}
    for sid in sorted(TARGET_SURAHS):
        surah_doc = json.loads((BASE_DIR / f"{sid:03d}.json").read_text(encoding="utf-8"))
        flat: list[tuple[int, dict[str, Any]]] = []
        for ayah in surah_doc["ayahs"]:
            ak = int(ayah["ayah_kufi"])
            for w in ayah["words"]:
                flat.append((ak, w))
        flat_by_surah[sid] = flat

    dump = fetch_json_url(QIRAAT_URL, timeout=60)
    items = dump.get("data", [])

    collected: dict[tuple[str, int], dict[tuple[str, str], dict[str, Any]]] = defaultdict(dict)
    unmatched_rawis: Counter[str] = Counter()
    stats = Counter()
    per_riwaya = defaultdict(Counter)

    def upsert_entry(
        riwaya_id: str,
        surah_id: int,
        base_word: dict[str, Any],
        op: str,
        category: str,
        var_text: str,
        usul_tags: list[str],
        note: str,
    ) -> None:
        base_text = base_word["uthmani"]
        v_text = clean_quran_token(var_text) if op == "replace" else base_text

        if op == "replace":
            if not v_text or unicodedata.normalize("NFC", v_text) == unicodedata.normalize("NFC", base_text):
                op = "feature_only"
                v_text = base_text

        if op == "feature_only":
            v_text = base_text
            if not usul_tags:
                usul_tags = ["farsh"] if category == "farsh" else ["usul_generic"]

        key = (base_word["loc"], category)
        bucket = collected[(riwaya_id, surah_id)]
        poem = poem_by_riwaya[riwaya_id]

        if key not in bucket:
            bucket[key] = {
                "loc": base_word["loc"],
                "op": op,
                "category": category,
                "base_text": base_text,
                "variants": [
                    {
                        "text": v_text,
                        "condition": "always",
                        "usul_tags": list(usul_tags),
                    }
                ],
                "evidence": {
                    "poem": poem,
                    "bayt_number": None,
                    "bayt_text": "",
                },
                "status": "draft",
                "reviewer_notes": note,
            }
            per_riwaya[riwaya_id][op] += 1
            per_riwaya[riwaya_id][category] += 1
        else:
            existing = bucket[key]
            ex_tags = existing["variants"][0]["usul_tags"]
            for t in usul_tags:
                if t not in ex_tags:
                    ex_tags.append(t)
            if existing["op"] == "feature_only" and op == "replace":
                existing["op"] = "replace"
                existing["variants"][0]["text"] = v_text
            if note and note not in existing["reviewer_notes"]:
                existing["reviewer_notes"] = f"{existing['reviewer_notes']} | {note}"

    for item in items:
        sid = int(item.get("surah", 0))
        if sid not in TARGET_SURAHS:
            continue
        target_ayah = int(item.get("ayah", 0))
        flat_words = flat_by_surah[sid]

        for group in item.get("qiraat", []) or []:
            ayah_word = clean_note_text(group.get("ayah_word", ""))
            sub_qiraat = group.get("qiraat", []) or []
            if not ayah_word or len(sub_qiraat) < 2:
                continue

            stats["phrase_groups"] += 1

            hafs_idx: int | None = None
            parsed_sub: list[tuple[str, str, set[str]]] = []

            for idx, sq in enumerate(sub_qiraat):
                q_text = sq.get("qiraa_text", "")
                paren, desc = split_qiraa_text(q_text)
                rids: set[str] = set()
                for rw in sq.get("rewayat", []) or []:
                    rawi_obj = rw.get("rawi") or {}
                    rid = map_rawi_to_id(rawi_obj)
                    if rid is None:
                        unmatched_rawis[rawi_obj.get("name", "?")] += 1
                    else:
                        rids.add(rid)
                if "hafs_asim" in rids:
                    hafs_idx = idx
                parsed_sub.append((paren, desc, rids))

            if hafs_idx is None:
                stats["skipped_no_hafs_group"] += 1
                continue

            hafs_paren, _, hafs_rids = parsed_sub[hafs_idx]
            hafs_paren_toks = [t for t in (clean_quran_token(x) for x in hafs_paren.split()) if t]

            matched_words = locate_phrase_words(flat_words, target_ayah, ayah_word)
            if not matched_words:
                stats["unmatched_phrase_loc"] += 1
                continue

            stats["matched_phrase_loc"] += 1

            for idx, (var_paren, desc, rids) in enumerate(parsed_sub):
                if idx == hafs_idx:
                    continue

                target_rids = (rids - hafs_rids) & TARGET_RIWAYAT
                if not target_rids:
                    continue

                var_paren_toks = [t for t in (clean_quran_token(x) for x in var_paren.split()) if t]
                note = clean_note_text(
                    f"({var_paren}) {desc}" if var_paren else desc
                ) or "خلاف قراءة مستورد من Quranpedia (مسودة للمراجعة)"

                for rid in sorted(target_rids):
                    tags = infer_usul_tags(desc, rid)
                    category = "usul" if tags else "farsh"
                    perf_only = is_performance_only(tags)

                    if (
                        not perf_only
                        and var_paren_toks
                        and len(var_paren_toks) == len(matched_words)
                    ):
                        changed_any = False
                        for k, bw in enumerate(matched_words):
                            vt = var_paren_toks[k]
                            ht = hafs_paren_toks[k] if len(hafs_paren_toks) == len(matched_words) else bw["uthmani"]
                            if norm_compare_token(vt) != norm_compare_token(ht):
                                upsert_entry(rid, sid, bw, "replace", category, vt, tags, note)
                                changed_any = True

                        if not changed_any:
                            upsert_entry(rid, sid, matched_words[0], "feature_only", category, matched_words[0]["uthmani"], tags, note)
                    else:
                        upsert_entry(rid, sid, matched_words[0], "feature_only", category, matched_words[0]["uthmani"], tags, note)

    files_written = 0
    total_entries = 0

    for rid in sorted(TARGET_RIWAYAT):
        poem = poem_by_riwaya[rid]
        r_dir = DIFFS_DIR / rid
        r_dir.mkdir(parents=True, exist_ok=True)

        for sid in sorted(TARGET_SURAHS):
            bucket = collected.get((rid, sid), {})
            entries = sorted(
                bucket.values(),
                key=lambda e: tuple(int(p) for p in e["loc"].split(":")),
            )
            total_entries += len(entries)
            if not args.dry_run:
                payload = {
                    "schema_version": "1.0.0",
                    "riwaya_id": rid,
                    "surah_id": sid,
                    "source_poem": poem,
                    "entries": entries,
                }
                out_file = r_dir / f"{sid:03d}.json"
                out_file.write_text(
                    json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8",
                )
                files_written += 1

    lines = [
        f"## Import 12 Remaining Riwayat v0.2 — Negation-Cleaned ({'DRY RUN' if args.dry_run else 'APPLIED'})",
        "",
        f"- **Surahs targeted:** 002–077 (76 surahs, preserving 001 & 078–114)",
        f"- **Phrase groups scanned:** {stats['phrase_groups']}",
        f"- **Matched to hafs_base loc:** {stats['matched_phrase_loc']}",
        f"- **Unmatched phrases (skipped safely):** {stats['unmatched_phrase_loc']}",
        f"- **Total diff entries generated:** {total_entries}",
        f"- **Files written:** {files_written}",
        "",
        "| Riwaya | Total Entries | Replace | Feature Only | Usul | Farsh |",
        "| :--- | :---: | :---: | :---: | :---: | :---: |",
    ]
    for rid in sorted(TARGET_RIWAYAT):
        c = per_riwaya[rid]
        tot = c["replace"] + c["feature_only"]
        lines.append(
            f"| `{rid}` | {tot} | {c['replace']} | {c['feature_only']} | {c['usul']} | {c['farsh']} |"
        )

    legacy_ishmam = audit_legacy_durrah_ishmam()
    if legacy_ishmam:
        lines.append("")
        lines.append("### Remaining Durrah `ishmam_sad_zay` Audit (to review)")
        lines.extend(legacy_ishmam)

    lines.append("")
    lines.extend(probe_external_verse_counts())

    report = "\n".join(lines) + "\n"
    print(report)
    if args.summary_md:
        args.summary_md.write_text(report, encoding="utf-8")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
