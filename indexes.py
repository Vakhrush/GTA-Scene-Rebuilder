import json
import os
from datetime import datetime
from pathlib import Path
from tempfile import NamedTemporaryFile

import bpy

from .common import (CUSTOM_PROP_EXTENSIONS, debug, get_blender_base_name,
                     get_joaat_hash, prop_candidates)

_CACHE = {}
STATUS = {}


def locations(prefs, custom):
    if custom:
        return prefs.custom_props_path, prefs.custom_props_index_file_path, "custom_props_path"
    return prefs.asset_library_path, prefs.index_file_path, "asset_library_path"


def absolute(value):
    return Path(bpy.path.abspath(value)).resolve()


def stamp(path):
    stat = path.stat()
    return stat.st_size, stat.st_mtime_ns


def read_index(prefs, custom):
    if not prefs:
        return {}, {}, {}, "No preferences"
    folder, filename, field = locations(prefs, custom)
    if not folder or not filename:
        return {}, {}, {}, "Not configured"
    path = absolute(filename)
    try:
        signature = path, stamp(path)
        cached = _CACHE.get(custom)
        if not cached or cached[0] != signature:
            debug("indexes", "Reading index", path)
            data = json.loads(path.read_text(encoding="utf-8"))
            metadata = data.pop("_metadata")
            data.pop("_hash_index", None)
            if not isinstance(metadata, dict):
                raise ValueError("Invalid metadata")
            records, hashes = {}, {}
            for name, record in data.items():
                if custom:
                    if not isinstance(record, str):
                        raise ValueError(name)
                elif not isinstance(record, dict) or not all(isinstance(record.get(k), str) for k in ("blend", "object")):
                    raise ValueError(name)
                records.setdefault(name.lower(), record)
                hashes.setdefault(get_joaat_hash(name).lower(), name)
            if metadata.get("asset_count", len(data)) != len(data):
                raise ValueError("Incomplete index")
            _CACHE[custom] = signature, records, hashes, metadata
        _, records, hashes, metadata = _CACHE[custom]
        if not metadata.get(field) or Path(metadata[field]).resolve() != absolute(folder):
            return {}, {}, {}, "Library path changed"
        return records, hashes, metadata, ""
    except (OSError, KeyError, TypeError, AttributeError, ValueError) as exc:
        debug("indexes", "Cannot read index", path, exc)
        return {}, {}, {}, "Missing or invalid index"


def scan(folder, custom):
    extensions = CUSTOM_PROP_EXTENSIONS if custom else (".blend",)
    files = {}
    for i, path in enumerate(folder.rglob("*")):
        if i % 128 == 0:
            yield 0.05, f"Scanning library · {i} entries"
        if path.name.lower().endswith(extensions) and path.is_file():
            files[str(path)] = list(stamp(path))
    return files


def index_job(prefs, custom, force):
    folder, filename, field = locations(prefs, custom)
    if not folder or not absolute(folder).is_dir() or not filename:
        raise ValueError("Choose an existing library directory and an index file")
    root, path = absolute(folder), absolute(filename)
    if path.suffix.lower() != ".json":
        raise ValueError("Choose a JSON index file")
    files = yield from scan(root, custom)
    if path.exists() and not force:
        records, _, meta, issue = read_index(prefs, custom)
        if issue:
            raise ValueError(issue + ". Rebuild index.")
        known = meta.get("sources")
        if known is None:
            referenced = {v if custom else v["blend"] for v in records.values()}
            missing = len(referenced - files.keys())
            result = f"Legacy index · {missing} missing files · rebuild for full checks"
        else:
            missing = len(known.keys() - files.keys())
            added = len(files.keys() - known.keys())
            changed = sum(files[k] != known[k] for k in files.keys() & known.keys())
            result = (f"{missing} missing, {added} new, {changed} modified · rebuild"
                      if missing or added or changed else "Up to date")
    else:
        data, hashes = {}, {}
        conflicts, seen = set(), set()
        if custom:
            entries = prop_candidates(map(Path, files), conflicts)
            for i, (name, source) in enumerate(entries):
                data[name] = str(source)
                if i % 100 == 0:
                    yield 0.1 + 0.8 * i / len(files), f"Indexing {name}"
        else:
            for i, source in enumerate(sorted(files)):
                yield 0.1 + 0.8 * i / len(files), f"Reading {Path(source).name}"
                with bpy.data.libraries.load(source, assets_only=True) as (library, _):
                    for obj in library.objects:
                        name = get_blender_base_name(obj)
                        if name.lower() in seen:
                            conflicts.add(name.lower())
                            continue
                        seen.add(name.lower())
                        record = data.setdefault(name, {"blend": source, "object": obj})
                        hashes.setdefault(get_joaat_hash(name).lower(), record)
        meta = {field: str(root), "build_time": datetime.now().isoformat(timespec="seconds"),
                "asset_count": len(data), "sources": files, "duplicate_names": sorted(conflicts)}
        yield 0.95, "Saving index"
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = NamedTemporaryFile(dir=path.parent, delete=False, mode="w", encoding="utf-8")
        temp = Path(tmp.name)
        try:
            with tmp as stream:
                json.dump({"_metadata": meta, "_hash_index": hashes, **data}, stream)
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)
        _CACHE.pop(custom, None)
        result = "Index rebuilt"
    STATUS[custom] = (folder, filename, result, meta)
    return result
