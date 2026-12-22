"""Create one self-contained import plan per selected MLO."""
from copy import deepcopy
import json
from pathlib import Path
from xml.etree import ElementTree as ET

from .catalog import HASH, key, safe
from .hash_report import categorize


def save(path, value):
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def prepare(catalog, index, root, config):
    bound, definitions, selected, assets, dictionaries = catalog.choose(index)
    name = safe(Path(catalog.entries[bound]["name"]).stem.removesuffix("_col"))
    plan = dict(config, name=name, output=str(root), files=[], imports=[], animations=[],
                mlo_key=key(catalog.mlos[index][1].findtext("name")), ytyp_sources={}, ytyp_sizes={},
                assets=assets, dictionaries=dictionaries, resolved={}, unknown={}, models={},
                warnings=list(catalog.warnings), collisions=[], placements=[])
    root.mkdir(parents=True, exist_ok=False)

    def restore(tree, file):
        for node in tree.iter():
            for attr, text in [(None, node.text), *node.attrib.items()]:
                if not text or not HASH.fullmatch(text.strip()):
                    continue
                text = text.strip()
                # 0x also encodes masks and numbers in CodeWalker XML.
                if text.lower().startswith("0x") and not node.tag.lower().endswith(
                        ("name", "hash", "dictionary", "timecycle")):
                    continue
                value = catalog.resolve(text)
                h = key(text)
                if text == value:
                    info = plan["unknown"].setdefault("hash_" + h.upper(), {
                        "fields": [], "candidates": sorted(catalog.names.get(h, []))})
                    field = f"{file} / {node.tag}" + (f" / {attr}" if attr else "")
                    if field not in info["fields"]:
                        info["fields"].append(field)
                else:
                    plan["resolved"]["hash_" + h.upper()] = value
                    if attr:
                        node.set(attr, value)
                    else:
                        node.text = value

    for i in sorted(selected):
        entry = catalog.entries[i]
        filename = safe(entry["name"].lower())
        file = Path(filename)
        ext = file.suffix
        folder = {".ytyp": "archetypes", ".ybn": "collisions", ".ytd": "textures",
                  ".ydr": "drawables", ".yft": "drawables", ".ydd": "drawables",
                  ".ycd": "animations", ".ymap": "maps"}.get(ext, "metadata")
        relative = f"source/{folder}/{i}/{filename}"
        plan["files"].append({"path": entry["path"], "file": relative})
        if i == bound:
            plan["bound"] = relative
        elif ext == ".ybn":
            plan["collisions"].append(relative)
        if folder == "drawables":
            h = key(file.stem)
            if h in plan["models"]:
                plan["warnings"].append(f"Multiple models for {filename}")
            if h not in plan["models"] or ext == ".ydr":
                plan["models"][h] = relative
        if ext == ".ycd" and i not in catalog.docs:
            plan["warnings"].append(f"Animation saved as binary only: {filename}")
        if i not in catalog.docs or ext not in {".ytyp", ".ycd", ".ymap", ".ymf", ".ymt", ".meta", ".xml", ".rel"}:
            continue
        tree = deepcopy(catalog.docs[i])
        restore(tree, filename)
        xml = relative + (".resolved.xml" if ext in {".meta", ".xml"} else ".xml")
        (root / xml).parent.mkdir(parents=True, exist_ok=True)
        ET.ElementTree(tree).write(root / xml, encoding="utf-8", xml_declaration=True)
        if ext == ".ytyp":
            plan["imports"].append(xml)
            plan["ytyp_sources"][xml] = entry["path"]
            plan["ytyp_sizes"][xml] = len(definitions[i])
        if ext == ".ycd":
            plan["animations"].append(xml)
        if ext == ".ymap":
            mlo = key(catalog.mlos[index][1].findtext("name"))
            for item in tree.findall("./entities/Item"):
                if key(item.findtext("archetypeName") or "") == mlo:
                    plan["placements"].append({k: dict(item.find(k).attrib) for k in ("position", "rotation")
                                               if item.find(k) is not None})
    plan["imports"].sort(key=lambda p: int(p.split("/")[2]) != catalog.mlos[index][0])
    for ref, asset in (("drawableDictionary", "assetName"), ("assetName", "name")):
        for items in definitions.values():
            for item in items:
                if item.findtext(ref) and key(item.findtext(ref)) in plan["models"]:
                    plan["models"].setdefault(key(item.findtext(asset) or item.findtext("name")),
                                              plan["models"][key(item.findtext(ref))])
    categorize(plan["unknown"])
    save(root / "cache/plan.json", plan)
    return plan


def archive_resources(root, catalog):
    files = []
    for i, entry in enumerate(catalog.entries):
        name = safe(entry["name"].lower())
        ext = Path(name).suffix
        if ext not in {".ydr", ".yft", ".ydd", ".ytd", ".ytyp"}:
            continue
        folder = {".ytd": "textures", ".ytyp": "archetypes"}.get(ext, "props")
        files.append(dict(path=entry["path"], file=f"rpf/{folder}/{i}/{name}"))
    path = root / "cache/resources.json"
    save(path, dict(output=str(root), files=files))
    return path
