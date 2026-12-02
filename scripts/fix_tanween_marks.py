from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
HAFS_DIR = ROOT / "text" / "hafs_base"
DIFFS_DIR = ROOT / "diffs"

# إزالة U+06ED (ۭ) فقط عندما يلي تنويناً (ً ٌ ٍ) — حيلة التنوين المتتابع في KFGQPC
# مع الإبقاء التام على ميم الإقلاب الحقيقية (ِۭ بعد الكسرة، و ۢ بعد الفتحة/الضمة/النون)
STAGGERED_TANWEEN_RE = re.compile(r"([\u064b\u064c\u064d])\u06ed")


def clean_str(text: str) -> tuple[str, int]:
    return STAGGERED_TANWEEN_RE.subn(r"\1", text)


def clean_recursive(obj: Any) -> tuple[Any, int]:
    if isinstance(obj, str):
        return clean_str(obj)
    if isinstance(obj, list):
        total = 0
        out = []
        for item in obj:
            c_item, n = clean_recursive(item)
            out.append(c_item)
            total += n
        return out, total
    if isinstance(obj, dict):
        total = 0
        out = {}
        for k, v in obj.items():
            c_v, n = clean_recursive(v)
            out[k] = c_v
            total += n
        return out, total
    return obj, 0


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    hafs_files_changed = 0
    hafs_replacements = 0

    for p in sorted(HAFS_DIR.glob("*.json")):
        doc = json.loads(p.read_text(encoding="utf-8"))
        cleaned, count = clean_recursive(doc)
        if count > 0:
            p.write_text(json.dumps(cleaned, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            hafs_files_changed += 1
            hafs_replacements += count

    diff_files_changed = 0
    diff_replacements = 0
    noop_removed = 0

    for riwaya_dir in sorted(DIFFS_DIR.iterdir()):
        if not riwaya_dir.is_dir():
            continue
        for p in sorted(riwaya_dir.glob("*.json")):
            doc = json.loads(p.read_text(encoding="utf-8"))
            entries = doc.get("entries", [])
            new_entries = []
            file_changed = False

            for e in entries:
                orig_base = e.get("base_text", "")
                orig_v0 = (e.get("variants") or [{}])[0].get("text", "")

                c_entry, count = clean_recursive(e)
                if count > 0:
                    diff_replacements += count
                    file_changed = True

                new_base = c_entry.get("base_text", "")
                variants = c_entry.get("variants") or []
                has_tags = any(v.get("usul_tags") for v in variants)

                # حذف المدخلات الوهمية التي كان فرقها الوحيد هو علامة التنوين المتتابع (ًۭ مقابل ً)
                if (
                    count > 0
                    and c_entry.get("op") == "replace"
                    and not has_tags
                    and len(variants) == 1
                    and orig_base != orig_v0
                    and new_base == variants[0].get("text", "")
                ):
                    noop_removed += 1
                    file_changed = True
                    continue

                new_entries.append(c_entry)

            if file_changed:
                doc["entries"] = new_entries
                p.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                diff_files_changed += 1

    print(f"hafs_base: cleaned {hafs_replacements} marks across {hafs_files_changed} files")
    print(f"diffs:     cleaned {diff_replacements} marks across {diff_files_changed} files (removed {noop_removed} false farsh no-ops)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
