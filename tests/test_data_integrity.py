from __future__ import annotations

from collections import Counter
import json
import re
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts.compile_riwayat import compile_surah
from scripts.validate import (
    BaseIndexFile,
    BaseSurahFile,
    NarratorsFile,
    RenderedSurahFile,
    RiwayaSurahDiffFile,
    VerseCountsFile,
    validate_all,
)


def _nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)


def _extract_rendered_locs(rendered: dict) -> list[str]:
    locs: list[str] = []
    if rendered.get("basmalah"):
        locs.extend(w["loc"] for w in rendered["basmalah"]["words"])
    for ayah in rendered["ayahs"]:
        locs.extend(w["loc"] for w in ayah["words"])
    return locs


def test_all_data_passes_validation() -> None:
    errors = validate_all()
    assert errors == [], "Validation errors found:\n" + "\n".join(errors)


def test_hafs_base_structure_continuity_and_totals() -> None:
    base_dir = ROOT / "text" / "hafs_base"
    index = json.loads((base_dir / "index.json").read_text(encoding="utf-8"))

    assert index["surah_count"] == 38
    assert index["total_ayahs"] == 571
    surah_ids = [s["surah_id"] for s in index["surahs"]]
    assert surah_ids == [1, *range(78, 115)]

    actual_total_ayahs = 0
    actual_total_words = 0

    for entry in index["surahs"]:
        sid = entry["surah_id"]
        surah = json.loads((base_dir / entry["file"]).read_text(encoding="utf-8"))
        ayah_nums = [a["ayah_kufi"] for a in surah["ayahs"]]
        assert ayah_nums == list(range(1, len(ayah_nums) + 1)), (
            f"Non-contiguous ayah numbers in surah {sid}"
        )

        word_count = 0
        for ayah in surah["ayahs"]:
            assert len(ayah["words"]) >= 1, f"Empty ayah {sid}:{ayah['ayah_kufi']}"
            for w in ayah["words"]:
                assert w["uthmani"] == w["uthmani"].strip(), f"Edge whitespace at {w['loc']}"
                assert w["imlaei"] == w["imlaei"].strip(), f"Edge whitespace in imlaei at {w['loc']}"
                assert "  " not in w["uthmani"], f"Double space at {w['loc']}"
                word_count += 1

        assert len(surah["ayahs"]) == entry["ayah_count"]
        assert word_count == entry["word_count"]
        actual_total_ayahs += len(surah["ayahs"])
        actual_total_words += word_count

    assert actual_total_ayahs == index["total_ayahs"]
    assert actual_total_words == index["total_words"]


def test_fatihah_word_and_ayah_counts() -> None:
    fatihah = json.loads(
        (ROOT / "text" / "hafs_base" / "001.json").read_text(encoding="utf-8")
    )
    assert len(fatihah["ayahs"]) == 7
    total_words = sum(len(a["words"]) for a in fatihah["ayahs"])
    assert total_words == 29


def test_verse_counts_invariants_and_kufi_boundary_law() -> None:
    base_dir = ROOT / "text" / "hafs_base"
    index = json.loads((base_dir / "index.json").read_text(encoding="utf-8"))
    vc = json.loads((ROOT / "meta" / "verse_counts.json").read_text(encoding="utf-8"))
    narrators = json.loads((ROOT / "meta" / "narrators.json").read_text(encoding="utf-8"))

    base_kufi = {s["surah_id"]: s["ayah_count"] for s in index["surahs"]}
    vc_ids = [s["surah_id"] for s in vc["surahs"]]
    assert vc_ids == sorted(vc_ids), "meta/verse_counts.json surahs must be sorted ascending"
    vc_kufi = {s["surah_id"]: s["totals"]["kufi"] for s in vc["surahs"]}
    assert vc_kufi == base_kufi

    schools = set(vc["schools"])
    for r in narrators["riwayat"]:
        assert r["verse_count_school"] in schools, (
            f"Unknown school '{r['verse_count_school']}' for narrator '{r['id']}'"
        )

    for surah_vc in vc["surahs"]:
        sid = surah_vc["surah_id"]
        if surah_vc["status"] in ("reviewed", "verified"):
            assert surah_vc.get("source", "").strip(), f"Surah {sid} missing source citation"

        if not surah_vc["differences"]:
            assert len(set(surah_vc["totals"].values())) == 1, (
                f"Surah {sid} has differing totals but no differences listed"
            )
            continue

        base_surah = json.loads((base_dir / f"{sid:03d}.json").read_text(encoding="utf-8"))
        loc_meta: dict[str, tuple[str, bool]] = {}
        for ayah in base_surah["ayahs"]:
            last_w = len(ayah["words"])
            for w in ayah["words"]:
                loc_meta[w["loc"]] = (w["uthmani"], w["w"] == last_w)

        for diff in surah_vc["differences"]:
            loc = diff["loc"]
            assert loc.startswith(f"{sid}:"), f"Cross-surah loc {loc} inside surah {sid}"
            assert diff["counted_by"] and diff["omitted_by"], (
                f"Trivial non-differing entry at {loc}"
            )
            assert loc in loc_meta, f"Missing loc {loc} in text/hafs_base/{sid:03d}.json"

            uthmani_token, is_kufi_ayah_end = loc_meta[loc]
            assert _nfc(uthmani_token) in _nfc(diff["phrase"]), (
                f"Phrase '{diff['phrase']}' does not contain base token '{uthmani_token}' at {loc}"
            )
            kufi_counts_it = "kufi" in diff["counted_by"]
            assert kufi_counts_it == is_kufi_ayah_end, (
                f"Kufi boundary violation at {loc}: kufi_counts={kufi_counts_it} "
                f"but is_kufi_ayah_end={is_kufi_ayah_end}"
            )


def test_diffs_quality_and_evidence_policy() -> None:
    diffs_dir = ROOT / "diffs"
    for diff_file in sorted(diffs_dir.glob("*/*.json")):
        doc = json.loads(diff_file.read_text(encoding="utf-8"))
        rel = diff_file.relative_to(ROOT)

        for entry in doc["entries"]:
            op = entry["op"]
            variants = entry["variants"]
            if op == "replace":
                assert _nfc(variants[0]["text"]) != _nfc(entry["base_text"]), (
                    f"[{rel}] No-op replace at {entry['loc']}; use feature_only if text is unchanged"
                )
            elif op == "feature_only":
                has_tags = any(v.get("usul_tags") for v in variants)
                assert has_tags, f"[{rel}] feature_only entry without usul_tags at {entry['loc']}"

            if entry["status"] in ("reviewed", "verified"):
                assert entry["evidence"].get("bayt_text", "").strip(), (
                    f"[{rel}] Reviewed entry missing evidence.bayt_text at {entry['loc']}"
                )
                assert entry.get("reviewer_notes", "").strip(), (
                    f"[{rel}] Reviewed entry missing reviewer_notes at {entry['loc']}"
                )


def test_rendered_mirror_and_school_segmentation() -> None:
    diffs_dir = ROOT / "diffs"
    rendered_dir = ROOT / "rendered"
    base_dir = ROOT / "text" / "hafs_base"

    diff_pairs = {(p.parent.name, p.name) for p in diffs_dir.glob("*/*.json")}
    rendered_pairs = {(p.parent.name, p.name) for p in rendered_dir.glob("*/*.json")}
    assert rendered_pairs == diff_pairs, (
        f"Mismatch between diffs/ and rendered/: "
        f"missing={diff_pairs - rendered_pairs}, orphans={rendered_pairs - diff_pairs}"
    )

    rendered_index = json.loads((rendered_dir / "index.json").read_text(encoding="utf-8"))
    expected_map: dict[str, list[int]] = {}
    for riwaya_id, filename in sorted(rendered_pairs):
        expected_map.setdefault(riwaya_id, []).append(int(filename.removesuffix(".json")))
    assert rendered_index["riwayat"] == expected_map

    # Generic invariants across every rendered file
    for riwaya_id, filename in sorted(rendered_pairs):
        rendered = json.loads((rendered_dir / riwaya_id / filename).read_text(encoding="utf-8"))
        base = json.loads((base_dir / filename).read_text(encoding="utf-8"))
        base_locs = [w["loc"] for a in base["ayahs"] for w in a["words"]]
        assert _extract_rendered_locs(rendered) == base_locs
        assert [a["ayah_number"] for a in rendered["ayahs"]] == list(
            range(1, rendered["ayah_count"] + 1)
        )
        for ayah in rendered["ayahs"]:
            assert [w["w"] for w in ayah["words"]] == list(
                range(1, len(ayah["words"]) + 1)
            )

    # Spot check: Warsh Al-Fatihah (madani_2 -> unnumbered basmalah, Ayah 3 = مَلِكِ, split at 1:7:4)
    warsh = json.loads((rendered_dir / "warsh_azraq" / "001.json").read_text(encoding="utf-8"))
    assert warsh["verse_count_school"] == "madani_2"
    assert warsh["ayah_count"] == 7
    assert warsh["basmalah"] is not None
    assert len(warsh["basmalah"]["words"]) == 4
    assert warsh["ayahs"][0]["kufi_ayahs"] == [2]
    assert warsh["ayahs"][2]["kufi_ayahs"] == [4]
    assert warsh["ayahs"][2]["words"][0]["text"] == "مَلِكِ"
    assert warsh["ayahs"][2]["text_uthmani"].startswith("مَلِكِ ")
    assert warsh["ayahs"][5]["words"][-1]["loc"] == "1:7:4"
    assert warsh["ayahs"][6]["words"][0]["loc"] == "1:7:5"

    # Spot check: Qaloon Al-Fatihah (madani_1 -> meem_jam_silah on Ayah 6 last word & Ayah 7 word 3)
    qaloon = json.loads((rendered_dir / "qaloon" / "001.json").read_text(encoding="utf-8"))
    assert qaloon["verse_count_school"] == "madani_1"
    assert qaloon["basmalah"] is not None
    assert "meem_jam_silah" in qaloon["ayahs"][5]["words"][-1]["usul_tags"]
    assert "meem_jam_silah" in qaloon["ayahs"][6]["words"][2]["usul_tags"]


def test_compile_all_surahs_across_all_schools() -> None:
    base_dir = ROOT / "text" / "hafs_base"
    vc = json.loads((ROOT / "meta" / "verse_counts.json").read_text(encoding="utf-8"))
    schools = vc["schools"]
    vc_by_surah = {s["surah_id"]: s for s in vc["surahs"]}

    # Exhaustive 38 surahs x 6 schools = 228 segmentation checks
    for sid, surah_vc in vc_by_surah.items():
        base_surah = json.loads((base_dir / f"{sid:03d}.json").read_text(encoding="utf-8"))
        base_locs = [w["loc"] for a in base_surah["ayahs"] for w in a["words"]]
        empty_diff = {
            "riwaya_id": "test_riwaya",
            "source_poem": "shatibiyyah",
            "entries": [],
        }

        for school in schools:
            out = compile_surah(base_surah, empty_diff, school, surah_vc)
            assert out["ayah_count"] == surah_vc["totals"][school]
            assert len(out["ayahs"]) == surah_vc["totals"][school]
            assert [a["ayah_number"] for a in out["ayahs"]] == list(
                range(1, out["ayah_count"] + 1)
            )
            assert _extract_rendered_locs(out) == base_locs

            if sid == 1 and school in ("kufi", "makki"):
                assert "basmalah" not in out
                assert out["ayahs"][0]["kufi_ayahs"] == [1]
            elif sid == 1:
                assert "basmalah" in out
                assert out["ayahs"][0]["kufi_ayahs"] == [2]

    # Targeted verification of merge, split, and combined merge+split cases
    qariah = json.loads((base_dir / "101.json").read_text(encoding="utf-8"))
    qariah_shami = compile_surah(
        qariah,
        {"riwaya_id": "test", "source_poem": "shatibiyyah", "entries": []},
        "shami",
        vc_by_surah[101],
    )
    assert qariah_shami["ayah_count"] == 8
    assert qariah_shami["ayahs"][0]["kufi_ayahs"] == [1, 2]
    assert qariah_shami["ayahs"][4]["kufi_ayahs"] == [6, 7]
    assert qariah_shami["ayahs"][5]["kufi_ayahs"] == [8, 9]

    asr = json.loads((base_dir / "103.json").read_text(encoding="utf-8"))
    asr_m2 = compile_surah(
        asr,
        {"riwaya_id": "test", "source_poem": "shatibiyyah", "entries": []},
        "madani_2",
        vc_by_surah[103],
    )
    assert asr_m2["ayah_count"] == 3
    assert asr_m2["ayahs"][0]["kufi_ayahs"] == [1, 2]
    assert asr_m2["ayahs"][1]["kufi_ayahs"] == [3]
    assert asr_m2["ayahs"][1]["words"][-1]["loc"] == "103:3:7"
    assert asr_m2["ayahs"][2]["kufi_ayahs"] == [3]

    naba = json.loads((base_dir / "078.json").read_text(encoding="utf-8"))
    naba_basri = compile_surah(
        naba,
        {"riwaya_id": "test", "source_poem": "shatibiyyah", "entries": []},
        "basri",
        vc_by_surah[78],
    )
    assert naba_basri["ayah_count"] == 41
    assert naba_basri["ayahs"][39]["words"][-1]["loc"] == "78:40:4"
    assert naba_basri["ayahs"][40]["words"][0]["loc"] == "78:40:5"


def test_exported_schemas_match_pydantic_models() -> None:
    schemas_dir = ROOT / "schemas"
    expected = {
        "narrators.schema.json": NarratorsFile,
        "base_surah.schema.json": BaseSurahFile,
        "base_index.schema.json": BaseIndexFile,
        "verse_counts.schema.json": VerseCountsFile,
        "riwaya_diff.schema.json": RiwayaSurahDiffFile,
        "rendered_surah.schema.json": RenderedSurahFile,
    }
    for filename, model in expected.items():
        path = schemas_dir / filename
        assert path.exists(), f"Missing exported schema: schemas/{filename}"
        actual = json.loads(path.read_text(encoding="utf-8"))
        assert actual == model.model_json_schema(), (
            f"schemas/{filename} is out of sync with Pydantic model; re-run export_schemas()"
        )


def test_compile_surah_operations_unit() -> None:
    dummy_base = {
        "surah_id": 108,
        "name_ar": "تجريبية",
        "ayahs": [
            {
                "ayah_kufi": 1,
                "words": [
                    {"w": 1, "loc": "108:1:1", "uthmani": "أ", "imlaei": "ا"},
                    {"w": 2, "loc": "108:1:2", "uthmani": "ب", "imlaei": "ب"},
                    {"w": 3, "loc": "108:1:3", "uthmani": "ج", "imlaei": "ج"},
                    {"w": 4, "loc": "108:1:4", "uthmani": "د", "imlaei": "د"},
                ],
            }
        ],
    }
    dummy_diff = {
        "riwaya_id": "test_riwaya",
        "source_poem": "shatibiyyah",
        "entries": [
            {
                "loc": "108:1:1",
                "op": "replace",
                "category": "farsh",
                "status": "reviewed",
                "variants": [{"text": "أَ", "condition": "always", "usul_tags": []}],
            },
            {
                "loc": "108:1:2",
                "op": "delete",
                "category": "farsh",
                "status": "reviewed",
                "variants": [{"text": "ب", "condition": "always", "usul_tags": []}],
            },
            {
                "loc": "108:1:3",
                "op": "insert",
                "category": "farsh",
                "status": "reviewed",
                "variants": [{"text": "ج2", "condition": "always", "usul_tags": []}],
            },
            {
                "loc": "108:1:4",
                "op": "feature_only",
                "category": "usul",
                "status": "draft",
                "variants": [{"text": "د", "condition": "always", "usul_tags": ["imalah"]}],
            },
        ],
    }
    dummy_vc = {
        "surah_id": 108,
        "totals": {"kufi": 1},
        "differences": [],
    }
    out = compile_surah(dummy_base, dummy_diff, "kufi", dummy_vc)
    ayah = out["ayahs"][0]
    assert ayah["ayah_number"] == 1
    assert ayah["kufi_ayahs"] == [1]
    assert ayah["text_uthmani"] == "أَ ج ج2 د"
    assert ayah["words"][0]["text"] == "أَ"
    assert ayah["words"][1]["deleted"] is True
    assert ayah["words"][2]["inserted_after"] == ["ج2"]
    assert ayah["words"][3]["usul_tags"] == ["imalah"]


def test_narrators_registry_complete() -> None:
    data = json.loads((ROOT / "meta" / "narrators.json").read_text(encoding="utf-8"))
    riwayat = data["riwayat"]

    assert len(riwayat) == 20
    assert sum(1 for r in riwayat if r["source_poem"] == "shatibiyyah") == 14
    assert sum(1 for r in riwayat if r["source_poem"] == "durrah") == 6

    ids = [r["id"] for r in riwayat]
    assert len(set(ids)) == 20
    assert all(re.fullmatch(r"[a-z0-9_]+", rid) for rid in ids)

    qari_counts = Counter(r["qari_id"] for r in riwayat)
    assert len(qari_counts) == 10
    assert all(count == 2 for count in qari_counts.values())
