"""Standalone drawable, dictionary and fragment archives without an MLO."""
from collections import Counter
from pathlib import Path
import math

import bpy
from mathutils import Vector

from .catalog import safe
from .project import read, save

MODELS = {".ydr", ".ydd", ".yft"}


def plan_library(root, config, catalog):
    archive = Path(config["archive"])
    label = archive.parent.name if archive.stem.lower() == "dlc" else archive.stem
    plan = dict(config, name="library", output=str(root), resources=str(root / "rpf"),
                files=[], batches=[], warnings=list(catalog.warnings),
                collection=("RPF · " + label)[:55])
    directories = {}
    groups = {}
    counts = Counter()
    for entry in catalog.entries:
        name = safe(entry["name"].lower())
        ext = Path(name).suffix
        counts[ext] += 1
        if ext not in MODELS | {".ytd", ".ytyp", ".meta", ".ycd"}:
            continue
        parent = entry["path"].replace(chr(92), "/").rpartition("/")[0]
        folder = f"rpf/props/{directories.setdefault(parent, len(directories))}"
        plan["files"].append(dict(path=entry["path"], file=f"{folder}/{name}"))
        if ext in MODELS:
            groups.setdefault(folder, []).append(name)
    if not groups:
        types = ", ".join(f"{k or 'no extension'}: {v}" for k, v in counts.most_common(6))
        raise ValueError(f"No MLO or supported models (.ydr, .ydd, .yft) in {archive.name}. "
                         + (types or "Archive is empty") + ". " + "; ".join(plan["warnings"][:1]))
    for folder, names in groups.items():
        available = set(names)
        models = [n for n in names if not (n.endswith("_hi.yft") and n[:-7] + ".yft" in available)]
        for start in range(0, len(models), 20):
            plan["batches"].append((folder, models[start:start+20]))
    save(root / "cache/plan.json", plan)
    return plan


def build_library(root, plan, progress):
    from .textures import restore_images
    from ..indexes import read_index
    from ..objects import import_custom_prop
    from ..common import get_blender_base_name
    from types import SimpleNamespace
    scene = bpy.context.scene
    collection = bpy.data.collections.new(plan["collection"])
    scene.collection.children.link(collection)
    warnings = plan["warnings"]
    custom = None
    substitutions = {}
    roots = []
    total = len(plan["batches"])
    for i, (folder, names) in enumerate(plan["batches"], 1):
        progress(f"Archive models {i}/{total}")
        before = set(scene.objects)
        try:
            status = bpy.ops.sollumz.import_assets(directory=str(root / folder),
                files=[{"name": n} for n in names])
            if "FINISHED" not in status:
                warnings.append(f"Sollumz cancelled import of {names}")
        except RuntimeError as exc:
            warnings.append(str(exc))
        added = [obj for obj in scene.objects if obj not in before]
        batch = [obj for obj in added if obj.parent is None]
        roots.extend(batch)
        for obj in added:
            collection.objects.link(obj)
            for old in list(obj.users_collection):
                if old != collection:
                    old.objects.unlink(obj)
        if len(batch) < len(names):
            present = {get_blender_base_name(obj.name).lower() for obj in batch}
            if custom is None:
                custom = read_index(SimpleNamespace(**plan["paths"]), True)[0] if plan["custom"] else {}
            for filename in names:
                stem = Path(filename).stem
                if stem in present:
                    continue
                source = custom.get(stem)
                if source and source.lower().endswith((".ydr", ".ydr.xml")) and filename.endswith(".ydr"):
                    replacement = import_custom_prop(source, stem, collection, bpy.context)
                    if replacement:
                        roots.append(replacement)
                        substitutions[f"{folder}/{filename}"] = source
                        warnings.append(f"Used custom library for {filename}")
                        continue
                warnings.append(f"No matching model imported for {folder}/{filename}. See import.log")
    if not roots or not any(o.type == "MESH" for o in collection.objects):
        detail = next((w for w in warnings if "Error" in w), warnings[-1] if warnings else "")
        detail = " ".join(detail.strip().splitlines()[-1:])
        raise RuntimeError("Sollumz created no mesh geometry. " + detail[:300])
    progress("Arranging models")
    bpy.context.view_layer.update()
    # Keep child transforms and vehicle part offsets intact.
    columns = math.ceil(math.sqrt(len(roots)))
    x = y = depth = 0
    for i, obj in enumerate(roots):
        if i and i % columns == 0:
            x, y, depth = 0, y + depth + 1, 0
        corners = [part.matrix_world @ Vector(v) for part in (obj, *obj.children_recursive)
                   if part.type == "MESH" for v in part.bound_box]
        if corners:
            xs, ys, _ = zip(*corners)
            obj.location.x += x - min(xs)
            obj.location.y += y - min(ys)
            x += max(xs) - min(xs) + 1
            depth = max(depth, max(ys) - min(ys))
    progress("Resolving textures")
    textures = restore_images(root, plan, None)
    progress("Saving project")
    result = dict(collection=collection.name, models=len(roots), objects=len(collection.objects),
                  warnings=warnings, substitutions=substitutions, **textures)
    if "FINISHED" not in bpy.ops.wm.save_as_mainfile(filepath=str(root / "library.blend"), relative_remap=False):
        raise RuntimeError("Blender could not save the model library")
    save(root / "reports/import.json", result)


def append_library(scene, root):
    info = read(root / "reports/import.json")
    with bpy.data.libraries.load(str(root / "library.blend"), link=False) as (source, dest):
        if info["collection"] not in source.collections:
            raise ValueError("Generated library is missing its model collection")
        dest.collections = [info["collection"]]
    collection = dest.collections[0]
    if collection is None or not collection.objects:
        raise RuntimeError("Blender could not append the model collection")
    scene.collection.children.link(collection)
    return info, collection.name
