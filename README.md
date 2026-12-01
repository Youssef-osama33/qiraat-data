# qiraat-data

An open, schema-validated, diff-based dataset for the **Ten Canonical Qira'at (القراءات العشر الصغرى — 20 Riwayat)** via *Ash-Shatibiyyah* and *Ad-Durrah*, built on a word-tokenized Hafs Uthmani base text with authentic **six-school verse-counting segmentation (عدّ الآي)**.

> **Current Release (`v0.3.0-alpha`):** Full **20 / 20 riwayat** coverage across **38 surahs** — Al-Fatihah (`001`) and the entirety of Juz Amma (`078–114`).

---

## Coverage Summary (`v0.3.0-alpha`)

| Metric | Value |
| :--- | :--- |
| **Target Surahs** | **38** (`001` Al-Fatihah + `078–114` Juz Amma) |
| **Canonical Riwayat** | **20 / 20** (`hafs_base` + 19 compiled riwayat) |
| **Diff Files (`diffs/`)** | **722** JSON files (`19 riwayat × 38 surahs`) |
| **Compiled Files (`rendered/`)** | **722** JSON files (`19 riwayat × 38 surahs`) |
| **Total Surah JSONs** | **760** files (including `text/hafs_base/`) |
| **Verse-Counting Schools** | **6** (`kufi`, `basri`, `makki`, `madani_1`, `madani_2`, `shami`) |
| **Automated Integrity Suite** | **10 / 10** `pytest` & Pydantic schema checks passing |

---

## Supported Riwayat (20 / 20)

| # | Imam | Riwaya ID | Source Poem | Verse-Counting School | Status (`001`, `078–114`) |
| :-: | :--- | :--- | :--- | :--- | :--- |
| 1 | Asim | `hafs` (base) | Shatibiyyah | `kufi` | Base text |
| 2 | Asim | `shubah` | Shatibiyyah | `kufi` | Covered |
| 3 | Nafi' | `qaloon` | Shatibiyyah | `madani_1` | Covered |
| 4 | Nafi' | `warsh_azraq` | Shatibiyyah | `madani_2` | Covered |
| 5 | Ibn Kathir | `bazzi` | Shatibiyyah | `makki` | Covered |
| 6 | Ibn Kathir | `qunbul` | Shatibiyyah | `makki` | Covered |
| 7 | Abu Amr | `duri_abu_amr` | Shatibiyyah | `basri` | Covered |
| 8 | Abu Amr | `susi` | Shatibiyyah | `basri` | Covered |
| 9 | Ibn Amir | `hisham` | Shatibiyyah | `shami` | Covered (`draft`) |
| 10 | Ibn Amir | `ibn_dhakwan` | Shatibiyyah | `shami` | Covered (`draft`) |
| 11 | Hamzah | `khalaf_hamzah` | Shatibiyyah | `kufi` | Covered (`draft`) |
| 12 | Hamzah | `khallad` | Shatibiyyah | `kufi` | Covered (`draft`) |
| 13 | Al-Kisa'i | `abu_harith` | Shatibiyyah | `kufi` | Covered (`draft`) |
| 14 | Al-Kisa'i | `duri_kisai` | Shatibiyyah | `kufi` | Covered (`draft`) |
| 15 | Abu Ja'far | `ibn_wardan` | Durrah | `madani_2` | Covered (`draft`) |
| 16 | Abu Ja'far | `ibn_jammaz` | Durrah | `madani_2` | Covered (`draft`) |
| 17 | Ya'qub | `ruways` | Durrah | `basri` | Covered (`draft`) |
| 18 | Ya'qub | `rawh` | Durrah | `basri` | Covered (`draft`) |
| 19 | Khalaf al-Ashir | `ishaq` | Durrah | `kufi` | Covered (`draft`) |
| 20 | Khalaf al-Ashir | `idris` | Durrah | `kufi` | Covered (`draft`) |

---

## Repository Structure

```text
qiraat-data/
├── text/hafs_base/          # Word-tokenized Hafs Uthmani base text (001, 078-114)
├── diffs/<riwaya_id>/       # Word-level farsh & usul diffs relative to hafs_base
├── rendered/<riwaya_id>/    # Pre-compiled surahs with school-accurate ayah boundaries
├── meta/                    # Narrator registry & 6-school verse-counting metadata
├── schemas/                 # Exported JSON Schemas synced with Pydantic models
├── scripts/
│   ├── build_base.py                # Builds word-tokenized hafs_base JSONs
│   ├── extract_quranpedia_diffs.py  # Extracts digital corpus diffs (7 riwayat)
│   ├── build_12_riwayat_worklist.py # Generates cross-checked worklists for the 12 riwayat
│   ├── compile_riwayat.py           # Applies diffs & re-segments ayahs per school
│   └── validate.py                  # Full schema, structural & invariant validation
└── tests/
    └── test_data_integrity.py       # 10 automated data integrity & schema tests
```

---

## Data Model

Every word in `text/hafs_base/` carries an immutable coordinate `loc` formatted as `"<surah>:<ayah>:<word>"` (e.g., `"89:18:2"`).

Each diff entry in `diffs/<riwaya_id>/<surah>.json` specifies:
* **`op`**: `"replace"` (orthographic/diacritic change) or `"feature_only"` (phonetic/usul rule such as `imalah`, `taqlil`, `tashil`, `ishmam_sad_zay`, `idgham_mutaqaribayn`, `ikhfa_ghayn_kha`).
* **`category`**: `"farsh"` (word-specific lexical/morphological variant) or `"usul"` (systematic phonological rule).
* **`evidence`**: Reference object (`poem`, `bayt_number`, `bayt_text`) linking the reading to *Ash-Shatibiyyah* or *Ad-Durrah*.
* **`status`**: `"draft"` (cross-checked programmatically against primary corpora & classical rules, pending exact bayt citation and scholarly sign-off) or `"verified"`.

Compiled files under `rendered/<riwaya_id>/` automatically apply all diffs and re-segment verse boundaries according to each narrator's canonical verse-counting school (e.g., Surah `096` renders with **18 ayahs** in `shami`, **19** in `kufi`/`basri`, and **20** in `makki`/`madani_1`/`madani_2`).

---

## Quickstart

```bash
pip install -r requirements.txt

# 1. Compile all diffs into rendered/ with school-specific ayah segmentation
python scripts/compile_riwayat.py

# 2. Run schema and data integrity validation
python scripts/validate.py

# 3. Run the automated test suite
pytest -v
```

---

## Verification & Alpha Notice

> **Important:** `v0.3.0-alpha` is a developer preview intended for tooling, comparison interfaces, and scholarly review. Diff entries for the 12 newly added riwayat were cross-checked against Quranpedia's `qiraat.json.gz` and *Shatibiyyah/Durrah* rules (including manual recovery of omitted *ru'us al-ay* imalah, Abu Ja'far *ibdal*/*ikhfa*, and Ya'qub *ha' al-damir* rules), and are intentionally tagged `status: "draft"` until exact `bayt_number` citations and certified *ijazah*-holder review are completed.

---

## Roadmap

* **`v0.3.0-alpha`** — 20/20 riwayat coverage for Al-Fatihah + Juz Amma (`001`, `078–114`) with 6-school verse counting *(Current)*.
* **`v0.4.0-alpha`** — Automated **Usul Engine** + structured parser to scale 20/20 coverage across the remaining 76 surahs (`002–077`).
* **`v1.0.0`** — Complete 114-surah × 20-riwayat corpus with exact *Shatibiyyah*/*Durrah* bayt citations and scholarly verification (`status: "verified"`).

---

## License

See [`LICENSE`](./LICENSE) for details.
