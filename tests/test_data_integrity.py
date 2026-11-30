from collections import Counter


def test_narrators_registry_complete() -> None:
    data = json.loads((ROOT / "meta" / "narrators.json").read_text(encoding="utf-8"))
    riwayat = data["riwayat"]

    assert len(riwayat) == 20
    assert sum(1 for r in riwayat if r["source_poem"] == "shatibiyyah") == 14
    assert sum(1 for r in riwayat if r["source_poem"] == "durrah") == 6

    qari_counts = Counter(r["qari_id"] for r in riwayat)
    assert len(qari_counts) == 10
    assert all(count == 2 for count in qari_counts.values())
