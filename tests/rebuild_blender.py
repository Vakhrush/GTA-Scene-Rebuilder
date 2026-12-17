"""Run with Blender in background on test/test.blend with Sollumz enabled. Never saves."""
import importlib.util
import sys
import json
import tempfile
from pathlib import Path

import bpy
from mathutils import Quaternion

root = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("gsr_project", root / "__init__.py")
addon = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = addon
spec.loader.exec_module(addon)
installed = sys.modules.get("GTA_Scene_Rebuilder")
if installed:
    installed.operator.unregister()
addon.operator.register()
ops = bpy.ops.gta_scene_rebuilder
scene = bpy.context.scene
entities = [e for y in scene.ytyps for a in y.archetypes for e in a.entities]
print("CHECK", addon.bl_info["version"], len(scene.objects),
      [(e.archetype_name, getattr(e.linked_object, "name", None)) for e in entities])
assert len(entities) >= 3


def snapshot():
    return [(e.linked_object.name, tuple(map(tuple, e.linked_object.matrix_basis))) for e in entities
            if e.linked_object]


wm = bpy.context.window_manager
before = snapshot(), len(scene.objects)
assert ops.analyze() == {"FINISHED"}
assert before == (snapshot(), len(scene.objects))
assert json.loads(wm.gsr_report)["counts"]["Unlinked"] == 1
wm.gsr_scope = "YTYP"
assert ops.analyze() == {"FINISHED"}
assert json.loads(wm.gsr_report)["counts"]["Entities"] == 2
wm.gsr_scope = "ALL"

original = [(e, e.linked_object, e.linked_object.matrix_basis.copy()) for e in entities if e.linked_object]
assert ops.rebuild_props() == {"FINISHED"}
print("CHECK after", len(scene.objects), [e.linked_object.name if e.linked_object else None for e in entities])
assert all(e.linked_object for e in entities)
assert all(e.linked_object == obj and obj.matrix_basis == mat for e, obj, mat in original)
state = snapshot(), len(scene.objects)
assert ops.rebuild_props() == {"FINISHED"}
assert state == (snapshot(), len(scene.objects))
print("CHECK repeat passed")


def make_root(name):
    obj = bpy.data.objects.new(name, None)
    scene.collection.objects.link(obj)
    return obj


with tempfile.TemporaryDirectory() as folder:
    for suffix in (".ytd", ".ybn", ".ydr.xml"):
        (Path(folder) / ("gsr_test" + suffix)).touch()
    assert [(n, p.name) for n, p in addon.preferences.iter_prop_files(Path(folder))] == [
        ("gsr_test", "gsr_test.ydr.xml")]
    for name, rebuild in (("gsr_props", ops.rebuild_props), ("gsr_test", ops.rebuild_scene)):
        kwargs = {"directory": folder} if name == "gsr_test" else {}
        used = make_root(name)
        free = make_root(name)
        make_root(name + "_child").parent = used
        used.location = (9, 8, 7)
        free.rotation_mode = "QUATERNION"
        for i, e in enumerate(entities[:3]):
            e.archetype_name = name
            e.linked_object = used if i == 0 else None
            e.position = (i, 2, 3)
            e.rotation = Quaternion((0, 0, 1), 0.75)
            e.scale_xy = 1.5
            e.scale_z = 0.5
        if kwargs:
            entities[1].archetype_name = addon.operator.get_hashed_asset_name(name)
        count = len(scene.objects)
        assert rebuild(**kwargs) == {"FINISHED"}
        a, b, c = entities[:3]
        assert a.linked_object == used and tuple(used.location) == (9, 8, 7)
        assert b.linked_object == free and c.linked_object not in (used, free)
        assert len(scene.objects) == count + 2 and len(c.linked_object.children) == 1
        for e in (b, c):
            obj = e.linked_object
            assert tuple(obj.scale) == (1.5, 1.5, 0.5)
            assert tuple(obj.location) == tuple(e.position)
            assert abs(obj.matrix_basis.to_quaternion().dot(e.rotation)) > 0.99999
        state = snapshot(), len(scene.objects)
        assert rebuild(**kwargs) == {"FINISHED"}
        assert state == (snapshot(), len(scene.objects))
        print("CHECK", name, "passed")
# Resolve a conflict without moving the original owner.
first, other, third = entities[:3]
other.linked_object = first.linked_object
owner = first.linked_object
count = len(scene.objects)
assert ops.analyze() == {"FINISHED"}
assert json.loads(wm.gsr_report)["counts"]["Conflicts"] == 1
assert other.linked_object == owner and len(scene.objects) == count
assert ops.rebuild_props() == {"FINISHED"}
assert first.linked_object == owner and other.linked_object != owner
assert json.loads(wm.gsr_report)["counts"]["Conflicts fixed"] == 1
print("CHECK conflict passed")

other.archetype_name = "gsr_nonexistent_xyz"
other.linked_object = None
assert ops.analyze() == {"FINISHED"}
assert json.loads(wm.gsr_report)["missing"] == ["gsr_nonexistent_xyz"]
other.linked_object = make_root(other.archetype_name)

prefs = addon.operator.get_addon_preferences(bpy.context)
if prefs and prefs.custom_props_path:
    e = entities[0]
    e.linked_object = None
    e.archetype_name = "reg_int_prop_armchair"
    e.scale_xy, e.scale_z = 1.25, 0.75
    assert ops.find_missing_props(directory=prefs.custom_props_path) == {"FINISHED"}
    assert e.linked_object and tuple(e.linked_object.scale) == (1.25, 1.25, 0.75)
    print("CHECK find missing passed")

# Background Blender needs explicit undo checkpoints.
e = entities[0]
e.linked_object = None
e.archetype_name = "gsr_undo"
obj = make_root("gsr_undo")
obj.location = (7, 8, 9)
bpy.ops.ed.undo_push(message="Before rebuild")
assert ops.rebuild_props() == {"FINISHED"}
assert e.linked_object == obj
assert tuple(obj.location) != (7, 8, 9)
bpy.ops.ed.undo_push(message="After rebuild")
assert bpy.ops.ed.undo() == {"FINISHED"}
restored = next(e for y in bpy.context.scene.ytyps for a in y.archetypes for e in a.entities
                if e.archetype_name == "gsr_undo")
assert restored.linked_object is None
assert tuple(bpy.context.scene.objects["gsr_undo"].location) == (7, 8, 9)
print("CHECK undo passed")

scene = bpy.context.scene
wm = bpy.context.window_manager
ytyp = scene.ytyps[scene.ytyp_index]
arc = ytyp.new_archetype("sollumz_archetype_mlo")
room = arc.new_room()
arc.new_entity()
arc.new_entity()
arc.entities[0].attached_room_id = str(room.id)
reserved = make_root("gsr_shared")
for e in arc.entities:
    e.archetype_name = "gsr_shared"
    e.linked_object = reserved
arc.entities.select(1)
for scope, expected in (("MLO", 2), ("SELECTED", 1), ("ROOM", 1)):
    wm.gsr_scope = scope
    assert ops.analyze() == {"FINISHED"}, scope
    report = json.loads(wm.gsr_report)
    assert report["counts"]["Entities"] == expected, report
    assert report["counts"]["Conflicts"] == 1, report
    print("CHECK scope", scope, "passed")
assert ops.rebuild_props() == {"FINISHED"}
assert arc.entities[1].linked_object == reserved
assert arc.entities[0].linked_object != reserved
print("CHECK out-of-scope owner preserved")

addon.operator.unregister()
if installed:
    installed.operator.register()
print("CHECK PASS")
