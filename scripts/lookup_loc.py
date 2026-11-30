from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASE_DIR = ROOT / "text" / "hafs_base"


def parse_surah_ids(raw: str) -> list[int]:
    ids: list[int] = []
    for token in raw.replace(",", " ").split():
        token = token.strip()
        if not token:
            continue
        if "-" in token:
            start_s, end_s = token.split("-", 1)
            start, end = int(start_s), int(end_s)
            if start > end:
                raise ValueError(f"Invalid range: {token}")
            ids.extend(range(start, end + 1))
        else:
            ids.append(int(token))
    return ids


def print_surah(
    surah_id: int, ayah_filter: int | None = None, verbose: bool = False
) -> bool:
    path = BASE_DIR / f"{surah_id:03d}.json"
    if not path.exists():
        print(f"[MISSING] text/hafs_base/{surah_id:03d}.json not found.")
        return False

    data = json.loads(path.read_text(encoding="utf-8"))
    print(f"=== {surah_id:03d} {data['name_ar']} (kufi={len(data['ayahs'])}) ===")

    matched = False
    for ayah in data["ayahs"]:
        if ayah_filter is not None and ayah["ayah_kufi"] != ayah_filter:
            continue
        matched = True
        if verbose:
            print(f"--- Ayah {ayah['ayah_kufi']} ---")
            for word in ayah["words"]:
                print(f"{word['loc']}  |  {word['uthmani']}")
        else:
            tokens = " | ".join(
                f"[{w['w']}] {w['uthmani']}" for w in ayah["words"]
            )
            print(f"{surah_id}:{ayah['ayah_kufi']} => {tokens}")

    if ayah_filter is not None and not matched:
        print(f"(No ayah {ayah_filter} in surah {surah_id})")
    print()
    return True


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(
        description="Print exact loc coordinates and Uthmani tokens from text/hafs_base/."
    )
    parser.add_argument(
        "surahs",
        help="Surah numbers or ranges, e.g. '78', '97,98,101', or '106-114'",
    )
    parser.add_argument(
        "--ayah",
        type=int,
        default=None,
        help="Optional Kufi ayah number filter",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Print one word per line instead of compact ayah lines",
    )
    args = parser.parse_args()

    surah_ids = parse_surah_ids(args.surahs)
    ok = True
    for sid in surah_ids:
        if not print_surah(sid, args.ayah, args.verbose):
            ok = False
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
