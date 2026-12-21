"""Background factory-startup tests for non-MLO planning and visible diagnostics."""
from pathlib import Path
import importlib
import tempfile
import sys
import bpy

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root.parent))
addon = importlib.import_module(root.name)
library = importlib.import_module(root.name + ".rpf.library")
Catalog = addon.ui.pipeline.Catalog


def catalog(paths):
    return Catalog([dict(name=p.split("/")[-1], path=p, issue="", document="") for p in paths])


with tempfile.TemporaryDirectory() as folder:
    config = dict(archive="cars.rpf")
    paths = ["x64/a/car.yft", "x64/a/car_hi.yft", "x64/a/car.ytd",
             "x64/a/car+hi.ytd", "x64/b/car.yft", "x64/a/vehicles.meta"]
    plan = library.plan_library(Path(folder), config, catalog(paths))
    assert len(plan["files"]) == 6
    assert len(plan["batches"]) == 2
    assert all(files == ["car.yft"] for _, files in plan["batches"])
    assert len({str(Path(i["file"]).parent) for i in plan["files"][:4]}) == 1
    try:
        library.plan_library(Path(folder), config, catalog(["textures.ytd"]))
    except ValueError as exc:
        assert ".ytd: 1" in str(exc)
    else:
        raise AssertionError("An archive with only textures should give a reason")

addon.register()
try:
    wm = bpy.context.window_manager
    assert bpy.ops.gta_scene_rebuilder.open_rpf(filepath="absent.rpf") == {"CANCELLED"}
    assert "Sollumz" in wm.gsr_archive_error
    bpy.ops.gta_scene_rebuilder.dismiss_archive_error()
    assert not wm.gsr_archive_error
finally:
    addon.unregister()
print("PASS paired vehicle fragments, archive paths, empty model set, errors and dismissal")
