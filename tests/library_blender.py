"""Run in background Blender with Sollumz. Arguments: archive and output root."""
import importlib
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import bpy

package = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(package.parent))
addon = importlib.import_module(package.name)
archive, folder, *options = sys.argv[sys.argv.index("--")+1:]
config = SimpleNamespace(**{field: prop.keywords["default"] for field,prop in
    addon.preferences.GTA_SCENE_REBUILDER_AddonPreferences.__annotations__.items() if "default" in prop.keywords})
config.rpf_separate_folder = True
if "--new" in options:
    config.rpf_target = "NEW"
config.rpf_projects = folder
prefs = bpy.context.preferences.addons["GTA_Scene_Rebuilder"].preferences
config.custom_props_path = prefs.custom_props_path
config.custom_props_index_file_path = prefs.custom_props_index_file_path
addon.ui.get_addon_preferences = lambda ctx: config
if "--sample" in options:
    original_scan = addon.ui.pipeline.scan
    def scan_sample(*args):
        root, settings, catalog = yield from original_scan(*args)
        catalog.entries = [entry for entry in catalog.entries if
                           entry["name"].lower().startswith(("reg_int_prop_electricbox_1.", "reg_int_prop_exting_"))]
        return root, settings, catalog
    addon.ui.pipeline.scan = scan_sample
installed = sys.modules.get("GTA_Scene_Rebuilder")
if installed:
    installed.ui.unregister()
addon.ui.register()
def check():
    scene = bpy.context.scene
    if "--sample" in options:
        duplicate = bpy.data.collections.new("RPF · 1region_int_props")
        scene.collection.children.link(duplicate)
    old = set(scene.objects)
    collections = set(scene.collection.children)
    path = bpy.data.filepath
    status = bpy.ops.gta_scene_rebuilder.open_rpf(filepath=archive)
    if "--failure" in options:
        assert status == {"CANCELLED"}
        assert bpy.context.window_manager.gsr_archive_error
        assert old == set(scene.objects) and collections == set(scene.collection.children)
        print("CHECK failure", bpy.context.window_manager.gsr_archive_error)
        return
    assert status == {"FINISHED"}, status
    assert bpy.context.scene == scene and path == bpy.data.filepath and old <= set(scene.objects)
    if "--new" in options:
        assert old == set(scene.objects) and collections == set(scene.collection.children)
        output = Path(bpy.context.window_manager.gsr_rpf_result)
        assert output.is_file()
        with bpy.data.libraries.load(str(output)) as (source, dest):
            assert any(name.startswith("RPF · ") for name in source.collections)
        print("CHECK separate library", output)
        return
    new, = set(scene.collection.children) - collections
    assert set(new.objects) == set(scene.objects)-old
    assert new.library is None and all(o.library is None for o in new.objects)
    if "--sample" in options:
        assert duplicate.name != new.name and not duplicate.objects
    roots = [o for o in new.objects if o.parent is None]
    print("CHECK", new.name, len(roots), len(new.objects), bpy.context.window_manager.gsr_rpf_result)
    assert roots and any(o.type=="MESH" for o in new.objects)
    report = json.loads(bpy.context.window_manager.gsr_library_report)
    assert report["models"] == len(roots) and report["name"] == new.name
    if "1region_int_props" in archive:
        folder = Path(bpy.context.window_manager.gsr_rpf_result).parent
        details = json.loads((folder / "reports/import.json").read_text(encoding="utf8"))
        assert report["replacements"] == len(details["substitutions"])
        assert len(roots) == (5 if "--sample" in options else 406)
try:
    check()
finally:
    addon.ui.unregister()
    if installed:
        installed.ui.register()
