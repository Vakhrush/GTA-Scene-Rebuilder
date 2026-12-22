"""Run in a separate background Blender, passing an RPF, output folder and MLO index after --."""
import importlib
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import bpy
from mathutils import Vector, Quaternion

package = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(package.parent))
addon = importlib.import_module(package.name)
pipeline = addon.ui.pipeline
archive, folder, selection = sys.argv[sys.argv.index("--") + 1:]
prefs = bpy.context.preferences.addons["GTA_Scene_Rebuilder"].preferences
config = SimpleNamespace(**{name: getattr(prefs, name) for name in
    ("custom_props_path", "custom_props_index_file_path", "asset_library_path", "index_file_path")})
for name, value in addon.preferences.GTA_SCENE_REBUILDER_AddonPreferences.__annotations__.items():
    if name.startswith("rpf_"):
        setattr(config, name, value.keywords["default"])
config.rpf_separate_folder = True
config.rpf_projects = folder
config.rpf_open = False
config.rpf_target = "NEW"


def run(iterator):
    last = ""
    while True:
        try:
            _, message = next(iterator)
            if last != message:
                print("CHECK", message, flush=True)
                last = message
        except StopIteration as done:
            return done.value


if selection == "all":
    addon.ui.get_addon_preferences = lambda context: config
    addon.ui.register()
    try:
        assert bpy.ops.gta_scene_rebuilder.open_rpf(filepath=archive) == {"FINISHED"}
        first = Path(bpy.context.window_manager.gsr_rpf_result)
        results = json.loads((first.parents[1] / "results.json").read_text(encoding="utf8"))
        print("CHECK operator", first, flush=True)
    finally:
        addon.ui.unregister()
else:
    session = run(pipeline.scan(Path(archive), config))
    print("CHECK MLO", [session[2].label(i) for i in range(len(session[2].mlos))])
    results = run(pipeline.build(session, [int(selection)]))
for result in results:
    print("CHECK RESULT", result, flush=True)
    bpy.ops.wm.open_mainfile(filepath=result["blend"], load_ui=False, use_scripts=False)
    scene = bpy.context.scene
    mlo, = [a for y in scene.ytyps for a in y.archetypes if a.type == "sollumz_archetype_mlo"]
    assert mlo.asset and mlo.asset.parent is None
    entities = list(mlo.entities)
    objects = [e.linked_object for e in entities if e.linked_object]
    assert len(objects) == len(set(objects)) == result["counts"]["linked_entities"]
    report = json.loads(scene["gsr_import"])
    unlinked = [e.archetype_name for e in entities if not e.linked_object]
    assert sorted(unlinked) == sorted(e["prop"] for e in report["non_linked_entities"])
    assert all(name in report["unknown"] for name in unlinked if name.lower().startswith("hash_"))
    print("CHECK unresolved placements", unlinked)
    if Path(result["blend"]).stem == "ds_pharm_int":
        assert len(entities) == len(objects) == 54
    entities = [e for e in entities if e.linked_object]
    assert entities
    assert all((e.linked_object.location - Vector(e.position)).length < 0.001 for e in entities)
    assert all(abs(e.linked_object.matrix_basis.to_quaternion().dot(Quaternion(e.rotation))) > 0.9999
               for e in entities)
    assert all((e.linked_object.scale - Vector((e.scale_xy, e.scale_xy, e.scale_z))).length < 0.001
               for e in entities)
    assert all(any(part.type == "MESH" for part in [obj, *obj.children_recursive]) for obj in objects)
    assert sum(a.asset is None for y in scene.ytyps for a in y.archetypes) == len(report["non_linked_archetypes"])
    linked = [img for img in bpy.data.images if img.filepath.replace(chr(92), "/").startswith(
        ("//source/", "//../rpf/")) and img.users]
    assert len(linked) > 0
    assert all(Path(bpy.path.abspath(img.filepath)).is_file() and img.size[0] for img in linked)
    print("CHECK PASSED", len(linked), "local images", [room.timecycle for room in mlo.rooms])
