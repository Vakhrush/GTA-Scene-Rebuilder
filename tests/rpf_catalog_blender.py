"""Archive matching tests for a factory-startup background Blender."""
import importlib
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root.parent))
addon = importlib.import_module(root.name)
catalog = addon.ui.pipeline.Catalog
prepare = addon.ui.pipeline.prepare
hashed = addon.common.get_hashed_asset_name


def entry(name, document=""):
    return dict(name=name, path="dlc.rpf/" + name, document=document, issue="")


items = [
    entry("office.ytyp", f"""<CMapTypes><archetypes><Item type="CMloArchetypeDef">
      <name>{hashed("office_col")}</name><assetName>{hashed("office_col")}</assetName>
      <rooms><Item><timecycleName>{hashed("office_night")}</timecycleName>
      <secondaryTimecycleName>hash_ABCDEF12</secondaryTimecycleName></Item></rooms>
      <entities><Item><archetypeName>{hashed("armchair")}</archetypeName></Item></entities>
      <entitySets><Item><entities><Item><archetypeName>{hashed("side_table")}</archetypeName>
      </Item></entities></Item></entitySets></Item></archetypes></CMapTypes>"""),
    entry("props.ytyp", f"""<CMapTypes><archetypes><Item type="CBaseArchetypeDef">
      <name>{hashed("armchair")}</name><assetName>{hashed("seat_mesh")}</assetName>
      <clipDictionary>{hashed("seat_anim")}</clipDictionary></Item></archetypes></CMapTypes>"""),
    entry("data.meta", '<Data><Setting name="office_night"/><Name>armchair</Name><Flags value="0xAAAAAAAA"/></Data>'),
    entry("office_col.ybn"), entry("seat_mesh.ydr"), entry("seat_anim.ycd", "<ClipDictionary/>"),
    entry("side_table.ydr"), entry("other.ydr"),
]
c = catalog(items)
with tempfile.TemporaryDirectory() as folder:
    plan = prepare(c, 0, Path(folder) / "scene", {})
    assert len(plan["imports"]) == 2
    assert len(plan["animations"]) == 1
    assert plan["resolved"][hashed("office_night")] == "office_night"
    assert plan["resolved"][hashed("armchair")] == "armchair"
    assert set(plan["unknown"]) == {"hash_ABCDEF12"}
    assert any(v.endswith("side_table.ydr") for v in plan["models"].values())
    assert not any(v.endswith("other.ydr") for v in plan["models"].values())
    c.names[addon.common.get_joaat_hash("office_night").lower()].add("other_candidate")
    assert c.resolve(hashed("office_night")) == hashed("office_night")
    try:
        catalog([entry("../escaped.ydr")])
    except ValueError:
        pass
    else:
        raise AssertionError("unsafe filename")
addon.register()
import bpy
wm = bpy.context.window_manager
wm.gsr_interiors.add()
wm.gsr_interiors.add()
assert bpy.ops.gta_scene_rebuilder.toggle_interiors(select=False) == {"FINISHED"}
assert not any(i.selected for i in wm.gsr_interiors)
assert bpy.ops.gta_scene_rebuilder.toggle_interiors(select=True) == {"FINISHED"}
assert all(i.selected for i in wm.gsr_interiors)
addon.unregister()
directory = addon.ui.pipeline.project_directory
with tempfile.TemporaryDirectory() as folder:
    prefs = SimpleNamespace(rpf_separate_folder=True, rpf_projects=folder)
    assert directory(prefs) == Path(folder).resolve()
    prefs.rpf_separate_folder = False
    prefs.rpf_projects = ""
    assert not bpy.data.is_saved
    try:
        directory(prefs)
    except ValueError as exc:
        assert ".blend" in str(exc) and "RPF" in str(exc)
    else:
        raise AssertionError("Unsaved project accepted")
    project = Path(folder) / "scene.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(project))
    assert directory(prefs).resolve() == project.parent.resolve()
print("CHECK RPF output modes passed")
print("CHECK catalog, aliases, entity sets, timecycles, collisions and UI passed")
