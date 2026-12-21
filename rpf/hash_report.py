"""Group unresolved names and retain all source references across interiors."""
from functools import lru_cache
import json
from pathlib import Path


# Order also determines the primary group for hashes used in multiple roles.
GROUPS = {
    "asset": ("Asset names", "High"),
    "timecycle": ("Timecycles", "High"),
    "manifest": ("Manifest dependencies", "Medium"),
    "other": ("Other references", "Medium"),
    "animation": ("Animation metadata", "Info"),
}


def classify(field):
    file, _, path = field.lower().partition(" / ")
    if file.endswith(".ymf"):
        return "manifest"
    if file.endswith(".ycd"):
        return "animation"
    if "timecycle" in path:
        return "timecycle"
    if path.split(" / ")[0] in {"assetname", "archetypename", "drawabledictionary",
                               "texturedictionary", "physicsdictionary", "clipdictionary"}:
        return "asset"
    return "other"


def categorize(unknown):
    for item in unknown.values():
        roles = {classify(field) for field in item["fields"]}
        group = next((key for key in GROUPS if key in roles), "other")
        item["category"], item["priority"] = GROUPS[group]


def merge_unknown(target, source):
    for name, item in source.items():
        record = target.setdefault(name, {})
        for key in ("fields", "candidates"):
            record[key] = list(dict.fromkeys([*record.get(key, []), *item.get(key, [])]))
    categorize(target)


@lru_cache(maxsize=4)
def report_for_display(raw):
    """Recover legacy merged reports once per session without editing the scene."""
    info = json.loads(raw)
    unknown = info["unknown"]
    folders = info.get("folders", [])
    if len(folders) > 1 and any("priority" not in v for v in unknown.values()):
        for folder in folders:
            path = Path(folder)
            if not path.is_absolute() or path.drive.startswith("\\\\") or not path.name.startswith("MLO-"):
                continue
            try:
                saved = json.loads((path / "reports/import.json").read_text(encoding="utf8"))
                if saved["archive"] == info["archive"]:
                    merge_unknown(unknown, {k: v for k, v in saved["unknown"].items() if k in unknown})
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                continue
    categorize(unknown)
    return info
