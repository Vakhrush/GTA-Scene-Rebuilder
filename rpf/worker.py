"""Run in a separate Blender process. Never clear the interactive Blender scene."""
from importlib import import_module
import importlib.util
import json
from pathlib import Path
import sys
import traceback
from types import SimpleNamespace

import bpy


def bootstrap():
    package = Path(__file__).resolve().parents[1]
    spec = importlib.util.spec_from_file_location("gsr_rpf_worker", package / "__init__.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def progress(message):
    print("GSR", message, flush=True)
    (root / "cache/progress.txt").write_text(message, encoding="utf8")


def executed(operator, **settings):
    if "FINISHED" not in operator("EXEC_DEFAULT", **settings):
        raise RuntimeError(f"Operator {operator.idname()} did not finish.")


def empty_scene(name):
    scene = bpy.data.scenes.new(name)
    bpy.context.window.scene = scene
    for old in list(bpy.data.scenes):
        if old != scene:
            bpy.data.scenes.remove(old)
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    bpy.data.orphans_purge(do_local_ids=True, do_linked_ids=True, do_recursive=True)
    return scene


def import_container(path, scene):
    operator = bpy.ops.sollumz.import_assets
    if path.suffix == ".ybn":
        before = {obj.as_pointer() for obj in scene.objects}
        executed(operator, directory=str(path.parent), files=[{"name": path.name}])
        if not any(obj.as_pointer() not in before and obj.parent is None for obj in scene.objects):
            raise RuntimeError(f"Sollumz could not create collision geometry from {path.name}.")
    else:
        before = len(scene.ytyps)
        executed(operator, directory=str(path.parent), files=[{"name": path.name}],
                 use_custom_settings=True, ytyp_mlo_instance_entities=False)
        if len(scene.ytyps) != before + 1:
            raise RuntimeError(f"Sollumz could not import the YTYP file {path.name}.")


def report_links(scene):
    archetypes, entities = [], []
    totals = {"ytyps": len(scene.ytyps), "mlo_archetypes": 0, "entities": 0, "linked_entities": 0}
    for ytyp_index, ytyp in enumerate(scene.ytyps):
        for arch_index, arch in enumerate(ytyp.archetypes):
            location = {"ytyp": ytyp.name, "ytyp_index": ytyp_index,
                        "archetype": arch.name, "archetype_index": arch_index}
            if arch.type == "sollumz_archetype_mlo":
                totals["mlo_archetypes"] += 1
            if arch.asset is None:
                archetypes.append(location)
            for index, entity in enumerate(arch.entities):
                totals["entities"] += 1
                if entity.linked_object is None:
                    entities.append({**location, "entity_index": index, "prop": entity.archetype_name})
                else:
                    totals["linked_entities"] += 1
    return {"counts": totals, "non_linked_archetypes": archetypes, "non_linked_entities": entities}



def set_asset(arch, obj):
    # Sollumz updates dictionary strings on assignment. Keep the YTYP values.
    fields = ("asset_name", "asset_type", "texture_dictionary", "drawable_dictionary",
              "physics_dictionary", "clip_dictionary")
    original = {k: getattr(arch, k) for k in fields if hasattr(arch, k)}
    arch.asset = obj
    for k, value in original.items():
        if getattr(arch, k) != value:
            setattr(arch, k, value)


def build(plan, addon):
    from gsr_rpf_worker.rpf.catalog import key
    from gsr_rpf_worker.rpf.textures import restore_images
    from gsr_rpf_worker.objects import (ensure_scene_collection, PROPS_RPF_COLLECTION_NAME, import_custom_prop,
                                        bind_entity, duplicate_hierarchy)
    from gsr_rpf_worker.rebuild import rebuild
    from gsr_rpf_worker.indexes import read_index
    from gsr_rpf_worker.common import get_addon_preferences
    context = bpy.context
    sollumz = next((a.module for a in context.preferences.addons if a.module.endswith(".sollumz")), "sollumz")
    if not import_module(sollumz + ".dependencies").IS_SZIO_NATIVE_AVAILABLE:
        raise RuntimeError("Enable Sollumz native szio support for binary assets")
    prefs = SimpleNamespace(**plan["paths"]) if "paths" in plan else get_addon_preferences(context)
    if not hasattr(context.window_manager, "gsr_report"):
        bpy.types.WindowManager.gsr_report = bpy.props.StringProperty()
    warnings = plan["warnings"]
    scene = empty_scene(plan["name"])
    if "batches" in plan:
        from gsr_rpf_worker.rpf.library import build_library
        return build_library(root, plan, progress)
    progress("Importing collision and archetypes")
    import_container(root / plan["bound"], scene)
    collision = next(o for o in scene.objects if o.parent is None)
    for path in plan["imports"]:
        import_container(root / path, scene)
        expected = plan.get("ytyp_sizes", {}).get(path)
        actual = len(scene.ytyps[-1].archetypes)
        if expected is not None and actual != expected:
            raise RuntimeError(f"Incomplete Sollumz import of {path}: {actual} of {expected} archetypes")
    arcs = [a for y in scene.ytyps for a in y.archetypes]
    mlo, = [a for a in arcs if a.type == "sollumz_archetype_mlo" and key(a.name) == plan["mlo_key"]]
    set_asset(mlo, collision)
    props = None
    imported, used = {}, set()
    groups = {}
    for e in mlo.entities:
        groups.setdefault(key(e.archetype_name), []).append(e)
    counts = {}
    for i, (h, entities) in enumerate(groups.items()):
        asset = plan["assets"].get(h, h)
        relative = plan["models"].get(asset) or plan["models"].get(h)
        if not relative:
            continue
        progress(f"Archive models {i + 1}/{len(groups)}")
        if relative not in imported:
            if props is None:
                props = ensure_scene_collection(context, PROPS_RPF_COLLECTION_NAME)
            path = (root / relative).resolve()
            imported[relative] = import_custom_prop(path, path.stem, props, context)
        template = imported[relative]
        if not template:
            warnings.append(f"Could not load {relative}")
            continue
        for entity in entities:
            obj = duplicate_hierarchy(template, props) if template in used else template
            used.add(template)
            bind_entity(entity, obj)
    if props is not None and not props.objects and not props.children:
        bpy.data.collections.remove(props)
    counts["Archive"] = len([e for e in mlo.entities if e.linked_object])
    for custom, label in ((True, "Custom"), (False, "GTA")):
        if not plan[label.lower()] or all(e.linked_object for e in mlo.entities):
            continue
        progress(f"Linking {label} library")
        records, hashes, _, error = read_index(prefs, custom)
        if error:
            warnings.append(label + ": " + error)
            continue
        for e in mlo.entities:
            if e.linked_object is None and key(e.archetype_name) in hashes:
                e.archetype_name = hashes[key(e.archetype_name)]
        libs = ({}, records) if custom else (records, {})
        for _ in rebuild(SimpleNamespace(), context, "Rebuild Props", libraries=libs, interior=mlo):
            pass
        counts[label] = json.loads(context.window_manager.gsr_report)["counts"].get("Linked", 0)

    links = {key(e.archetype_name): e.linked_object for e in mlo.entities if e.linked_object}
    for arc in arcs:
        if arc.type != "sollumz_archetype_mlo" and key(arc.name) in links:
            set_asset(arc, links[key(arc.name)])
    for path in plan["collisions"]:
        try:
            import_container(root / path, scene)
        except RuntimeError as exc:
            warnings.append(str(exc))
    animations = []
    for relative in plan["animations"] if plan.get("animations_enabled", True) else ():
        try:
            before = set(scene.objects)
            executed(bpy.ops.sollumz.import_assets, directory=str((root / relative).parent),
                     files=[{"name": Path(relative).name}])
            if set(scene.objects) - before:
                animations.append(relative)
            else:
                warnings.append(f"No clips created for {relative}")
        except RuntimeError as exc:
            warnings.append(str(exc))
    progress("Resolving textures")
    textures = restore_images(root, plan, mlo)
    if plan.get("world"):
        if len(plan["placements"]) == 1:
            from mathutils import Matrix, Quaternion
            placement = plan["placements"][0]
            xyz = tuple(float(placement["position"][axis]) for axis in "xyz")
            rotation = Quaternion(tuple(float(placement["rotation"][axis]) for axis in "wxyz"))
            transform = Matrix.Translation(xyz) @ rotation.to_matrix().to_4x4()
            context.view_layer.update()
            for obj in scene.objects:
                if obj.parent is None:
                    obj.matrix_world = transform @ obj.matrix_world
        else:
            warnings.append("No unique YMAP placement. Kept local coordinates.")
    info = report_links(scene)
    info["ytyp_sources"] = [plan["ytyp_sources"][file] for file in plan["imports"]]
    info.update(archive=plan["archive"], files=len(plan["files"]), sources=counts, animations=animations,
                **textures, warnings=warnings,
                unknown=plan["unknown"], resolved=plan["resolved"], placements=plan["placements"])
    info["counts"].update(rooms=len(mlo.rooms), portals=len(mlo.portals), entity_sets=len(mlo.entity_sets))
    scene["gsr_import"] = json.dumps(info, ensure_ascii=False)
    progress("Saving project")
    executed(bpy.ops.wm.save_as_mainfile, filepath=str(root / (plan["name"] + ".blend")), relative_remap=False)
    (root / "reports/import.json").write_text(json.dumps(info, indent=2, ensure_ascii=False), encoding="utf8")
    print("GSR_RESULT", info["counts"], counts, flush=True)


if __name__ == "__main__":
    path = Path(sys.argv[sys.argv.index("--") + 1])
    root = path.parent.parent
    (root / "reports").mkdir(exist_ok=True)
    try:
        build(json.loads(path.read_text(encoding="utf8")), bootstrap())
    except Exception:
        (root / "reports/error.txt").write_text(traceback.format_exc(), encoding="utf8")
        raise
