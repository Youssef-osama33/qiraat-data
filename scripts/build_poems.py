from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
POEMS_DIR = ROOT / "meta" / "poems"
RAW_DIR = POEMS_DIR / "raw"

POEMS_META = {
    "shatibiyyah": {
        "title": "حرز الأماني ووجه التهاني (الشاطبية)",
        "author": "الإمام القاسم بن فيرة الشاطبي",
        "expected_bayts": 1173,
    },
    "durrah": {
        "title": "الدرة المضية في القراءات الثلاث المرضية",
        "author": "الإمام شمس الدين ابن الجزري",
        "expected_bayts": 241,
    },
}

HEADER_RE = re.compile(r"^(?:باب\s+|سورة\s+|مقدمة|خاتمة|\[.+\]|={2,}.+={2,})")
LEADING_NUM_RE = re.compile(r"^\s*[\(（\[]?[0-9٠-٩]+[\)）\]]?\s*[-–—:.،]?\s*")
SPLIT_RE = re.compile(r"\s*(?:\*{2,}|\.{3,}|/{2,}|\t|\s{3,}|ـ{3,})\s*")


def is_header(line: str) -> bool:
    if HEADER_RE.match(line):
        return True
    # سطر قصير بدون فاصل شطرين غالباً عنوان باب
    if len(line.split()) <= 6 and not SPLIT_RE.search(line) and not LEADING_NUM_RE.match(line):
        return True
    return False


def parse_poem_text(raw_text: str) -> list[dict[str, Any]]:
    bayts: list[dict[str, Any]] = []
    current_bab = "المقدمة"
    pending_sadr: str | None = None

    for raw_line in raw_text.splitlines():
        line = raw_line.strip()
        if not line:
            continue

        # تنظيف علامات العناوين
        clean_header = line.strip("=[]=- ")
        if is_header(line) and pending_sadr is None:
            current_bab = clean_header
            continue

        body = LEADING_NUM_RE.sub("", line).strip()
        if not body:
            continue

        parts = SPLIT_RE.split(body, maxsplit=1)
        if len(parts) == 2 and parts[0].strip() and parts[1].strip():
            # البيت في سطر واحد (صدر + فاصل + عجز)
            bayts.append({
                "number": len(bayts) + 1,
                "bab": current_bab,
                "sadr": parts[0].strip(),
                "ajuz": parts[1].strip(),
            })
            pending_sadr = None
        else:
            # البيت على سطرين (سطر للصدر وسطر للعجز)
            if pending_sadr is None:
                pending_sadr = body
            else:
                bayts.append({
                    "number": len(bayts) + 1,
                    "bab": current_bab,
                    "sadr": pending_sadr,
                    "ajuz": body,
                })
                pending_sadr = None

    if pending_sadr is not None:
        print(f"WARNING: Unmatched trailing hemistich: {pending_sadr}", file=sys.stderr)

    return bayts


def build_poem(poem_id: str) -> None:
    raw_file = RAW_DIR / f"{poem_id}.txt"
    if not raw_file.exists():
        print(f"SKIP: {raw_file} not found.")
        return

    meta = POEMS_META[poem_id]
    raw_text = raw_file.read_text(encoding="utf-8-sig")
    bayts = parse_poem_text(raw_text)

    payload = {
        "schema_version": "1.0.0",
        "poem_id": poem_id,
        "title": meta["title"],
        "author": meta["author"],
        "total_bayts": len(bayts),
        "bayts": bayts,
    }

    out_file = POEMS_DIR / f"{poem_id}.json"
    out_file.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    expected = meta["expected_bayts"]
    status = "OK" if len(bayts) == expected else f"MISMATCH (expected {expected})"
    print(f"{poem_id:<12} -> {len(bayts):>4} bayts | {status} | wrote {out_file.relative_to(ROOT)}")


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    POEMS_DIR.mkdir(parents=True, exist_ok=True)
    for poem_id in ("shatibiyyah", "durrah"):
        build_poem(poem_id)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
