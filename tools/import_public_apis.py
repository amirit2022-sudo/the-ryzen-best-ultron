"""Build JARVIS's searchable directory from the public-apis README tables."""
from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "data" / "public_apis_source.md"
OUTPUT = ROOT / "data" / "public_apis.json"
SOURCE_URL = "https://github.com/public-apis/public-apis"


def import_catalog(source: Path = SOURCE, output: Path = OUTPUT) -> int:
    text = source.read_text(encoding="utf-8")
    entries = []
    category = ""
    inside_index = False

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if line == "## Index":
            inside_index = True
            continue
        if inside_index and line.startswith("## License"):
            break
        if not inside_index:
            continue
        if line.startswith("### "):
            category = line[4:].strip()
            continue
        if not category or not line.startswith("|"):
            continue

        cells = [cell.strip() for cell in line.strip("|").split(" | ")]
        if len(cells) < 5:
            continue
        # Descriptions occasionally contain a literal pipe. The final three
        # cells are consistently Auth, HTTPS, and CORS in this source format.
        if len(cells) > 5:
            cells = cells[:1] + [" | ".join(cells[1:-3])] + cells[-3:]
        match = re.fullmatch(r"\[([^\]]+)\]\((https?://[^)]+)\)", cells[0])
        if not match:
            continue
        name, url = match.groups()
        entries.append({
            "name": name.strip(),
            "url": url.strip(),
            "description": cells[1].strip(),
            "auth": cells[2].strip().strip("`") or "Unknown",
            "https": cells[3].strip(),
            "cors": cells[4].strip(),
            "category": category,
        })

    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps({
        "source": SOURCE_URL,
        "license": "MIT",
        "updated": date.today().isoformat(),
        "count": len(entries),
        "entries": entries,
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return len(entries)


if __name__ == "__main__":
    count = import_catalog()
    print(f"Imported {count} public API listings into {OUTPUT}")
