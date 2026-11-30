from collections import Counter
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts.validate import validate_all


def test_all_data_passes_validation() -> None:
    errors = validate_all()
    assert errors == [], "Validation errors found:\n" + "\n".join(errors)


def test_hafs_base_covers_fatihah_and_juz_amma() -> None:
    index = json.loads(
        (ROOT / "text" / "hafs_base" / "index.json").read_text(encoding="utf-8")
    )
    assert index["surah_count"] == 38
    assert index["total_ayahs"] == 571
    surah_ids = [s["surah_id"] for s in index["surahs"]]
    assert surah_ids == [1, *range(78, 115)]


def test_fatihah_word_and_ayah_counts() -> None:
    fatihah = json.loads(
        (ROOT / "text" / "hafs_base" / "001.json").read_text(encoding="utf-8")
    )
    assert len(fatihah["ayahs"]) == 7
    total_words = sum(len(a["words"]) for a in fatihah["ayahs"])
    assert total_words == 29


def test_rendered_warsh_and_qaloon_fatihah() -> None:
    warsh = json.loads(
        (ROOT / "rendered" / "warsh_azraq" / "001.json").read_text(encoding="utf-8")
    )
    ayah4 = next(a for a in warsh["ayahs"] if a["ayah_kufi"] == 4)
    assert ayah4["words"][0]["text"] == "مَلِكِ"
    assert ayah4["text_uthmani"].startswith("مَلِكِ ")

    qaloon = json.loads(
        (ROOT / "rendered" / "qaloon" / "001.json").read_text(encoding="utf-8")
    )
    ayah7 = next(a for a in qaloon["ayahs"] if a["ayah_kufi"] == 7)
    assert "meem_jam_silah" in ayah7["words"][3]["usul_tags"]


def test_narrators_registry_complete() -> None:
    data = json.loads((ROOT / "meta" / "narrators.json").read_text(encoding="utf-8"))
    riwayat = data["riwayat"]

    assert len(riwayat) == 20
    assert sum(1 for r in riwayat if r["source_poem"] == "shatibiyyah") == 14
    assert sum(1 for r in riwayat if r["source_poem"] == "durrah") == 6

    qari_counts = Counter(r["qari_id"] for r in riwayat)
    assert len(qari_counts) == 10
    assert all(count == 2 for count in qari_counts.values())
