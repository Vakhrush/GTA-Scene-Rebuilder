from collections import defaultdict
from pathlib import Path

import bpy

from .catalog import key


def restore_images(root, plan, mlo):
    by_name = defaultdict(list)
    for path in (root / "source/textures").rglob("*.dds"):
        by_name[path.name.casefold()].append(path)
    if plan["textures"]:
        for entity in mlo.entities if mlo else ():
            dictionary = plan["dictionaries"].get(key(entity.archetype_name))
            obj = entity.linked_object
            if not obj or not dictionary:
                continue
            for part in (obj, *obj.children_recursive):
                for slot in part.material_slots:
                    mat = slot.material
                    if not mat or not mat.node_tree:
                        continue
                    for node in mat.node_tree.nodes:
                        image = getattr(node, "image", None)
                        if not image or image.packed_files:
                            continue
                        candidates = by_name[Path(image.filepath).name.casefold()]
                        match = [p for p in candidates if key(p.parent.name) == dictionary]
                        if len(match) == 1 and image.filepath != str(match[0]):
                            if len(candidates) > 1 and image.users > 1:
                                image = node.image = image.copy()
                            image.filepath_raw = str(match[0])
                            image.reload()
        bpy.ops.sollumz.find_missing_textures(directory=str(root / "source"))
    missing, found = [], 0
    for image in bpy.data.images:
        if image.source != "FILE" or not image.users or image.packed_files:
            continue
        path = Path(bpy.path.abspath(image.filepath, library=image.library))
        if not path.is_file():
            missing.append(image.name)
            continue
        if not image.has_data:
            image.reload()
        if image.size[0] == 0:
            missing.append(image.name)
            continue
        found += 1
        if path.is_relative_to(root) and image.library is None:
            image.filepath_raw = "//" + path.relative_to(root).as_posix()
    return dict(missing_textures=missing, textures_found=found)
