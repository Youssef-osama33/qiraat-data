from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
BASE_DIR = ROOT / "text" / "hafs_base"
DIFFS_DIR = ROOT / "diffs"
RENDERED_DIR = ROOT / "rendered"


def compile_surah(base_surah: dict[str, Any], diff_doc: dict[str, Any]) -> dict[str, Any]:
    entries_by_loc: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for entry in diff_doc.get("entries", []):
        entries_by_loc[entry["loc"]].append(entry)

    rendered_ayahs: list[dict[str, Any]] = []
    for ayah in base_surah["ayahs"]:
        rendered_words: list[dict[str, Any]] = []
        tokens_for_join: list[str] = []

        for word in ayah["words"]:
            loc = word["loc"]
            w_entries = entries_by_loc.get(loc, [])
            text = word["uthmani"]
            deleted = False
            inserted_after: list[str] = []
            usul_tags: list[str] = []
            variants_meta: list[dict[str, Any]] = []
            diff_applied = False

            for entry in w_entries:
                diff_applied = True
                op = entry["op"]
                variants = entry.get("variants", [])

                if op == "replace" and variants:
                    text = variants[0]["text"]
                elif op == "delete":
                    deleted = True
                elif op == "insert" and variants:
                    inserted_after.append(variants[0]["text"])

                for v in variants:
                    for tag in v.get("usul_tags", []):
                        if tag not in usul_tags:
                            usul_tags.append(tag)
                    variants_meta.append(
                        {
                            "category": entry["category"],
                            "op": op,
                            "text": v["text"],
                            "condition": v.get("condition", "always"),
                            "usul_tags": v.get("usul_tags", []),
                            "status": entry["status"],
                        }
                    )

            word_out: dict[str, Any] = {
                "w": word["w"],
                "loc": loc,
                "text": text,
                "imlaei_base": word["imlaei"],
                "diff_applied": diff_applied,
            }
            if deleted:
                word_out["deleted"] = True
            if inserted_after:
                word_out["inserted_after"] = inserted_after
            if usul_tags:
                word_out["usul_tags"] = usul_tags
            if variants_meta:
                word_out["variants"] = variants_meta

            rendered_words.append(word_out)
            if not deleted:
                tokens_for_join.append(text)
            tokens_for_join.extend(inserted_after)

        rendered_ayahs.append(
            {
                "ayah_kufi": ayah["ayah_kufi"],
                "text_uthmani": " ".join(tokens_for_join),
                "words": rendered_words,
            }
        )

    return {
        "schema_version": "1.1.0",
        "riwaya_id": diff_doc["riwaya_id"],
        "source_poem": diff_doc["source_poem"],
        "surah_id": base_surah["surah_id"],
        "name_ar": base_surah["name_ar"],
        "ayahs": rendered_ayahs,
    }


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    if not BASE_DIR.exists():
        print("Missing text/hafs_base/ directory. Run scripts/build_base.py first.")
        return 1

    RENDERED_DIR.mkdir(parents=True, exist_ok=True)
    summary: dict[str, list[int]] = {}

    for riwaya_dir in sorted(p for p in DIFFS_DIR.iterdir() if p.is_dir()):
        riwaya_id = riwaya_dir.name
        out_dir = RENDERED_DIR / riwaya_id
        out_dir.mkdir(parents=True, exist_ok=True)
        compiled_surahs: list[int] = []

        for diff_file in sorted(riwaya_dir.glob("[0-9][0-9][0-9].json")):
            base_file = BASE_DIR / diff_file.name
            if not base_file.exists():
                print(f"Skipping {riwaya_id}/{diff_file.name}: missing base file")
                continue

            base_surah = json.loads(base_file.read_text(encoding="utf-8"))
            diff_doc = json.loads(diff_file.read_text(encoding="utf-8"))
            rendered = compile_surah(base_surah, diff_doc)

            out_file = out_dir / diff_file.name
            out_file.write_text(
                json.dumps(rendered, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            compiled_surahs.append(base_surah["surah_id"])
            print(f"Compiled rendered/{riwaya_id}/{diff_file.name}")

        if compiled_surahs:
            summary[riwaya_id] = compiled_surahs

    index_payload = {
        "schema_version": "1.1.0",
        "generated_by": "scripts/compile_riwayat.py",
        "riwayat": summary,
    }
    (RENDERED_DIR / "index.json").write_text(
        json.dumps(index_payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"\nCompiled {sum(len(v) for v in summary.values())} surah file(s) across {len(summary)} riwaya(t).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
