from __future__ import annotations

import gzip
import json
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
USER_AGENT = "qiraat-data-inspector/0.2 (+https://github.com/Youssef-osama33/qiraat-data)"

MUSHAF_TARGETS = [
    (4, "warsh_azraq", "madani_2"),
    (5, "bazzi", "makki"),
    (6, "duri_abu_amr", "basri"),
    (7, "qaloon", "madani_1"),
    (8, "qunbul", "makki"),
    (9, "shubah", "kufi"),
    (10, "susi", "basri"),
]


def fetch_gz_json(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=45) as resp:
        return json.loads(gzip.decompress(resp.read()).decode("utf-8"))


def has_special_glyphs(text: str) -> list[str]:
    found: set[str] = set()
    for ch in text:
        cp = ord(ch)
        if (0x0870 <= cp <= 0x08FF) or (0xE000 <= cp <= 0xF8FF) or cp == 0x06D2:
            found.add(f"U+{cp:04X}")
    return sorted(found)


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    vc_doc = json.loads((ROOT / "meta" / "verse_counts.json").read_text(encoding="utf-8"))
    vc_totals = {s["surah_id"]: s["totals"] for s in vc_doc["surahs"]}

    print("=== 1. Audit 7 Mushafs (Encoding + Verse Count Cross-Check) ===")
    for mid, rid, school in MUSHAF_TARGETS:
        doc = fetch_gz_json(f"https://quranpedia.net/dumps/mushafs-{mid}.json.gz")
        surahs = {s["id"]: s["ayahs"] for s in doc["data"]["surahs"]}
        f_ayahs = surahs[1]
        sample = next((a["text"] for a in f_ayahs if "يَوْمِ" in a["text"] or "يَوۡمِ" in a["text"]), f_ayahs[0]["text"])
        special = has_special_glyphs(" ".join(a["text"] for a in f_ayahs))

        mismatches = []
        for sid, totals in vc_totals.items():
            actual = len(surahs[sid])
            expected = totals[school]
            if actual != expected:
                mismatches.append(f"s{sid}:{actual}!={expected}")

        print(f"[{mid}] {rid} ({school}) | special={special[:6]} | sample={sample}")
        print(f"    vc_mismatches({len(mismatches)}): {', '.join(mismatches) if mismatches else 'NONE'}")

    print("\n=== 2. Audit qiraat.json.gz (All 20 Riwayat Coverage) ===")
    q_doc = fetch_gz_json("https://quranpedia.net/dumps/qiraat.json.gz")
    entries = q_doc["data"]
    scope_entries = [e for e in entries if e.get("surah") in vc_totals]

    rawis: dict[int, str] = {}
    for e in entries:
        for block in e.get("qiraat", []):
            for q in block.get("qiraat", []):
                for rw in q.get("rewayat", []):
                    r = rw.get("rawi") or {}
                    if "id" in r and r["id"] not in rawis:
                        name = r.get("name") or r.get("full_name") or ""
                        rawis[r["id"]] = name.split(":")[0][:32]

    print(f"Total ayah blocks: {len(entries)} | In our 38 surahs: {len(scope_entries)} | Unique rawis: {len(rawis)}")
    for rid_num in sorted(rawis):
        print(f"  rawi[{rid_num:02d}] = {rawis[rid_num]}")

    print("\n=== 3. qiraat.json.gz Sample: Surah 1 (Al-Fatihah) ===")
    for e in scope_entries:
        if e.get("surah") == 1:
            for block in e.get("qiraat", []):
                word = block.get("ayah_word", "")
                q_count = len(block.get("qiraat", []))
                first_txt = block["qiraat"][0].get("qiraa_text", "")[:70] if q_count else ""
                print(f"  1:{e.get('ayah')} | word='{word}' | variants={q_count} | ex='{first_txt}'")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
