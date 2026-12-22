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
      <clipDictionary>{hashed("seat_anim")}</clipDictionary></Item>
      <Item type="CBaseArchetypeDef"><name>unused_prop</name></Item></archetypes></CMapTypes>"""),
    entry("data.meta", '<Data><Setting name="office_night"/><Name>armchair</Name><Flags value="0xAAAAAAAA"/></Data>'),
    entry("office_col.ybn"), entry("seat_mesh.ydr"), entry("seat_anim.ycd", "<ClipDictionary/>"),
    entry("side_table.ydr"), entry("other.ydr"),
]
c = catalog(items)
with tempfile.TemporaryDirectory() as folder:
    plan = prepare(c, 0, Path(folder) / "scene", {})
    assert len(plan["imports"]) == 2
    assert sorted(plan["ytyp_sizes"].values()) == [1, 2]
    assert "unused_prop" in (Path(plan["output"]) / plan["imports"][1]).read_text(encoding="utf8")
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
import json
from types import SimpleNamespace


class ReportBox:
    def row(self, **kwargs):
        return self

    def prop(self, *args, **kwargs):
        pass

    def __init__(self):
        self.lines = []

    def box(self):
        return self

    def label(self, text, **kwargs):
        self.lines.append(text)

    def operator(self, name, **kwargs):
        self.lines.append(name)
        return SimpleNamespace()


info = dict(counts=dict(entities=608, linked_entities=601, rooms=4, portals=12, entity_sets=3),
            sources=dict(Archive=433, Custom=141, GTA=27), animations=[], warnings=[], resolved={},
            non_linked_archetypes=[], non_linked_entities=[{}]*7, textures_found=41,
            missing_textures=[], unknown={})
assert not bpy.context.window_manager.gsr_show_rpf_report
bpy.context.window_manager.gsr_show_rpf_report = True
for missing in (7, 0):
    info["counts"]["linked_entities"] = 608 - missing
    info["non_linked_entities"] = [{}] * missing
    box = ReportBox()
    addon.ui.draw(box, SimpleNamespace(window_manager=bpy.context.window_manager,
                                       scene={"gsr_import": json.dumps(info)}))
    assert ("Unlinked entities 7" in box.lines) == bool(missing)
    assert ("gta_scene_rebuilder.copy_rpf_issues" in box.lines) == bool(missing)
    assert "Textures 41" in box.lines and not any(" 0" in line for line in box.lines)
    bpy.context.window_manager.gsr_show_rpf_report = False
    collapsed = ReportBox()
    addon.ui.draw(collapsed, SimpleNamespace(window_manager=bpy.context.window_manager,
                                             scene={"gsr_import": json.dumps(info)}))
    assert collapsed.lines == ["gta_scene_rebuilder.close_report"]
    bpy.context.window_manager.gsr_show_rpf_report = True
wm = bpy.context.window_manager
unknown = {}
for file in ("first.ytyp", "second.ytyp", "first.ytyp"):
    addon.ui.merge_unknown(unknown, {"hash_11111111": dict(
        fields=[file + " / timecycleName"], candidates=[file])})
assert len(unknown["hash_11111111"]["candidates"]) == 2
assert len(unknown["hash_11111111"]["fields"]) == 2
for n, field in enumerate(("props.ytyp / assetName", "_manifest.ymf / Item", "fan.ycd / Hash")):
    addon.ui.merge_unknown(unknown, {str(n): dict(fields=[field])})
assert [v["priority"] for v in unknown.values()] == ["High", "High", "Medium", "Info"]
box = ReportBox()
addon.ui.draw_hashes(box, SimpleNamespace(window_manager=wm, region=SimpleNamespace(width=600),
                                          preferences=bpy.context.preferences), unknown)
assert "first.ytyp / timecycleName" in box.lines and "second.ytyp / timecycleName" in box.lines
assert "fan.ycd / Hash" not in box.lines and box.lines.count("hash_11111111") == 1
with tempfile.TemporaryDirectory() as tmp:
    folders = [Path(tmp) / f"MLO-{i}" for i in range(2)]
    for i, path in enumerate(folders):
        (path / "reports").mkdir(parents=True)
        legacy = dict(archive="test.rpf", unknown={"hash_A": {"fields": [f"{i}.ytyp / timecycleName"]}})
        (path / "reports/import.json").write_text(json.dumps(legacy), encoding="utf8")
    raw = json.dumps(dict(legacy, folders=list(map(str, folders))))
    recovered = addon.ui.report_for_display(raw)["unknown"]["hash_A"]
    assert set(recovered["fields"]) == {"0.ytyp / timecycleName", "1.ytyp / timecycleName"}
    assert recovered["category"] == "Timecycles"
print("CHECK hash priorities, merged sources, UI and legacy recovery passed")
wm.gsr_interiors.add()
wm.gsr_interiors.add()
assert bpy.ops.gta_scene_rebuilder.toggle_interiors(select=False) == {"FINISHED"}
assert not any(i.selected for i in wm.gsr_interiors)
assert bpy.ops.gta_scene_rebuilder.toggle_interiors(select=True) == {"FINISHED"}
assert all(i.selected for i in wm.gsr_interiors)
entry_prefs = bpy.context.preferences.addons.new()
entry_prefs.module = addon.__name__
settings = entry_prefs.preferences
assert settings.rpf_target == "CURRENT" and settings.project_location == "BLEND"
assert not settings.rpf_separate_scenes
settings.rpf_separate_scenes = True
assert settings.rpf_separate_scenes and settings.rpf_target == "CURRENT"
settings.project_location = "CUSTOM"
assert settings.rpf_separate_folder and settings.rpf_target == "CURRENT"
settings.rpf_target = "NEW"
settings.rpf_separate_folder = False
assert settings.project_location == "BLEND" and settings.rpf_target == "NEW"
bpy.context.preferences.addons.remove(entry_prefs)
addon.unregister()
directory = addon.ui.pipeline.project_directory
defaults = addon.preferences.GTA_SCENE_REBUILDER_AddonPreferences.__annotations__
assert defaults["rpf_separate_folder"].keywords["default"] is False
assert defaults["rpf_target"].keywords["default"] == "CURRENT"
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
    bpy.ops.wm.open_mainfile(filepath=str(project))
    assert directory(prefs).resolve() == project.parent.resolve()
print("CHECK RPF output modes passed")
print("CHECK catalog, aliases, entity sets, timecycles, collisions and UI passed")
