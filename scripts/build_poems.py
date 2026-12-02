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

DIVIDER_RE = re.compile(r"^[\*\-–—=_ـ•\s]+$")
PAGE_HEADER_RE = re.compile(r"^(?:ص|صفحة)\s*[0-9٠-٩]+\b")
HEADER_RE = re.compile(r"^(?:باب\s+|بَابُ\s+|سورة\s+|سُوْرَةُ\s+|ومن\s+سورة\s+|وَمِنْ\s+سُوْرَةِ\s+|مقدمة|المقدمة|الْمُقَدِّمَةُ|خاتمة|\[.+\]|={2,}.+={2,})")
LEADING_NUM_RE = re.compile(
    r"^\s*(?:[\(（\[]?[0-9٠-٩]+[\)）\]]?\s*)?[-–—:.،]+\s*|^\s*[\(（\[]?[0-9٠-٩]+[\)）\]]?\s+"
)
TRAILING_COUNT_RE = re.compile(r"(?:[\s:：]+[0-9٠-٩]+|[:：]+)\s*$")
SPLIT_RE = re.compile(r"\s*(?:\*{2,}|\.{3,}|…|/{2,}|\t|\s{3,}|ـ{3,})\s*")


def clean_bab_title(line: str) -> str:
    cleaned = line.strip("=[]=- ")
    cleaned = LEADING_NUM_RE.sub("", cleaned).strip()
    cleaned = TRAILING_COUNT_RE.sub("", cleaned).strip()
    return cleaned or "المقدمة"


def parse_poem_text(raw_text: str) -> list[dict[str, Any]]:
    filtered_lines: list[str] = []
    for raw_line in raw_text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if DIVIDER_RE.match(line):
            continue
        if PAGE_HEADER_RE.match(line):
            continue
        filtered_lines.append(line)

    # اكتشاف تلقائي هل الملف بصيغة "بيت في سطر واحد بفاصل شطرين" أم "سطرين لكل بيت"
    split_lines_count = sum(1 for ln in filtered_lines if SPLIT_RE.search(ln))
    single_line_mode = split_lines_count >= 50

    bayts: list[dict[str, Any]] = []
    current_bab = "المقدمة"
    pending_sadr: str | None = None

    for line in filtered_lines:
        body = LEADING_NUM_RE.sub("", line).strip()
        if not body:
            continue

        parts = SPLIT_RE.split(body, maxsplit=1)
        has_split = len(parts) == 2 and bool(parts[0].strip()) and bool(parts[1].strip())

        if single_line_mode:
            if has_split:
                bayts.append({
                    "number": len(bayts) + 1,
                    "bab": current_bab,
                    "sadr": parts[0].strip(),
                    "ajuz": parts[1].strip(),
                })
            else:
                current_bab = clean_bab_title(line)
            continue

        # وضع السطرين لكل بيت (في حال عدم وجود فاصل بين الصدر والعجز)
        is_hdr = (
            HEADER_RE.match(line)
            or HEADER_RE.match(body)
            or (len(line.split()) <= 6 and not LEADING_NUM_RE.match(line))
        )
        if is_hdr and pending_sadr is None:
            current_bab = clean_bab_title(line)
            continue

        if has_split:
            bayts.append({
                "number": len(bayts) + 1,
                "bab": current_bab,
                "sadr": parts[0].strip(),
                "ajuz": parts[1].strip(),
            })
            pending_sadr = None
        else:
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
    babs_count = len({b["bab"] for b in bayts})
    print(f"{poem_id:<12} -> {len(bayts):>4} bayts | babs={babs_count:<3} | {status}")
    if bayts:
        print(f"   first [1]: {bayts[0]['sadr']} ... {bayts[0]['ajuz']}")
        print(f"   last  [{len(bayts)}]: {bayts[-1]['sadr']} ... {bayts[-1]['ajuz']}")


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    POEMS_DIR.mkdir(parents=True, exist_ok=True)
    for poem_id in ("shatibiyyah", "durrah"):
        build_poem(poem_id)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
