from __future__ import annotations

import gzip
import json
import sys
import urllib.request
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIFFS_DIR = ROOT / "diffs"
USER_AGENT = "qiraat-data-auditor/0.3 (+https://github.com/Youssef-osama33/qiraat-data)"


def fetch_gz_json(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=45) as resp:
        return json.loads(gzip.decompress(resp.read()).decode("utf-8"))


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    # 1. Load repo narrators & scope surahs
    narrators = json.loads((ROOT / "meta" / "narrators.json").read_text(encoding="utf-8"))["riwayat"]
    base_index = json.loads((ROOT / "text" / "hafs_base" / "index.json").read_text(encoding="utf-8"))
    scope_surahs = {s["surah_id"] for s in base_index["surahs"]}

    print("=== 1. Repo Narrators (meta/narrators.json) ===")
    print(", ".join(f"{i+1}:{r['id']}" for i, r in enumerate(narrators)))

    # 2. Analyze qiraat.json.gz for our 38 surahs
    q_doc = fetch_gz_json("https://quranpedia.net/dumps/qiraat.json.gz")
    rawi_names: dict[int, str] = {}
    diff_counts: Counter[int] = Counter()
    surah_coverage: dict[int, set[int]] = defaultdict(set)
    samples_12: list[str] = []

    already_have_rawis = {1, 2, 3, 4, 5, 6, 9, 10}  # 7 extracted + Hafs
    word_blocks_total = 0

    for item in q_doc["data"]:
        sid = item.get("surah")
        if sid not in scope_surahs:
            continue
        ayah = item.get("ayah")

        for block in item.get("qiraat", []):
            word_blocks_total += 1
            ayah_word = block.get("ayah_word", "")

            # Find Hafs (rawi=10) readings in this block
            hafs_texts: set[str] = set()
            variant_rows: list[tuple[str, list[int]]] = []

            for q in block.get("qiraat", []):
                q_text = (q.get("qiraa_text") or "").strip()
                r_ids: list[int] = []
                for rw in q.get("rewayat", []):
                    r = rw.get("rawi") or {}
                    rid = r.get("id")
                    if rid is None:
                        continue
                    if rid not in rawi_names:
                        rawi_names[rid] = (r.get("name") or r.get("full_name") or "").split(":")[0][:22]
                    r_ids.append(rid)
                    if rid == 10:
                        hafs_texts.add(q_text)
                variant_rows.append((q_text, r_ids))

            # Count real divergences from Hafs per rawi
            for q_text, r_ids in variant_rows:
                if q_text in hafs_texts:
                    continue
                missing_hits = [rid for rid in r_ids if rid not in already_have_rawis]
                for rid in r_ids:
                    if rid != 10:
                        diff_counts[rid] += 1
                        surah_coverage[rid].add(sid)

                if missing_hits and len(samples_12) < 12 and sid in (1, 78, 79, 80, 81, 89, 101, 112):
                    names = "+".join(rawi_names.get(r, str(r)) for r in missing_hits[:3])
                    if len(missing_hits) > 3:
                        names += f"+({len(missing_hits)-3})"
                    samples_12.append(f"  {sid}:{ayah} [{ayah_word}] -> ({names}): {q_text[:95]}")

    print(f"\n=== 2. qiraat.json.gz Divergences vs Hafs (38 surahs | {word_blocks_total} word blocks) ===")
    for rid in sorted(rawi_names):
        if rid == 10:
            continue
        tag = "DONE" if rid in already_have_rawis else "NEW "
        print(f"  [{tag}] rawi[{rid:02d}] {rawi_names[rid]:<14} | diffs={diff_counts[rid]:<3} | surahs={len(surah_coverage[rid])}/38")

    print("\n=== 3. Samples for the 12 Missing Riwayat ===")
    for line in samples_12:
        print(line)

    # 3. Audit current 7 riwayat drafts (Qunbul vs Bazzi + Warsh farsh)
    print("\n=== 4. Current Drafts Audit (Qunbul-only farsh vs Bazzi) ===")
    qunbul_extra: list[str] = []
    for q_file in sorted((DIFFS_DIR / "qunbul").glob("*.json")):
        b_file = DIFFS_DIR / "bazzi" / q_file.name
        q_doc_local = json.loads(q_file.read_text(encoding="utf-8"))
        b_doc_local = json.loads(b_file.read_text(encoding="utf-8"))
        b_locs = {e["loc"] for e in b_doc_local["entries"]}
        for e in q_doc_local["entries"]:
            if e["category"] == "farsh" and e["loc"] not in b_locs:
                qunbul_extra.append(f"{e['loc']}({e['base_text']}->{e['variants'][0]['text']})")

    print(f"Total Qunbul-only farsh entries: {len(qunbul_extra)}")
    for chunk_start in range(0, min(15, len(qunbul_extra)), 3):
        print("  " + " | ".join(qunbul_extra[chunk_start:chunk_start + 3]))

    print("\n=== 5. Current Drafts Audit (Warsh farsh samples, surahs 78-85) ===")
    warsh_farsh: list[str] = []
    for sid in range(78, 86):
        w_doc = json.loads((DIFFS_DIR / "warsh_azraq" / f"{sid:03d}.json").read_text(encoding="utf-8"))
        for e in w_doc["entries"]:
            if e["category"] == "farsh":
                warsh_farsh.append(f"{e['loc']}({e['base_text']}->{e['variants'][0]['text']})")
    print(f"Warsh farsh count in surahs 78-85: {len(warsh_farsh)}")
    for chunk_start in range(0, min(15, len(warsh_farsh)), 3):
        print("  " + " | ".join(warsh_farsh[chunk_start:chunk_start + 3]))

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
