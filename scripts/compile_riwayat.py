from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
META_DIR = ROOT / "meta"
BASE_DIR = ROOT / "text" / "hafs_base"
DIFFS_DIR = ROOT / "diffs"
RENDERED_DIR = ROOT / "rendered"


def _apply_word_entries(
    word: dict[str, Any],
    w_entries: list[dict[str, Any]],
    rendered_w: int,
) -> tuple[dict[str, Any], list[str]]:
    loc = word["loc"]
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
        "w": rendered_w,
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

    tokens: list[str] = []
    if not deleted:
        tokens.append(text)
    tokens.extend(inserted_after)
    return word_out, tokens


def compile_surah(
    base_surah: dict[str, Any],
    diff_doc: dict[str, Any],
    verse_count_school: str,
    surah_vc: dict[str, Any],
) -> dict[str, Any]:
    surah_id = base_surah["surah_id"]
    if verse_count_school not in surah_vc.get("totals", {}):
        raise ValueError(
            f"School '{verse_count_school}' missing in verse_counts for surah {surah_id}"
        )

    entries_by_loc: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for entry in diff_doc.get("entries", []):
        entries_by_loc[entry["loc"]].append(entry)

    end_locs: set[str] = {
        ayah["words"][-1]["loc"] for ayah in base_surah["ayahs"] if ayah["words"]
    }
    for diff in surah_vc.get("differences", []):
        if verse_count_school in diff["counted_by"]:
            end_locs.add(diff["loc"])
        elif verse_count_school in diff["omitted_by"]:
            end_locs.discard(diff["loc"])

    basmalah_loc = base_surah["ayahs"][0]["words"][-1]["loc"]
    has_unnumbered_basmalah = surah_id == 1 and basmalah_loc not in end_locs
    basmalah_out: dict[str, Any] | None = None

    rendered_ayahs: list[dict[str, Any]] = []
    current_words: list[dict[str, Any]] = []
    current_tokens: list[str] = []
    current_kufi_ayahs: list[int] = []

    for ayah in base_surah["ayahs"]:
        ayah_kufi = ayah["ayah_kufi"]

        if has_unnumbered_basmalah and ayah_kufi == 1:
            b_words: list[dict[str, Any]] = []
            b_tokens: list[str] = []
            for idx, word in enumerate(ayah["words"], start=1):
                w_out, w_tokens = _apply_word_entries(
                    word, entries_by_loc.get(word["loc"], []), idx
                )
                b_words.append(w_out)
                b_tokens.extend(w_tokens)
            basmalah_out = {
                "ayah_kufi": 1,
                "text_uthmani": " ".join(b_tokens),
                "words": b_words,
            }
            continue

        for word in ayah["words"]:
            if ayah_kufi not in current_kufi_ayahs:
                current_kufi_ayahs.append(ayah_kufi)

            w_out, w_tokens = _apply_word_entries(
                word,
                entries_by_loc.get(word["loc"], []),
                len(current_words) + 1,
            )
            current_words.append(w_out)
            current_tokens.extend(w_tokens)

            if word["loc"] in end_locs:
                rendered_ayahs.append(
                    {
                        "ayah_number": len(rendered_ayahs) + 1,
                        "kufi_ayahs": current_kufi_ayahs,
                        "text_uthmani": " ".join(current_tokens),
                        "words": current_words,
                    }
                )
                current_words = []
                current_tokens = []
                current_kufi_ayahs = []

    if current_words:
        raise ValueError(
            f"Unclosed ayah buffer at end of surah {surah_id} for school '{verse_count_school}'"
        )

    expected_total = surah_vc["totals"][verse_count_school]
    if len(rendered_ayahs) != expected_total:
        raise ValueError(
            f"Surah {surah_id} ({verse_count_school}): compiled {len(rendered_ayahs)} ayahs, "
            f"expected {expected_total}"
        )

    result: dict[str, Any] = {
        "schema_version": "1.2.0",
        "riwaya_id": diff_doc["riwaya_id"],
        "source_poem": diff_doc["source_poem"],
        "verse_count_school": verse_count_school,
        "surah_id": surah_id,
        "name_ar": base_surah["name_ar"],
        "ayah_count": len(rendered_ayahs),
    }
    if basmalah_out is not None:
        result["basmalah"] = basmalah_out
    result["ayahs"] = rendered_ayahs
    return result


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    if not BASE_DIR.exists():
        print("Missing text/hafs_base/ directory. Run scripts/build_base.py first.")
        return 1

    narrators_doc = json.loads(
        (META_DIR / "narrators.json").read_text(encoding="utf-8")
    )
    riwaya_schools: dict[str, str] = {
        r["id"]: r["verse_count_school"] for r in narrators_doc["riwayat"]
    }

    vc_doc = json.loads((META_DIR / "verse_counts.json").read_text(encoding="utf-8"))
    vc_by_surah: dict[int, dict[str, Any]] = {
        s["surah_id"]: s for s in vc_doc["surahs"]
    }

    RENDERED_DIR.mkdir(parents=True, exist_ok=True)
    summary: dict[str, list[int]] = {}
    progress_by_riwaya: dict[str, dict[str, Any]] = {}

    for riwaya_dir in sorted(p for p in DIFFS_DIR.iterdir() if p.is_dir()):
        riwaya_id = riwaya_dir.name
        if riwaya_id not in riwaya_schools:
            print(f"Error: riwaya '{riwaya_id}' not found in meta/narrators.json")
            return 1

        school = riwaya_schools[riwaya_id]
        out_dir = RENDERED_DIR / riwaya_id
        out_dir.mkdir(parents=True, exist_ok=True)
        compiled_surahs: list[int] = []

        r_total = 0
        r_verified = 0
        r_reviewed = 0
        r_draft = 0
        r_verified_surahs = 0
        surah_progress: dict[str, dict[str, Any]] = {}

        for diff_file in sorted(riwaya_dir.glob("[0-9][0-9][0-9].json")):
            base_file = BASE_DIR / diff_file.name
            if not base_file.exists():
                print(f"Error: missing base file for {riwaya_id}/{diff_file.name}")
                return 1

            base_surah = json.loads(base_file.read_text(encoding="utf-8"))
            diff_doc = json.loads(diff_file.read_text(encoding="utf-8"))
            surah_id = base_surah["surah_id"]
            if surah_id not in vc_by_surah:
                print(f"Error: surah {surah_id} missing in meta/verse_counts.json")
                return 1

            entries = diff_doc.get("entries", [])
            s_tot = len(entries)
            s_ver = sum(1 for e in entries if e.get("status") == "verified")
            s_rev = sum(1 for e in entries if e.get("status") == "reviewed")
            s_drf = s_tot - s_ver - s_rev

            if s_tot == 0:
                s_state = "match"
            elif s_ver == s_tot:
                s_state = "verified"
                r_verified_surahs += 1
            elif s_ver > 0 or s_rev > 0:
                s_state = "partial"
            else:
                s_state = "draft"

            r_total += s_tot
            r_verified += s_ver
            r_reviewed += s_rev
            r_draft += s_drf
            surah_progress[str(surah_id)] = {
                "total": s_tot,
                "verified": s_ver,
                "reviewed": s_rev,
                "draft": s_drf,
                "state": s_state,
            }

            rendered = compile_surah(
                base_surah, diff_doc, school, vc_by_surah[surah_id]
            )
            out_file = out_dir / diff_file.name
            out_file.write_text(
                json.dumps(rendered, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            compiled_surahs.append(surah_id)

        if compiled_surahs:
            summary[riwaya_id] = compiled_surahs
            progress_by_riwaya[riwaya_id] = {
                "total_entries": r_total,
                "verified_entries": r_verified,
                "reviewed_entries": r_reviewed,
                "draft_entries": r_draft,
                "verified_surahs": r_verified_surahs,
                "surahs": surah_progress,
            }
            print(
                f"Compiled {riwaya_id}: {len(compiled_surahs)} surahs "
                f"(verified={r_verified}/{r_total})"
            )

    index_payload = {
        "schema_version": "1.2.0",
        "generated_by": "scripts/compile_riwayat.py",
        "riwayat": summary,
    }
    (RENDERED_DIR / "index.json").write_text(
        json.dumps(index_payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    progress_payload = {
        "schema_version": "1.0.0",
        "generated_by": "scripts/compile_riwayat.py",
        "riwayat": progress_by_riwaya,
    }
    (META_DIR / "review_progress.json").write_text(
        json.dumps(progress_payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    print(
        f"\nCompiled {sum(len(v) for v in summary.values())} surah file(s) "
        f"across {len(summary)} riwaya(t) and updated meta/review_progress.json."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
