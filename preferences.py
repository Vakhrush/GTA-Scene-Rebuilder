from pathlib import Path

import bpy

from . import jobs
from .common import get_addon_preferences, iter_prop_files
from .indexes import STATUS, index_job, locations

DEFAULT_INDEX_FILE_PATH = str(Path(__file__).with_name("asset_index.json"))
DEFAULT_CUSTOM_PROPS_INDEX_FILE_PATH = str(Path(__file__).with_name("custom_props_index.json"))


class GTA_SCENE_REBUILDER_AddonPreferences(bpy.types.AddonPreferences):
    bl_idname = __package__ or "GTA_Scene_Rebuilder"

    preferences_tab: bpy.props.EnumProperty(
        name="Settings", description="Choose a settings category", default="LIBRARIES",
        options={"SKIP_SAVE"}, items=(
            ("LIBRARIES", "Libraries", "Configure GTA and custom prop libraries and their indexes"),
            ("RPF", "RPF Import", "Configure archive tools, project folders and import options"),
            ("INTERFACE", "Interface & Diagnostics", "Control the import report and debug output"),
        ))
    show_report: bpy.props.BoolProperty(
        name="Show Report in Add-on Panel", default=True,
        description="Show the collapsible analysis and rebuild report below Find Missing Props")
    show_non_linked_report: bpy.props.BoolProperty(
        name="Show Non-Linked Props Report in Add-on Panel", default=True,
        description="Show the latest scan below Show Non-Linked Props. Disable for console output only")
    show_rpf_report: bpy.props.BoolProperty(
        name="Show RPF Report in Add-on Panel", default=True,
        description="Show the collapsible report below Open .rpf without changing saved import data")

    rpf_codewalker: bpy.props.StringProperty(name="CodeWalker", subtype="DIR_PATH",
        description="Select the folder containing CodeWalker.Core.dll and SharpDX.Mathematics.dll",
        default=str(Path.home() / "Documents/Region/CodeWalker30_dev48"))
    rpf_game: bpy.props.StringProperty(name="GTA V Legacy", subtype="DIR_PATH",
        description="Select the folder containing GTA5.exe. CodeWalker loads keys from it if the initial archive scan fails",
        default=r"C:\Program Files\Epic Games\GTAV")
    rpf_separate_folder: bpy.props.BoolProperty(
        name="Save RPF projects in a separate folder", default=False,
        description="Use the selected project directory. When disabled, create a subfolder beside the saved .blend file for each import")
    # Keep the original boolean as storage for existing preferences and scripts.
    project_location: bpy.props.EnumProperty(
        name="Save RPF Files", description="Choose where to create a subfolder for each import",
        items=(("BLEND", "Beside the .blend File", "Create a subfolder next to the saved .blend file", 0),
               ("CUSTOM", "Separate Folder", "Create a subfolder in the selected project directory", 1)),
        get=lambda self: int(self.rpf_separate_folder),
        set=lambda self, value: setattr(self, "rpf_separate_folder", bool(value)))
    rpf_target: bpy.props.EnumProperty(
        name="Open RPF Projects", default="CURRENT",
        description="Choose which .blend file receives the imported content",
        items=(("CURRENT", "Current .blend File", "Import into the open project without replacing it"),
               ("NEW", "New .blend File", "Create a separate .blend file for each interior or model library")))
    rpf_separate_scenes: bpy.props.BoolProperty(
        name="Open each MLO in a separate scene", default=False,
        description="Create one scene per interior in the current project. When disabled, add each interior as a collection in the active scene")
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
    rpf_open: bpy.props.BoolProperty(name="Open the first file after import", default=True,
        description="Open the first generated .blend file when the import finishes")
    rpf_world: bpy.props.BoolProperty(name="World coordinates (single placement only)", default=False,
        description="Use world coordinates for a single YMAP placement. Otherwise keep local MLO coordinates")

    enable_debug_output: bpy.props.BoolProperty(
        name="Debug Mode",
        description="Enable selected diagnostic messages in the Blender console",
        default=False,
    )

    debug_indexes: bpy.props.BoolProperty(name="Library indexes", default=True,
        description="Log index loading and invalid or missing index files")
    debug_imports: bpy.props.BoolProperty(name="Asset imports", default=True,
        description="Log model imports and failures when loading library files")
    debug_links: bpy.props.BoolProperty(name="Entity linking", default=True,
        description="Show the source and number of instances for each archetype")
    debug_visibility: bpy.props.BoolProperty(name="Visibility", default=True,
        description="Log hidden hierarchies and moved object counts")
    debug_reports: bpy.props.BoolProperty(name="Analysis and rebuild reports", default=True,
        description="Print detailed analysis and rebuild results in the console")
    debug_errors: bpy.props.BoolProperty(name="Exception details", default=True,
        description="Print Python tracebacks for failed jobs. Error notifications remain visible")
    notify_success: bpy.props.BoolProperty(name="Completion notifications", default=True,
        description="Show status messages after successful operations. Warnings and errors stay visible")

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
        layout.row(align=True).prop(self, "preferences_tab", expand=True)
        jobs.draw_progress(layout)
        if self.preferences_tab == "INTERFACE":
            layout.prop(self, "show_report")
            layout.prop(self, "show_non_linked_report")
            layout.prop(self, "show_rpf_report")
            layout.prop(self, "notify_success")
            layout.prop(self, "enable_debug_output")
            if self.enable_debug_output:
                box = layout.box()
                box.label(text="Console messages")
                for category in ("indexes", "imports", "links", "visibility", "reports", "errors"):
                    box.prop(self, "debug_" + category)
        elif self.preferences_tab == "RPF":
            self.draw_rpf(layout)
        else:
            self.draw_libraries(layout)

    def draw_libraries(self, layout):
        layout.label(text="GTA Asset Library")
        layout.prop(self, "asset_library_path")
        layout.prop(self, "index_file_path")
        row = layout.row(align=True)
        row.operator("gta_scene_rebuilder.build_asset_index", text="Check and Build Index")
        row.operator("gta_scene_rebuilder.rebuild_asset_index", text="Rebuild Index")
        layout.separator()
        layout.label(text="Custom Props")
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
                if message != "Index rebuilt":
                    box.label(text=message)
                duplicates = metadata.get("duplicate_names", [])
                if duplicates:
                    box.label(text=f"{len(duplicates)} names with multiple sources", icon="INFO")
                    for name in duplicates[:3]:
                        box.label(text=name)

    def draw_rpf(self, layout):
        box = layout.box()
        box.label(text="RPF Import · GTA V Legacy")
        box.prop(self, "rpf_codewalker")
        box.prop(self, "rpf_game")
        box = layout.box()
        box.label(text="Project Location")
        box.label(text="Save RPF files")
        box.row().prop(self, "project_location", expand=True)
        if self.rpf_separate_folder:
            box.prop(self, "rpf_projects")
        box.operator("gta_scene_rebuilder.open_projects_folder", icon="FILE_FOLDER")
        box.separator()
        box.label(text="Open RPF projects in")
        box.row().prop(self, "rpf_target", expand=True)
        if self.rpf_target == "NEW":
            box.prop(self, "rpf_open")
        else:
            box.prop(self, "rpf_separate_scenes")
        box = layout.box()
        box.label(text="Import Options")
        for field in ("custom", "gta", "textures", "animations", "world"):
            box.prop(self, "rpf_" + field)


class GSR_OT_open_projects_folder(bpy.types.Operator):
    bl_idname = "gta_scene_rebuilder.open_projects_folder"
    bl_label = "Open projects folder"
    bl_description = "Open the configured RPF project directory or the current .blend folder"

    def execute(self, context):
        from .rpf.pipeline import project_directory
        try:
            path = project_directory(get_addon_preferences(context))
            path.mkdir(parents=True, exist_ok=True)
            return bpy.ops.wm.path_open(filepath=str(path))
        except (ValueError, OSError, RuntimeError) as exc:
            self.report({"WARNING"}, str(exc))
            return {"CANCELLED"}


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
    GSR_OT_open_projects_folder,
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
