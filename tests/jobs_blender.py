"""Blender --background --factory-startup --python-exit-code 1 --python tests/jobs_blender.py"""
import importlib
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace

import bpy

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root.parent))
addon = importlib.import_module(root.name)
addon.register()
jobs, indexes = addon.jobs, addon.indexes

for name in ("props_rpf", "props_rpf.001", "custom_props.001", "props_gta.001"):
    group = bpy.data.collections.new(name)
    bpy.context.scene.collection.children.link(group)
    obj = bpy.data.objects.new("Test template", None)
    group.objects.link(obj)
    assert addon.objects.prop_destination(bpy.context, obj) == group
    bpy.data.objects.remove(obj, do_unlink=True)
    bpy.data.collections.remove(group)
assert "props_gta" not in bpy.data.collections
print("CHECK prop destinations passed")


def drain(generator):
    while True:
        try:
            next(generator)
        except StopIteration as done:
            return done.value


with tempfile.TemporaryDirectory() as folder:
    path = Path(folder)
    prefs = SimpleNamespace(custom_props_path=folder, custom_props_index_file_path=str(path / "props.json"),
                            asset_library_path=folder, index_file_path=str(path / "assets.json"))
    model = path / "chair.ydr.xml"
    model.touch()
    (path / "chair.ybn").touch()
    assert drain(indexes.index_job(prefs, True, False)) == "Index rebuilt"
    first = indexes.read_index(prefs, True)[0]
    assert indexes.read_index(prefs, True)[2]["duplicate_names"] == ["chair"]
    assert first == {"chair": str(model.resolve())}, (first, model, indexes.read_index(prefs, True)[3])
    assert first is indexes.read_index(prefs, True)[0]
    assert drain(indexes.index_job(prefs, True, False)) == "Up to date"
    model.write_text("test")
    (path / "chair.ybn").unlink()
    (path / "desk.ydr").touch()
    assert "1 missing, 1 new, 1 modified" in drain(indexes.index_job(prefs, True, False))
    assert "desk" not in first
    old = Path(prefs.custom_props_index_file_path).read_bytes()
    task = indexes.index_job(prefs, True, True)
    for _, label in task:
        if label == "Saving index":
            task.close()
            break
    assert old == Path(prefs.custom_props_index_file_path).read_bytes()
    drain(indexes.index_job(prefs, True, True))
    assert "desk" in indexes.read_index(prefs, True)[0]
    Path(prefs.custom_props_index_file_path).write_bytes(old)
    assert "desk" not in indexes.read_index(prefs, True)[0]
    cube = bpy.data.objects["Cube"]
    cube.asset_mark()
    bpy.data.libraries.write(str(path / "library.blend"), {cube})
    drain(indexes.index_job(prefs, False, True))
    assets = indexes.read_index(prefs, False)[0]
    assert "cube" in assets
    assert addon.objects.append_batch(assets["cube"]["blend"], [assets["cube"]])["Cube"]
    print("CHECK indexes passed")


class SampleJob(jobs.Job):
    def report(self, level, message):
        self.message = message


context = bpy.context
for changed in (False, True):
    job = SampleJob()
    job.wm = context.window_manager
    job.timer = job.wm.event_timer_add(0.02, window=context.window)
    job.wm.progress_begin(0, 100)
    job.task = (item for item in [(0.2, "step"), (0.3, "next")])
    job.scene = context.scene
    job.changed = changed
    jobs.active = job
    assert job.advance(context, 0) == {"RUNNING_MODAL"}
    assert job.progress == (0.2, "step")
    assert job.modal(context, SimpleNamespace(type="ESC")) == ({"FINISHED"} if changed else {"CANCELLED"})
    assert jobs.active is None and job.timer is None
    assert ("Ctrl+Z" in job.message) == changed
print("CHECK cancel passed")
addon.unregister()
addon.register()
addon.unregister()
print("CHECK registration passed")
