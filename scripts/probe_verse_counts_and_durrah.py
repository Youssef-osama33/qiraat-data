from __future__ import annotations

import json
import sys
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
DIFFS_DIR = ROOT / "diffs"
USER_AGENT = "qiraat-data-probe/0.1 (+https://github.com/Youssef-osama33/qiraat-data)"
DURRAH_RIDS = ("ibn_wardan", "ibn_jammaz", "ruways", "rawh", "ishaq", "idris")


def fetch_json(url: str) -> Any:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=25) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_text(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=25) as resp:
        return resp.read().decode("utf-8")


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    lines: list[str] = ["## 1. `quran-ws/qiraat-ayah-map` Structure Probe", ""]

    for folder in ("data", "dist"):
        url = f"https://api.github.com/repos/quran-ws/qiraat-ayah-map/contents/{folder}"
        try:
            items = fetch_json(url)
            lines.append(f"### `{folder}/` ({len(items)} items)")
            for item in items:
                lines.append(f"- `{item['name']}` ({item['type']}, {item.get('size', 0)} bytes)")

            # معاينة أول ملفين JSON في المجلد
            json_items = [i for i in items if i["type"] == "file" and i["name"].endswith(".json")]
            for ji in json_items[:3]:
                raw_url = ji.get("download_url")
                if not raw_url:
                    continue
                txt = fetch_text(raw_url)
                try:
                    parsed = json.loads(txt)
                    if isinstance(parsed, dict):
                        preview = {k: (f"list[{len(v)}]" if isinstance(v, list) else f"dict[{len(v)}]" if isinstance(v, dict) else v) for k, v in list(parsed.items())[:12]}
                        sample_extra = ""
                        for k, v in parsed.items():
                            if isinstance(v, list) and v:
                                sample_extra = f"\n  - First item of `{k}`: `{json.dumps(v[0], ensure_ascii=False)[:500]}`"
                                break
                            if isinstance(v, dict) and v:
                                fk = next(iter(v))
                                sample_extra = f"\n  - First entry of `{k}[{fk}]`: `{json.dumps(v[fk], ensure_ascii=False)[:500]}`"
                                break
                        lines.append(f"- **Preview `{folder}/{ji['name']}`:** `{json.dumps(preview, ensure_ascii=False)}`{sample_extra}")
                    elif isinstance(parsed, list) and parsed:
                        lines.append(f"- **Preview `{folder}/{ji['name']}` (list[{len(parsed)}]):** `{json.dumps(parsed[0], ensure_ascii=False)[:600]}`")
                except Exception as exc:
                    lines.append(f"- Preview error for `{ji['name']}`: {exc}")
            lines.append("")
        except Exception as exc:
            lines.append(f"- Error probing `{folder}/`: {exc}\n")

    lines.append("## 2. Sample Remaining Unlinked Durrah Tags (`sakt` & `naql`)")
    lines.append("")

    for target_tag in ("sakt", "naql"):
        samples: list[str] = []
        for rid in DURRAH_RIDS:
            r_dir = DIFFS_DIR / rid
            if not r_dir.exists():
                continue
            for f in sorted(r_dir.glob("[0-9][0-9][0-9].json")):
                doc = json.loads(f.read_text(encoding="utf-8"))
                for e in doc.get("entries", []):
                    tags = [t for v in (e.get("variants") or []) for t in (v.get("usul_tags") or [])]
                    if target_tag in tags and len(samples) < 12:
                        samples.append(
                            f"- `{rid}` `{e['loc']}` (`{e['op']}`): `{e['base_text']}` -> `{e['variants'][0]['text']}` | {e.get('reviewer_notes', '')}"
                        )
        lines.append(f"### `durrah:{target_tag}` (first {len(samples)})")
        lines.extend(samples or ["- None"])
        lines.append("")

    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
