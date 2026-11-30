from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Literal, Optional

from pydantic import BaseModel, Field, ValidationError

ROOT = Path(__file__).resolve().parent.parent
LOC_PATTERN = re.compile(r"^\d+:\d+:\d+$")

# حروف خفية تتسرب من النسخ واللصق وتكسر العرض والمقارنة
FORBIDDEN_CHARS: dict[str, str] = {
    "\u200b": "ZERO WIDTH SPACE (U+200B)",
    "\ufeff": "BYTE ORDER MARK / BOM (U+FEFF)",
    "\u200e": "LEFT-TO-RIGHT MARK (U+200E)",
    "\u200f": "RIGHT-TO-LEFT MARK (U+200F)",
    "\u00a0": "NO-BREAK SPACE (U+00A0)",
}


# ---------------- Pydantic Models ---------------- #


class RiwayaMeta(BaseModel):
    id: str = Field(min_length=2)
    qari_id: str = Field(min_length=2)
    qari_ar: str = Field(min_length=2)
    rawi_ar: str = Field(min_length=2)
    source_poem: Literal["shatibiyyah", "durrah"]
    verse_count_school: Literal[
        "kufi", "madani_1", "madani_2", "makki", "basri", "shami"
    ]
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


class SurahBase(BaseModel):
    surah_id: int = Field(ge=1, le=114)
    name_ar: str
    ayahs: list[AyahBase]


class BaseTextFile(BaseModel):
    schema_version: str
    source: str
    scope: list[str]
    surahs: list[SurahBase]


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


class RiwayaDiffFile(BaseModel):
    schema_version: str
    riwaya_id: str
    source_poem: Literal["shatibiyyah", "durrah"]
    entries: list[DiffEntry]


# ---------------- Validation Helpers ---------------- #


def check_forbidden_unicode(path: Path, raw_text: str, errors: list[str]) -> None:
    for ch, name in FORBIDDEN_CHARS.items():
        if ch in raw_text:
            errors.append(f"[{path.relative_to(ROOT)}] Contains forbidden char: {name}")


def load_json(path: Path, errors: list[str]) -> Optional[dict]:
    if not path.exists():
        errors.append(f"Missing required file: {path.relative_to(ROOT)}")
        return None
    raw = path.read_text(encoding="utf-8")
    check_forbidden_unicode(path, raw, errors)
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        errors.append(f"[{path.relative_to(ROOT)}] Invalid JSON: {exc}")
        return None


def validate_all() -> list[str]:
    errors: list[str] = []

    # 1. Validate narrators.json
    narrators_path = ROOT / "meta" / "narrators.json"
    narrators_raw = load_json(narrators_path, errors)
    valid_riwayat: set[str] = set()
    if narrators_raw is not None:
        try:
            narrators = NarratorsFile.model_validate(narrators_raw)
            for r in narrators.riwayat:
                if r.id in valid_riwayat:
                    errors.append(f"[meta/narrators.json] Duplicate riwaya id: {r.id}")
                valid_riwayat.add(r.id)
        except ValidationError as exc:
            errors.append(f"[meta/narrators.json] Schema error:\n{exc}")

    # 2. Validate hafs_base.json & build word coordinate index
    base_path = ROOT / "text" / "hafs_base.json"
    base_raw = load_json(base_path, errors)
    word_map: dict[str, str] = {}
    loaded_surahs: set[int] = set()
    if base_raw is not None:
        try:
            base = BaseTextFile.model_validate(base_raw)
            for surah in base.surahs:
                if surah.surah_id in loaded_surahs:
                    errors.append(
                        f"[text/hafs_base.json] Duplicate surah_id: {surah.surah_id}"
                    )
                loaded_surahs.add(surah.surah_id)
                for ayah in surah.ayahs:
                    for idx, word in enumerate(ayah.words, start=1):
                        expected_loc = f"{surah.surah_id}:{ayah.ayah_kufi}:{idx}"
                        if word.w != idx:
                            errors.append(
                                f"[text/hafs_base.json] Word index mismatch at {word.loc}: expected w={idx}, got {word.w}"
                            )
                        if word.loc != expected_loc:
                            errors.append(
                                f"[text/hafs_base.json] Loc mismatch: expected {expected_loc}, got {word.loc}"
                            )
                        if word.loc in word_map:
                            errors.append(
                                f"[text/hafs_base.json] Duplicate loc: {word.loc}"
                            )
                        word_map[word.loc] = word.uthmani
        except ValidationError as exc:
            errors.append(f"[text/hafs_base.json] Schema error:\n{exc}")

    # 3. Validate verse_counts.json
    vc_path = ROOT / "meta" / "verse_counts.json"
    vc_raw = load_json(vc_path, errors)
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
                    elif surah_vc.surah_id in loaded_surahs and diff.loc not in word_map:
                        errors.append(
                            f"[meta/verse_counts.json] Loc {diff.loc} not found in hafs_base.json"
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

                # Mathematical reconciliation against Kufi baseline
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

    # 4. Validate all diffs/*.json files
    diffs_dir = ROOT / "diffs"
    if not diffs_dir.exists():
        errors.append("Missing directory: diffs/")
    else:
        for diff_file in sorted(diffs_dir.glob("*.json")):
            diff_raw = load_json(diff_file, errors)
            if diff_raw is None:
                continue
            rel = diff_file.relative_to(ROOT)
            try:
                diff_doc = RiwayaDiffFile.model_validate(diff_raw)
            except ValidationError as exc:
                errors.append(f"[{rel}] Schema error:\n{exc}")
                continue

            if diff_doc.riwaya_id != diff_file.stem:
                errors.append(
                    f"[{rel}] riwaya_id '{diff_doc.riwaya_id}' must match filename '{diff_file.stem}'"
                )
            if valid_riwayat and diff_doc.riwaya_id not in valid_riwayat:
                errors.append(
                    f"[{rel}] riwaya_id '{diff_doc.riwaya_id}' is not registered in meta/narrators.json"
                )

            seen_keys: set[tuple[str, str]] = set()
            for entry in diff_doc.entries:
                if not LOC_PATTERN.match(entry.loc):
                    errors.append(f"[{rel}] Invalid loc format: {entry.loc}")
                    continue

                key = (entry.loc, entry.category)
                if key in seen_keys:
                    errors.append(
                        f"[{rel}] Duplicate entry for loc={entry.loc}, category={entry.category}"
                    )
                seen_keys.add(key)

                if entry.loc not in word_map:
                    errors.append(
                        f"[{rel}] loc '{entry.loc}' does not exist in text/hafs_base.json"
                    )
                elif word_map[entry.loc] != entry.base_text:
                    errors.append(
                        f"[{rel}] base_text mismatch at {entry.loc}: "
                        f"expected '{word_map[entry.loc]}', got '{entry.base_text}'"
                    )

    return errors


def export_schemas() -> None:
    schemas_dir = ROOT / "schemas"
    schemas_dir.mkdir(exist_ok=True)
    mapping = {
        "narrators.schema.json": NarratorsFile,
        "base_text.schema.json": BaseTextFile,
        "verse_counts.schema.json": VerseCountsFile,
        "riwaya_diff.schema.json": RiwayaDiffFile,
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
