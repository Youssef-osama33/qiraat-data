from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Literal, Optional

from pydantic import BaseModel, Field, ValidationError

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.compile_riwayat import compile_surah

LOC_PATTERN = re.compile(r"^\d+:\d+:\d+$")
SURAH_FILE_PATTERN = re.compile(r"^\d{3}\.json$")

FORBIDDEN_CHARS: dict[str, str] = {
    "\u200b": "ZERO WIDTH SPACE (U+200B)",
    "\ufeff": "BYTE ORDER MARK / BOM (U+FEFF)",
    "\u200e": "LEFT-TO-RIGHT MARK (U+200E)",
    "\u200f": "RIGHT-TO-LEFT MARK (U+200F)",
    "\u00a0": "NO-BREAK SPACE (U+00A0)",
}

SchoolLiteral = Literal["kufi", "madani_1", "madani_2", "makki", "basri", "shami"]


# ---------------- Pydantic Models ---------------- #


class RiwayaMeta(BaseModel):
    id: str = Field(min_length=2)
    qari_id: str = Field(min_length=2)
    qari_ar: str = Field(min_length=2)
    rawi_ar: str = Field(min_length=2)
    source_poem: Literal["shatibiyyah", "durrah"]
    verse_count_school: SchoolLiteral
    usul_profile: dict[str, list[str | int]]


class NarratorsFile(BaseModel):
    schema_version: str
    riwayat: list[RiwayaMeta]


class WordEntry(BaseModel):
    w: int = Field(ge=1)
    loc: str
    uthmani: str = Field(min_length=1)
    imlaei: str = Field(min_length=1)


class AyahBase(BaseModel):
    ayah_kufi: int = Field(ge=1)
    words: list[WordEntry]


class BaseSurahFile(BaseModel):
    schema_version: str
    source: str
    surah_id: int = Field(ge=1, le=114)
    name_ar: str
    ayahs: list[AyahBase]


class BaseIndexEntry(BaseModel):
    surah_id: int = Field(ge=1, le=114)
    name_ar: str
    file: str
    ayah_count: int = Field(ge=1)
    word_count: int = Field(ge=1)
    sha256: str = Field(min_length=64, max_length=64)


class BaseIndexFile(BaseModel):
    schema_version: str
    source: str
    scope: list[str]
    surah_count: int = Field(ge=1)
    total_ayahs: int = Field(ge=1)
    total_words: int = Field(ge=1)
    surahs: list[BaseIndexEntry]


class VerseCountDiff(BaseModel):
    loc: str
    phrase: str
    counted_by: list[str]
    omitted_by: list[str]


class SurahVerseCount(BaseModel):
    surah_id: int = Field(ge=1, le=114)
    totals: dict[str, int]
    differences: list[VerseCountDiff]
    status: Literal["draft", "reviewed", "verified"] = "draft"
    source: str = ""


class VerseCountsFile(BaseModel):
    schema_version: str
    schools: list[str]
    surahs: list[SurahVerseCount]


class DiffVariant(BaseModel):
    text: str = Field(min_length=1)
    condition: str = "always"
    usul_tags: list[str] = Field(default_factory=list)


class Evidence(BaseModel):
    poem: Literal["shatibiyyah", "durrah"]
    bayt_number: Optional[int] = None
    bayt_text: str = ""


class DiffEntry(BaseModel):
    loc: str
    op: Literal["replace", "insert", "delete", "feature_only"]
    category: Literal["farsh", "usul"]
    base_text: str = Field(min_length=1)
    variants: list[DiffVariant] = Field(min_length=1)
    evidence: Evidence
    status: Literal["draft", "reviewed", "verified"]
    reviewer_notes: str = ""


class RiwayaSurahDiffFile(BaseModel):
    schema_version: str
    riwaya_id: str
    surah_id: int = Field(ge=1, le=114)
    source_poem: Literal["shatibiyyah", "durrah"]
    entries: list[DiffEntry]


class RenderedVariantMeta(BaseModel):
    category: Literal["farsh", "usul"]
    op: Literal["replace", "insert", "delete", "feature_only"]
    text: str = Field(min_length=1)
    condition: str = "always"
    usul_tags: list[str] = Field(default_factory=list)
    status: Literal["draft", "reviewed", "verified"]


class RenderedWord(BaseModel):
    w: int = Field(ge=1)
    loc: str
    text: str = Field(min_length=1)
    imlaei_base: str = Field(min_length=1)
    diff_applied: bool
    deleted: Optional[bool] = None
    inserted_after: Optional[list[str]] = None
    usul_tags: Optional[list[str]] = None
    variants: Optional[list[RenderedVariantMeta]] = None


class RenderedBasmalah(BaseModel):
    ayah_kufi: int = Field(ge=1)
    text_uthmani: str = Field(min_length=1)
    words: list[RenderedWord]


class RenderedAyah(BaseModel):
    ayah_number: int = Field(ge=1)
    kufi_ayahs: list[int] = Field(min_length=1)
    text_uthmani: str = Field(min_length=1)
    words: list[RenderedWord]


class RenderedSurahFile(BaseModel):
    schema_version: str
    riwaya_id: str
    source_poem: Literal["shatibiyyah", "durrah"]
    verse_count_school: SchoolLiteral
    surah_id: int = Field(ge=1, le=114)
    name_ar: str
    ayah_count: int = Field(ge=1)
    basmalah: Optional[RenderedBasmalah] = None
    ayahs: list[RenderedAyah]


# ---------------- Validation Helpers ---------------- #


def check_forbidden_unicode(path: Path, raw_text: str, errors: list[str]) -> None:
    for ch, name in FORBIDDEN_CHARS.items():
        if ch in raw_text:
            errors.append(f"[{path.relative_to(ROOT)}] Contains forbidden char: {name}")


def load_json_with_raw(
    path: Path, errors: list[str]
) -> tuple[Optional[dict], Optional[str]]:
    if not path.exists():
        errors.append(f"Missing required file: {path.relative_to(ROOT)}")
        return None, None
    raw = path.read_text(encoding="utf-8")
    check_forbidden_unicode(path, raw, errors)
    try:
        return json.loads(raw), raw
    except json.JSONDecodeError as exc:
        errors.append(f"[{path.relative_to(ROOT)}] Invalid JSON: {exc}")
        return None, raw


def load_json(path: Path, errors: list[str]) -> Optional[dict]:
    data, _ = load_json_with_raw(path, errors)
    return data


def validate_all() -> list[str]:
    errors: list[str] = []

    # 1. Validate meta/narrators.json
    narrators_path = ROOT / "meta" / "narrators.json"
    narrators_raw = load_json(narrators_path, errors)
    riwayat_map: dict[str, RiwayaMeta] = {}
    if narrators_raw is not None:
        try:
            narrators = NarratorsFile.model_validate(narrators_raw)
            for r in narrators.riwayat:
                if r.id in riwayat_map:
                    errors.append(f"[meta/narrators.json] Duplicate riwaya id: {r.id}")
                riwayat_map[r.id] = r
        except ValidationError as exc:
            errors.append(f"[meta/narrators.json] Schema error:\n{exc}")

    # 2. Validate text/hafs_base/ (per-surah files + index.json)
    base_dir = ROOT / "text" / "hafs_base"
    word_map: dict[str, str] = {}
    base_surahs_raw: dict[int, dict] = {}
    base_digests: dict[int, str] = {}

    if not base_dir.exists():
        errors.append("Missing directory: text/hafs_base/ (run scripts/build_base.py)")
    else:
        surah_files = sorted(
            p for p in base_dir.glob("*.json") if p.name != "index.json"
        )
        if not surah_files:
            errors.append("[text/hafs_base/] No surah JSON files found")

        for surah_file in surah_files:
            rel = surah_file.relative_to(ROOT)
            if not SURAH_FILE_PATTERN.match(surah_file.name):
                errors.append(
                    f"[{rel}] Invalid surah filename; expected 3-digit format like 001.json"
                )
                continue

            surah_raw, raw_text = load_json_with_raw(surah_file, errors)
            if surah_raw is None or raw_text is None:
                continue

            try:
                surah = BaseSurahFile.model_validate(surah_raw)
            except ValidationError as exc:
                errors.append(f"[{rel}] Schema error:\n{exc}")
                continue

            expected_filename = f"{surah.surah_id:03d}.json"
            if surah_file.name != expected_filename:
                errors.append(
                    f"[{rel}] Filename must match surah_id ({expected_filename})"
                )
            if surah.surah_id in base_surahs_raw:
                errors.append(f"[{rel}] Duplicate surah_id: {surah.surah_id}")

            base_surahs_raw[surah.surah_id] = surah_raw
            base_digests[surah.surah_id] = hashlib.sha256(
                raw_text.encode("utf-8")
            ).hexdigest()

            for ayah in surah.ayahs:
                for idx, word in enumerate(ayah.words, start=1):
                    expected_loc = f"{surah.surah_id}:{ayah.ayah_kufi}:{idx}"
                    if word.w != idx:
                        errors.append(
                            f"[{rel}] Word index mismatch at {word.loc}: expected w={idx}, got {word.w}"
                        )
                    if word.loc != expected_loc:
                        errors.append(
                            f"[{rel}] Loc mismatch: expected {expected_loc}, got {word.loc}"
                        )
                    if word.loc in word_map:
                        errors.append(f"[{rel}] Duplicate loc: {word.loc}")
                    word_map[word.loc] = word.uthmani

        index_raw = load_json(base_dir / "index.json", errors)
        if index_raw is not None:
            try:
                index_doc = BaseIndexFile.model_validate(index_raw)
                if index_doc.surah_count != len(index_doc.surahs):
                    errors.append(
                        "[text/hafs_base/index.json] surah_count does not match surahs list length"
                    )
                indexed_ids = {s.surah_id for s in index_doc.surahs}
                if indexed_ids != set(base_surahs_raw.keys()):
                    errors.append(
                        "[text/hafs_base/index.json] Indexed surahs do not match files in text/hafs_base/"
                    )
                for entry in index_doc.surahs:
                    if entry.surah_id in base_digests:
                        actual_digest = base_digests[entry.surah_id]
                        if entry.sha256 != actual_digest:
                            errors.append(
                                f"[text/hafs_base/index.json] SHA-256 mismatch for {entry.file}"
                            )
            except ValidationError as exc:
                errors.append(f"[text/hafs_base/index.json] Schema error:\n{exc}")

    # 3. Validate meta/verse_counts.json
    vc_path = ROOT / "meta" / "verse_counts.json"
    vc_raw = load_json(vc_path, errors)
    vc_map: dict[int, dict] = {}
    if vc_raw is not None:
        try:
            vc = VerseCountsFile.model_validate(vc_raw)
            schools_set = set(vc.schools)
            seen_vc_surahs: set[int] = set()

            for surah_vc in vc.surahs:
                if surah_vc.surah_id in seen_vc_surahs:
                    errors.append(
                        f"[meta/verse_counts.json] Duplicate surah_id: {surah_vc.surah_id}"
                    )
                seen_vc_surahs.add(surah_vc.surah_id)
                vc_map[surah_vc.surah_id] = surah_vc.model_dump()

                if surah_vc.status == "verified" and not surah_vc.source.strip():
                    errors.append(
                        f"[meta/verse_counts.json] Surah {surah_vc.surah_id} is 'verified' but missing 'source'"
                    )

                totals_valid = set(surah_vc.totals.keys()) == schools_set
                if not totals_valid:
                    errors.append(
                        f"[meta/verse_counts.json] Surah {surah_vc.surah_id} totals keys do not match schools list"
                    )

                seen_diff_locs: set[str] = set()
                diffs_valid = True
                for diff in surah_vc.differences:
                    if not LOC_PATTERN.match(diff.loc):
                        errors.append(
                            f"[meta/verse_counts.json] Invalid loc format: {diff.loc}"
                        )
                        diffs_valid = False
                    elif (
                        surah_vc.surah_id in base_surahs_raw
                        and diff.loc not in word_map
                    ):
                        errors.append(
                            f"[meta/verse_counts.json] Loc {diff.loc} not found in text/hafs_base/{surah_vc.surah_id:03d}.json"
                        )

                    if diff.loc in seen_diff_locs:
                        errors.append(
                            f"[meta/verse_counts.json] Duplicate diff loc {diff.loc} in surah {surah_vc.surah_id}"
                        )
                        diffs_valid = False
                    seen_diff_locs.add(diff.loc)

                    counted = set(diff.counted_by)
                    omitted = set(diff.omitted_by)
                    if counted & omitted:
                        errors.append(
                            f"[meta/verse_counts.json] Overlap between counted_by and omitted_by at {diff.loc}"
                        )
                        diffs_valid = False
                    if (counted | omitted) != schools_set:
                        errors.append(
                            f"[meta/verse_counts.json] Schools mismatch at {diff.loc}"
                        )
                        diffs_valid = False

                if totals_valid and diffs_valid and "kufi" in surah_vc.totals:
                    kufi_total = surah_vc.totals["kufi"]
                    for school in sorted(schools_set):
                        added = sum(
                            1
                            for d in surah_vc.differences
                            if school in d.counted_by and "kufi" in d.omitted_by
                        )
                        removed = sum(
                            1
                            for d in surah_vc.differences
                            if "kufi" in d.counted_by and school in d.omitted_by
                        )
                        expected_total = kufi_total + added - removed
                        if surah_vc.totals[school] != expected_total:
                            errors.append(
                                f"[meta/verse_counts.json] Surah {surah_vc.surah_id} math mismatch for '{school}': "
                                f"totals has {surah_vc.totals[school]}, expected {expected_total} "
                                f"(kufi={kufi_total} +{added} -{removed})"
                            )
        except ValidationError as exc:
            errors.append(f"[meta/verse_counts.json] Schema error:\n{exc}")

    # 4. Validate diffs/{riwaya_id}/{surah:03d}.json and verify rendered/ sync
    diffs_dir = ROOT / "diffs"
    rendered_dir = ROOT / "rendered"
    if not diffs_dir.exists():
        errors.append("Missing directory: diffs/")
    else:
        for stray in sorted(diffs_dir.glob("*.json")):
            errors.append(
                f"[{stray.relative_to(ROOT)}] Legacy flat diff file found; move to diffs/{{riwaya_id}}/{{surah:03d}}.json"
            )

        for riwaya_dir in sorted(p for p in diffs_dir.iterdir() if p.is_dir()):
            riwaya_id = riwaya_dir.name
            if riwayat_map and riwaya_id not in riwayat_map:
                errors.append(
                    f"[diffs/{riwaya_id}/] Directory name is not registered in meta/narrators.json"
                )

            for diff_file in sorted(riwaya_dir.glob("*.json")):
                rel = diff_file.relative_to(ROOT)
                if not SURAH_FILE_PATTERN.match(diff_file.name):
                    errors.append(
                        f"[{rel}] Invalid diff filename; expected 3-digit format like 001.json"
                    )
                    continue

                diff_raw = load_json(diff_file, errors)
                if diff_raw is None:
                    continue

                try:
                    diff_doc = RiwayaSurahDiffFile.model_validate(diff_raw)
                except ValidationError as exc:
                    errors.append(f"[{rel}] Schema error:\n{exc}")
                    continue

                if diff_doc.riwaya_id != riwaya_id:
                    errors.append(
                        f"[{rel}] riwaya_id '{diff_doc.riwaya_id}' must match folder '{riwaya_id}'"
                    )
                expected_name = f"{diff_doc.surah_id:03d}.json"
                if diff_file.name != expected_name:
                    errors.append(
                        f"[{rel}] surah_id {diff_doc.surah_id} must match filename '{expected_name}'"
                    )
                if riwaya_id in riwayat_map:
                    expected_poem = riwayat_map[riwaya_id].source_poem
                    if diff_doc.source_poem != expected_poem:
                        errors.append(
                            f"[{rel}] source_poem '{diff_doc.source_poem}' does not match narrators.json ('{expected_poem}')"
                        )

                seen_keys: set[tuple[str, str]] = set()
                surah_prefix = f"{diff_doc.surah_id}:"
                for entry in diff_doc.entries:
                    if not LOC_PATTERN.match(entry.loc):
                        errors.append(f"[{rel}] Invalid loc format: {entry.loc}")
                        continue
                    if not entry.loc.startswith(surah_prefix):
                        errors.append(
                            f"[{rel}] loc '{entry.loc}' does not belong to surah {diff_doc.surah_id}"
                        )

                    key = (entry.loc, entry.category)
                    if key in seen_keys:
                        errors.append(
                            f"[{rel}] Duplicate entry for loc={entry.loc}, category={entry.category}"
                        )
                    seen_keys.add(key)

                    if entry.loc not in word_map:
                        errors.append(
                            f"[{rel}] loc '{entry.loc}' does not exist in text/hafs_base/{expected_name}"
                        )
                    elif word_map[entry.loc] != entry.base_text:
                        errors.append(
                            f"[{rel}] base_text mismatch at {entry.loc}: "
                            f"expected '{word_map[entry.loc]}', got '{entry.base_text}'"
                        )

                # Verify compiled rendered/{riwaya_id}/{surah:03d}.json exists and matches
                if diff_doc.surah_id in base_surahs_raw and riwaya_id in riwayat_map:
                    if diff_doc.surah_id not in vc_map:
                        errors.append(
                            f"[{rel}] Missing surah {diff_doc.surah_id} in meta/verse_counts.json"
                        )
                        continue

                    rendered_file = rendered_dir / riwaya_id / expected_name
                    rendered_raw = load_json(rendered_file, errors)
                    if rendered_raw is not None:
                        r_rel = rendered_file.relative_to(ROOT)
                        try:
                            RenderedSurahFile.model_validate(rendered_raw)
                        except ValidationError as exc:
                            errors.append(f"[{r_rel}] Schema error:\n{exc}")
                        else:
                            school = riwayat_map[riwaya_id].verse_count_school
                            expected_rendered = compile_surah(
                                base_surahs_raw[diff_doc.surah_id],
                                diff_raw,
                                school,
                                vc_map[diff_doc.surah_id],
                            )
                            if rendered_raw != expected_rendered:
                                errors.append(
                                    f"[{r_rel}] Out of sync with text/hafs_base + diffs + verse_counts; "
                                    f"run scripts/compile_riwayat.py"
                                )

    return errors


def export_schemas() -> None:
    schemas_dir = ROOT / "schemas"
    schemas_dir.mkdir(exist_ok=True)
    mapping = {
        "narrators.schema.json": NarratorsFile,
        "base_surah.schema.json": BaseSurahFile,
        "base_index.schema.json": BaseIndexFile,
        "verse_counts.schema.json": VerseCountsFile,
        "riwaya_diff.schema.json": RiwayaSurahDiffFile,
        "rendered_surah.schema.json": RenderedSurahFile,
    }
    for filename, model in mapping.items():
        target = schemas_dir / filename
        target.write_text(
            json.dumps(model.model_json_schema(), ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    print("Exported JSON schemas to schemas/")


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    if "--export-schemas" in sys.argv:
        export_schemas()

    errors = validate_all()
    if errors:
        print(f"VALIDATION FAILED ({len(errors)} error(s)):")
        for err in errors:
            print(f"  - {err}")
        return 1

    print("ALL QIRAAT DATA CHECKS PASSED.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
