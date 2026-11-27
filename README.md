# `qiraat-data` — بيانات القراءات العشر المهيكلة

[![Validate Qiraat Data](https://github.com/Youssef-osama33/qiraat-data/actions/workflows/validate.yml/badge.svg)](https://github.com/Youssef-osama33/qiraat-data/actions/workflows/validate.yml)
![Schema Version](https://img.shields.io/badge/schema-v1.0.0-blue)
![Python](https://img.shields.io/badge/python-3.12+-3776AB?logo=python&logoColor=white)
![Scope](https://img.shields.io/badge/v1.0_scope-Al--Fatihah_%2B_Juz_Amma-success)

An open-source, machine-readable JSON dataset for the **20 canonical Quranic Riwayat (الروايات العشرون)** from the *Shatibiyyah* (الشاطبية) and *Durrah* (الدرة) pathways—engineered with a **Base + Diffs** architecture, word-level coordinates, cross-school verse-count mappings, and automated CI validation.

> **Zero-Tolerance Policy for Textual Errors:** Every entry carries an explicit review lifecycle (`draft` -> `reviewed` -> `verified`) and scholarly poem citations (`evidence`). No AI-generated or unverified readings are permitted in production releases.

---

## Architecture: `Base + Diffs`

Instead of duplicating the entire Quranic text 20 times (which makes maintaining diacritics and catching typos error-prone), `qiraat-data` uses a single canonical reference text combined with structured difference files:

1. **Unified Word Coordinate System (`surah:ayah:word`):** Every word in `text/hafs_base.json` is anchored to a permanent coordinate based on the **Kufi verse count** (e.g., `1:4:1` -> `مَٰلِكِ`).
2. **Decoupled Verse Counting (`meta/verse_counts.json`):** Because verse boundaries differ across the 6 canonical counting schools (`kufi`, `madani_1`, `madani_2`, `makki`, `basri`, `shami`), verse-count differences are mapped independently onto the same `loc` coordinates without breaking word alignment.
3. **Riwaya Diff Layers (`diffs/{riwaya_id}.json`):** Each narrator file records *only* where their reading differs from Hafs (`replace`, `insert`, `delete`) or carries an *Usul* feature that generates valid reading permutations (`feature_only` + `usul_tags`).
4. **Deterministic Engine Readiness:** The schema is designed as the foundational data layer for downstream rule-based engines (`qiraat-engine`) to compute valid *Wujuh* (الأوجه الممكنة) and detect reading mixing (اكتشاف الخلط) without LLM hallucination.

---

## Repository Structure

```text
qiraat-data/
├── .github/workflows/
│   └── validate.yml            # CI pipeline running schema, Unicode, and pytest checks
├── meta/
│   ├── narrators.json          # Metadata, verse-count schools, and Usul profiles for the 20 Riwayat
│   └── verse_counts.json       # Cross-school verse-count totals and boundary differences
├── text/
│   └── hafs_base.json          # Reference KFGQPC Uthmanic Hafs text indexed word-by-word
├── diffs/
│   ├── qaloon.json             # Farsh & Usul diffs for Qaloon
│   ├── warsh_azraq.json        # Farsh & Usul diffs for Warsh (Azraq)
│   └── ...                     # Expanding to all 20 Riwayat
├── schemas/                    # Exported JSON Schema definitions (auto-generated)
├── scripts/
│   └── validate.py             # Pydantic v2 validator, Unicode guard, and cross-file checker
├── tests/
│   └── test_data_integrity.py  # Regression tests via pytest
└── requirements.txt
```

---

## Data Schema Example

Each entry inside `diffs/{riwaya_id}.json` links directly to `hafs_base.json` via `loc` and must match `base_text` character-for-character (including diacritics):

```json
{
  "loc": "1:4:1",
  "op": "replace",
  "category": "farsh",
  "base_text": "مَٰلِكِ",
  "variants": [
    {
      "text": "مَلِكِ",
      "condition": "always",
      "usul_tags": []
    }
  ],
  "evidence": {
    "poem": "shatibiyyah",
    "bayt_number": 107,
    "bayt_text": "وَمَالِكِ يَوْمِ الدِّينِ رَاوِيهِ نَاصِرٌ"
  },
  "status": "reviewed",
  "reviewer_notes": "قرأ عاصم والكسائي بالألف وقرأ نافع بحذفها (مَلِكِ)"
}
```

### Supported Operations (`op`)
| Operation | Purpose |
| :--- | :--- |
| `replace` | Substitutes the base Uthmani word with a Farsh or Usul variant. |
| `insert` | Inserts an additional word or particle present in the narrator's reading. |
| `delete` | Marks a word omitted in the narrator's reading. |
| `feature_only` | Text matches base spelling, but carries `usul_tags` (e.g., `mad_badal`, `meem_jam_silah`) for rule engines. |

---

## Automated Validation & Quality Gates

Every push and pull request triggers GitHub Actions to run two layers of protection:

* **Strict Schema Validation (`Pydantic v2`):** Verifies required fields, valid enumerations (`shatibiyyah` / `durrah`), surah bounds (`1–114`), and matching `riwaya_id` filenames.
* **Unicode Hygiene (No `NFKC`/`NFKD`):** Preserves raw Uthmani UTF-8 encoding while blocking invisible copy-paste artifacts (`U+200B`, `U+FEFF`, `U+200E`, `U+200F`, `U+00A0`).
* **Cross-File Referential Integrity:** Ensures every `loc` exists in `hafs_base.json`, `base_text` matches the exact Uthmani string, no duplicate `(loc, category)` entries exist, and verse-count schools have zero overlaps or gaps.
* **Regression Tests (`pytest`):** Locks known verse/word counts and verified readings against accidental edits.

### Running Locally

```bash
pip install -r requirements.txt

# Run all schema, Unicode, and cross-file checks
python scripts/validate.py

# Export JSON Schema files into schemas/
python scripts/validate.py --export-schemas

# Run integrity test suite
pytest -v
```

---

## Roadmap

| Milestone | Scope | Status |
| :--- | :--- | :--- |
| **v0.1 (Foundation)** | Architecture, Pydantic validator, CI workflow, Al-Fatihah base + Warsh & Qaloon diffs | ✅ Done |
| **v0.2 (Metadata)** | Complete 20 narrators in `narrators.json` + Juz' Amma verse counts (`verse_counts.json`) | 🚧 Next |
| **v0.5 (Seven Qira'at)** | Full Juz' Amma diffs for the 14 Shatibiyyah narrators | 📅 Planned |
| **v1.0 (Ten Qira'at — Juz' Amma)** | Complete 20 Riwayat (Shatibiyyah + Durrah) for Al-Fatihah & Juz' Amma, scholarly reviewed | 📅 Planned |
| **v2.0 (Full Mushaf)** | Community-reviewed expansion to all 30 Ajza' | 📅 Planned |

---

## Contributing

Contributions are welcome from both **software engineers** and **Qira'at specialists (المقرئين وطلاب القراءات)**:

### For Qira'at Reviewers & Scholars
* You do not need to write Python. Open an **Issue** referencing the word coordinate (`surah:ayah:word`), narrator, correction, and source citation (Shatibiyyah/Durrah verse or accredited Mushaf).
* Any entry verified against an accredited primary source can be promoted from `draft` to `verified` with reviewer notes.

### For Developers
1. Fork the repository and create a feature branch (`git checkout -b data/add-surah-112`).
2. Never run `NFKC` or `NFKD` normalization on Quranic JSON files.
3. Ensure `python scripts/validate.py` and `pytest -v` pass with zero errors before opening a Pull Request.
4. Keep commits focused (e.g., one narrator or one surah per PR) so scholarly review stays fast and auditable.

---

## Ecosystem

`qiraat-data` is **Layer 1** of the **Qaf (قاف)** open Qira'at technology stack:
1. **`qiraat-data`** *(this repo)* — Verified JSON data foundation (`Base + Diffs`).
2. **`qiraat-engine`** *(upcoming)* — Deterministic Shatibiyyah/Durrah rule compiler, Wujuh generator, mixing detector, and GraphQL API.
3. **Qaf Platform** *(upcoming)* — Interactive Quran memorization and Qira'at *Jam'* (جمع القراءات) application.
---

## License

This repository is dual-licensed — see [`LICENSE`](LICENSE) for full details:
* **Code** (`scripts/`, `tests/`, `.github/`, `schemas/`): [MIT License](https://opensource.org/licenses/MIT)
* **Structured Data** (`meta/`, `diffs/`): [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)
* **Base Quranic Text** (`text/hafs_base.json`): Public domain (digital Uthmani encoding attributed to KFGQPC)
