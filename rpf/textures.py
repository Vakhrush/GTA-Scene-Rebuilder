from collections import defaultdict
import io
import os
import hashlib
from pathlib import Path

import bpy

from .catalog import key, safe
from ..common import get_blender_base_name


def texture_bytes(texture, source, warnings):
    output = io.BytesIO()
    try:
        texture.export_dds(output)
    except RuntimeError as error:
        # Old GEN8 encoders can store incomplete sub-block tail levels.
        # Only trim the decoded copy, never patch the archive or pad blocks.
        if "invalid layer size" not in str(error) or texture.format.name not in {
                "DXT1", "DXT3", "DXT5", "ATI1", "ATI2", "BC4", "BC5"}:
            raise
        levels = sum(min(texture.width >> n, texture.height >> n) >= 4
                     for n in range(len(texture.mips)))
        if not 0 < levels < len(texture.mips):
            raise
        texture.mips = texture.mips[:levels]
        output = io.BytesIO()
        texture.export_dds(output)
        warnings.append(f"{source} / {texture.name}: {error}. Kept {levels} complete mip levels")
    return output.getvalue()


def extract_embedded(resources, warnings):
    from pymateria.gta5 import gen8
    kinds = {".ydr": gen8.Drawable, ".ydd": gen8.DrawableDictionary, ".yft": gen8.Fragment,
             ".ytd": gen8.TextureDictionary}
    for path in resources.rglob("*"):
        if path.suffix not in kinds:
            continue
        try:
            obj = kinds[path.suffix].import_rsc(io.BytesIO(path.read_bytes())).result
            models = [obj]
            if path.suffix == ".yft":
                models = [obj.drawable, *(obj.extra_drawables or ()), obj.common_cloth_drawable]
            elif path.suffix == ".ydd":
                models = obj.drawables.values()
            for index, model in enumerate(models):
                td = obj if path.suffix == ".ytd" else model and model.shader_group and model.shader_group.texture_dictionary
                if not td:
                    continue
                folder = resources / "embedded" / path.parent.name / str(index) / path.stem
                if path.suffix == ".ytd":
                    folder = path.parent / path.stem
                folder.mkdir(parents=True, exist_ok=True)
                for texture in td.textures.values():
                    try:
                        data = texture_bytes(texture, path.name, warnings)
                        (folder / (safe(texture.name) + ".dds")).write_bytes(data)
                    except (RuntimeError, ValueError) as exc:
                        warnings.append(f"{path.name} / {texture.name}: {exc}")
        except (RuntimeError, ValueError, TypeError, AttributeError) as exc:
            warnings.append(f"Embedded textures in {path.name}: {exc}")


def restore_images(root, plan, mlo):
    resources = Path(plan.get("resources", root / "source"))
    if plan.get("extract_embedded") or "batches" in plan:
        extract_embedded(resources, plan["warnings"])
    by_name = defaultdict(list)
    for path in resources.rglob("*.dds"):
        by_name[path.stem.casefold()].append(path)
    unique = {}
    def lookup(image, model=None, dictionary=None):
        name = get_blender_base_name(image.name).removesuffix(".dds").casefold()
        if name not in by_name:
            name = Path(image.filepath).stem.casefold()
        candidates = by_name.get(name, [])
        for owner in (model, dictionary):
            matches = [p for p in candidates if owner and key(p.parent.name) == owner]
            if len(matches) == 1:
                return matches[0]
        if name not in unique:
            unique[name] = candidates[0] if candidates and (len(candidates) == 1 or len({
                hashlib.sha256(p.read_bytes()).digest() for p in candidates}) == 1) else None
        return unique[name]
    if plan["textures"]:
        visited = set()
        for entity in mlo.entities if mlo else ():
            h = key(entity.archetype_name)
            dictionary = plan["dictionaries"].get(h)
            model = plan["models"].get(plan["assets"].get(h, h)) or plan["models"].get(h)
            obj = entity.linked_object
            if not obj or not model:
                continue
            for part in (obj, *obj.children_recursive):
                for slot in part.material_slots:
                    mat = slot.material
                    if not mat or not mat.node_tree or mat in visited:
                        continue
                    visited.add(mat)
                    for node in mat.node_tree.nodes:
                        image = getattr(node, "image", None)
                        if not image or image.packed_files:
                            continue
                        match = lookup(image, key(Path(model).stem), dictionary)
                        if match and image.filepath != str(match):
                            if image.users > 1 and Path(bpy.path.abspath(image.filepath)).is_file():
                                image = node.image = image.copy()
                            image.filepath_raw = str(match)
                            image.reload()
    missing, found = [], 0
    for image in bpy.data.images:
        if image.source != "FILE" or not image.users or image.packed_files:
            continue
        path = Path(bpy.path.abspath(image.filepath, library=image.library))
        if plan["textures"] and not path.is_file() and image.library is None:
            replacement = lookup(image)
            if replacement:
                path = replacement
                image.filepath_raw = str(path)
                image.reload()
        if not path.is_file():
            missing.append(image.name)
            continue
        if not image.has_data:
            image.reload()
        if image.size[0] == 0:
            missing.append(image.name)
            continue
        found += 1
        if (path.is_relative_to(root) or path.is_relative_to(resources)) and image.library is None:
            image.filepath_raw = "//" + Path(os.path.relpath(path, root)).as_posix()
    return dict(missing_textures=missing, textures_found=found)
