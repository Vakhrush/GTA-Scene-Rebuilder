"""Run with Sollumz and generated MLO .blend paths after --."""
import importlib
import json
from pathlib import Path
import sys
import os
import tempfile
from types import SimpleNamespace

import bpy

package = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(package.parent))
addon = importlib.import_module(package.name)
results = [dict(blend=str(Path(p).resolve()), unknown=0) for p in sys.argv[sys.argv.index("--")+1:]]
context = bpy.context
initial = context.scene
old = set(initial.objects)
operator = SimpleNamespace(changed=False)


def check(scene):
    report = json.loads(scene["gsr_import"])
    counts = report["counts"]
    origins = report.get("ytyp_sources", [])
    assert len(origins) == len(set(origins))
    if origins:
        assert len(origins) == counts["ytyps"]
    entities = [e for y in scene.ytyps for a in y.archetypes for e in a.entities]
    links = [e.linked_object for e in entities if e.linked_object]
    print("CHECK", scene.name, len(entities), len(links), flush=True)
    assert len(entities) == counts["entities"] and len(links) == counts["linked_entities"]
    objects = set(scene.objects)
    assert links and set(links) <= objects
    assert (Path(scene["gsr_project_folder"]) / "reports/import.log").is_file()


with tempfile.TemporaryDirectory() as tmp:
    project = str(Path(tmp) / "current.blend")
    bpy.ops.wm.save_as_mainfile(filepath=project)
    addon.ui.display(context, results, dict(current=False, auto_open=True), operator)
    assert not operator.changed and context.scene == initial and len(bpy.data.scenes) == 1
    separate = bool(os.getenv("TEST_SEPARATE_SCENES"))
    if not separate:
        initial.ytyps.add().name = "Existing"
    previous = set(initial.collection.children)
    addon.ui.display(context, results, dict(current=True, auto_open=True, separate_scenes=separate), operator)
    assert operator.changed and bpy.data.filepath == project
    if separate:
        assert context.scene != initial and set(initial.objects) == old
        assert len(bpy.data.scenes) == 1 + len(results)
        names = [s.name for s in bpy.data.scenes if s != initial]
    else:
        assert context.scene == initial and old <= set(initial.objects)
        assert len(bpy.data.scenes) == 1 and initial.ytyps[0].name == "Existing"
        assert len(set(initial.collection.children)-previous) == len(results)
        assert len(json.loads(initial["gsr_import"])["folders"]) == len(results)
        names = [initial.name]
    for name in names:
        check(bpy.data.scenes[name])
    bpy.ops.wm.save_as_mainfile(filepath=project)
    bpy.ops.wm.open_mainfile(filepath=project, load_ui=False)
    for name in names:
        check(bpy.data.scenes[name])
    print("PASS current project and reopen")
