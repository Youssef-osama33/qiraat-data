import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts.validate import validate_all


def test_all_data_passes_validation() -> None:
    errors = validate_all()
    assert errors == [], f"Validation errors found:\n" + "\n".join(errors)


def test_fatihah_word_and_ayah_counts() -> None:
    base = json.loads((ROOT / "text" / "hafs_base.json").read_text(encoding="utf-8"))
    fatihah = next(s for s in base["surahs"] if s["surah_id"] == 1)
    assert len(fatihah["ayahs"]) == 7
    total_words = sum(len(a["words"]) for a in fatihah["ayahs"])
    assert total_words == 29


def test_warsh_fatihah_malik_diff() -> None:
    warsh = json.loads(
        (ROOT / "diffs" / "warsh_azraq.json").read_text(encoding="utf-8")
    )
    entry = next(e for e in warsh["entries"] if e["loc"] == "1:4:1")
    assert entry["op"] == "replace"
    assert entry["variants"][0]["text"] == "مَلِكِ"
