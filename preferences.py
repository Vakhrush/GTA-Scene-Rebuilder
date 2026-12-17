from pathlib import Path

import bpy

from . import jobs
from .common import get_addon_preferences, iter_prop_files
from .indexes import STATUS, index_job, locations

DEFAULT_INDEX_FILE_PATH = str(Path(__file__).with_name("asset_index.json"))
DEFAULT_CUSTOM_PROPS_INDEX_FILE_PATH = str(Path(__file__).with_name("custom_props_index.json"))


class GTA_SCENE_REBUILDER_AddonPreferences(bpy.types.AddonPreferences):
    bl_idname = __package__ or "GTA_Scene_Rebuilder"

    rpf_codewalker: bpy.props.StringProperty(name="CodeWalker", subtype="DIR_PATH",
        description="Select the folder containing CodeWalker.Core.dll and SharpDX.Mathematics.dll",
        default=str(Path.home() / "Documents/Region/CodeWalker30_dev48"))
    rpf_game: bpy.props.StringProperty(name="GTA V Legacy", subtype="DIR_PATH",
        description="Select the folder containing GTA5.exe. CodeWalker loads keys from it if the initial archive scan fails",
        default=r"C:\Program Files\Epic Games\GTAV")
    rpf_separate_folder: bpy.props.BoolProperty(
        name="Save RPF projects in a separate folder", default=True,
        description="When disabled, save each RPF project next to the current .blend file")
    rpf_projects: bpy.props.StringProperty(name="Project directory", subtype="DIR_PATH",
        description="Create a new folder here for each archive, including scenes, textures and reports",
        default=str(Path.home() / "Documents/GTA Scene Rebuilder/Projects"))
    rpf_gta: bpy.props.BoolProperty(name="Use GTA library", default=True,
        description="Search the GTA library for props still missing after checking the archive and custom library")
    rpf_custom: bpy.props.BoolProperty(name="Use custom library", default=True,
        description="Search custom props for models missing from the archive before trying the GTA library")
    rpf_textures: bpy.props.BoolProperty(name="Restore missing textures", default=True,
        description="Match images to YTD dictionaries and search extracted files for missing textures")
    rpf_animations: bpy.props.BoolProperty(name="Import animation dictionaries", default=True,
        description="Import referenced YCD clips when CodeWalker can convert them to XML")
    rpf_open: bpy.props.BoolProperty(name="Open first project after import", default=True,
        description="Open the first selected interior after all projects finish building")
    rpf_world: bpy.props.BoolProperty(name="World coordinates (single placement only)", default=False,
        description="Use world coordinates for a single YMAP placement. Otherwise keep local MLO coordinates")

    enable_debug_output: bpy.props.BoolProperty(
        name="Debug Mode",
        description="Show extra status messages while developing the addon",
        default=False,
    )

    asset_library_path: bpy.props.StringProperty(
        name="Asset Library Path",
        description="Folder to scan recursively for Blender asset library .blend files",
        subtype="DIR_PATH",
        default="",
    )

    index_file_path: bpy.props.StringProperty(
        name="Index File Path",
        description="JSON file used to store the Asset Library object index",
        subtype="FILE_PATH",
        default=DEFAULT_INDEX_FILE_PATH,
    )

    custom_props_path: bpy.props.StringProperty(
        name="Custom Props Path",
        description="Folder to scan recursively for custom prop files",
        subtype="DIR_PATH",
        default="",
    )

    custom_props_index_file_path: bpy.props.StringProperty(
        name="Custom Props Index File Path",
        description="JSON file used to store the Custom Props index",
        subtype="FILE_PATH",
        default=DEFAULT_CUSTOM_PROPS_INDEX_FILE_PATH,
    )

    def draw(self, context):
        layout = self.layout
        layout.operator_context = "INVOKE_DEFAULT"
        layout.prop(self, "asset_library_path")
        layout.prop(self, "index_file_path")
        row = layout.row(align=True)
        row.operator("gta_scene_rebuilder.build_asset_index", text="Check and Build Index")
        row.operator("gta_scene_rebuilder.rebuild_asset_index", text="Rebuild Index")
        layout.separator()
        layout.prop(self, "custom_props_path")
        layout.prop(self, "custom_props_index_file_path")
        row = layout.row(align=True)
        row.operator("gta_scene_rebuilder.build_custom_props_index", text="Check and Build Custom Props Index")
        row.operator("gta_scene_rebuilder.rebuild_custom_props_index", text="Rebuild Custom Props Index")
        for custom, label in ((False, "GTA"), (True, "Custom")):
            status = STATUS.get(custom)
            if status and status[:2] == locations(self, custom)[:2]:
                _, _, message, metadata = status
                box = layout.box()
                box.label(text=f"{label} · {metadata.get('asset_count', '?')} assets · {metadata.get('build_time', '-')}")
                box.label(text=message)
                duplicates = metadata.get("duplicate_names", [])
                if duplicates:
                    box.label(text=f"{len(duplicates)} names with multiple sources", icon="INFO")
                    for name in duplicates[:3]:
                        box.label(text=name)
        jobs.draw_progress(layout)
        layout.prop(self, "enable_debug_output")
        box = layout.box()
        box.label(text="RPF Import · GTA V Legacy")
        box.prop(self, "rpf_codewalker")
        box.prop(self, "rpf_game")
        box.prop(self, "rpf_separate_folder")
        if self.rpf_separate_folder:
            box.prop(self, "rpf_projects")
        for field in ("custom", "gta", "textures", "animations", "world", "open"):
            box.prop(self, "rpf_" + field)
        box.label(text="Source files and textures stay in the project folder.")


class IndexJob(jobs.Job):
    def run(self, context):
        prefs = get_addon_preferences(context)
        if not prefs:
            raise ValueError("Scene Rebuilder preferences unavailable")
        return (yield from index_job(prefs, self.custom, self.force))


class GTA_SCENE_REBUILDER_OT_build_asset_index(IndexJob, bpy.types.Operator):
    bl_idname = "gta_scene_rebuilder.build_asset_index"
    bl_label = "Check and Build GTA Scene Rebuilder Asset Index"
    bl_description = "Check for changes in the GTA library and create the index if missing"
    custom = False
    force = False


class GTA_SCENE_REBUILDER_OT_rebuild_asset_index(IndexJob, bpy.types.Operator):
    bl_idname = "gta_scene_rebuilder.rebuild_asset_index"
    bl_label = "Rebuild GTA Scene Rebuilder Asset Index"
    bl_description = "Rescan all .blend files and replace the GTA asset index"
    custom = False
    force = True


class GTA_SCENE_REBUILDER_OT_build_custom_props_index(IndexJob, bpy.types.Operator):
    bl_idname = "gta_scene_rebuilder.build_custom_props_index"
    bl_label = "Check and Build GTA Scene Rebuilder Custom Props Index"
    bl_description = "Check for changes in the custom library and create the index if missing"
    custom = True
    force = False


class GTA_SCENE_REBUILDER_OT_rebuild_custom_props_index(IndexJob, bpy.types.Operator):
    bl_idname = "gta_scene_rebuilder.rebuild_custom_props_index"
    bl_label = "Rebuild GTA Scene Rebuilder Custom Props Index"
    bl_description = "Rescan the custom prop folder and replace its index"
    custom = True
    force = True


classes = (
    GTA_SCENE_REBUILDER_OT_build_asset_index,
    GTA_SCENE_REBUILDER_OT_rebuild_asset_index,
    GTA_SCENE_REBUILDER_OT_build_custom_props_index,
    GTA_SCENE_REBUILDER_OT_rebuild_custom_props_index,
    GTA_SCENE_REBUILDER_AddonPreferences,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
