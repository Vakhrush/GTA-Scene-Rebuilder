bl_info = {
    "name": "GTA Scene Rebuilder",
    "author": "Bigbigdog",
    "version": (1, 4, 0),
    "blender": (5, 1, 0),
    "location": "View3D > Sidebar > GTA Tools",
    "description": "Searches for and correctly places props according to the YTYP file, restores prop names if they are hashed and the original names are available.",
    "doc_url": "https://github.com/Vakhrush/GTA-Scene-Rebuilder",
    "category": "3D View",
}

if __package__:
    from . import operator, panel, preferences
    from .rpf import ui
else:
    import importlib.util
    import sys
    from pathlib import Path

    spec = importlib.util.spec_from_file_location("GTA_Scene_Rebuilder", Path(__file__))
    package = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = package
    spec.loader.exec_module(package)
    preferences, operator, ui, panel = package.modules


modules = (preferences, operator, ui, panel)


def register():
    for module in modules:
        module.register()


def unregister():
    for module in reversed(modules):
        module.unregister()


if __name__ == "__main__":
    register()
