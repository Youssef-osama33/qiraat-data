from __future__ import annotations

import gzip
import json
import sys
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
BASE_DIR = ROOT / "text" / "hafs_base"
META_DIR = ROOT / "meta"
DIFFS_DIR = ROOT / "diffs"


def sync_verse_counts(index_doc: dict[str, Any]) -> int:
    vc_path = META_DIR / "verse_counts.json"
    vc_doc = json.loads(vc_path.read_text(encoding="utf-8"))
    schools: list[str] = vc_doc["schools"]
    existing_by_id = {int(s["surah_id"]): s for s in vc_doc.get("surahs", [])}

    added = 0
    merged: list[dict[str, Any]] = []
    for s in index_doc["surahs"]:
        sid = int(s["surah_id"])
        if sid in existing_by_id:
            merged.append(existing_by_id[sid])
        else:
            kufi_total = int(s["ayah_count"])
            merged.append(
                {
                    "surah_id": sid,
                    "status": "draft",
                    "source": "بانتظار إسناد فروق عدّ الآي للمدارس الست",
                    "totals": {school: kufi_total for school in schools},
                    "differences": [],
                }
            )
            added += 1

    vc_doc["surahs"] = sorted(merged, key=lambda x: int(x["surah_id"]))
    vc_path.write_text(
        json.dumps(vc_doc, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return added


def scaffold_remaining_diffs(index_doc: dict[str, Any]) -> int:
    narrators = json.loads((META_DIR / "narrators.json").read_text(encoding="utf-8"))
    surah_ids = [int(s["surah_id"]) for s in index_doc["surahs"]]
    created = 0

    for r in narrators["riwayat"]:
        rid = r["id"]
        if rid == "hafs":
            continue
        poem = r["source_poem"]
        r_dir = DIFFS_DIR / rid
        r_dir.mkdir(parents=True, exist_ok=True)

        for sid in surah_ids:
            target = r_dir / f"{sid:03d}.json"
            if target.exists():
                continue
            payload = {
                "schema_version": "1.0.0",
                "riwaya_id": rid,
                "surah_id": sid,
                "source_poem": poem,
                "entries": [],
            }
            target.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            created += 1

    return created


def inspect_quranpedia_qiraat_dump() -> None:
    url = "https://quranpedia.net/dumps/qiraat.json.gz"
    try:
        req = urllib.request.Request(
            url, headers={"User-Agent": "qiraat-data-inspector/1.0"}
        )
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = gzip.decompress(resp.read())
        doc = json.loads(raw.decode("utf-8"))
        print("\n--- Quranpedia qiraat.json.gz Schema Probe ---")
        if isinstance(doc, dict):
            print("Top-level keys:", list(doc.keys()))
            data = doc.get("data", doc)
            if isinstance(data, list) and data:
                print("Items count:", len(data))
                print("Sample item[0]:", json.dumps(data[0], ensure_ascii=False)[:700])
            elif isinstance(data, dict):
                first_k = next(iter(data))
                print("Dict keys count:", len(data), "| first key:", first_k)
                print("Sample value:", json.dumps(data[first_k], ensure_ascii=False)[:700])
        elif isinstance(doc, list) and doc:
            print("List count:", len(doc))
            print("Sample item[0]:", json.dumps(doc[0], ensure_ascii=False)[:700])
    except Exception as exc:
        print(f"\n--- qiraat.json.gz probe skipped ({exc}) ---")


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    index_doc = json.loads((BASE_DIR / "index.json").read_text(encoding="utf-8"))
    vc_added = sync_verse_counts(index_doc)
    diffs_created = scaffold_remaining_diffs(index_doc)

    print(f"meta/verse_counts.json: added {vc_added} surahs (total={len(index_doc['surahs'])})")
    print(f"diffs/: created {diffs_created} scaffold surah files for remaining riwayat")
    inspect_quranpedia_qiraat_dump()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
