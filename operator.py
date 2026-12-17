import json

import bpy

from . import jobs
from .common import get_addon_preferences, get_hashed_asset_name, show_warning_popup
from .rebuild import rebuild
from .selection import SCOPES
from .visibility import (GTA_SCENE_REBUILDER_OT_hide_non_entities_props,
                         GTA_SCENE_REBUILDER_OT_hide_non_ytyp_props,
                         GTA_SCENE_REBUILDER_OT_show_non_linked_props)


class RebuildJob(jobs.Job):
    def run(self, context):
        return (yield from rebuild(self, context, self.mode))


class GTA_SCENE_REBUILDER_OT_analyze(RebuildJob, bpy.types.Operator):
    bl_idname = "gta_scene_rebuilder.analyze"
    bl_label = mode = "Analyze Scene"
    bl_description = "Preview Rebuild Props using the current selection and indexes without editing the scene"


class GTA_SCENE_REBUILDER_OT_copy_missing(bpy.types.Operator):
    bl_idname = "gta_scene_rebuilder.copy_missing"
    bl_label = "Copy missing names"
    bl_description = "Copy all missing prop names from the latest report, one per line"

    def execute(self, context):
        missing = json.loads(context.window_manager.gsr_report or "{}").get("missing", [])
        if not missing:
            return {"CANCELLED"}
        context.window_manager.clipboard = "\n".join(missing)
        self.report({"INFO"}, f"Copied {len(missing)} names")
        return {"FINISHED"}


class GTA_SCENE_REBUILDER_OT_rebuild_props(RebuildJob, bpy.types.Operator):
    bl_idname = "gta_scene_rebuilder.rebuild_props"
    bl_label = "Rebuild props"
    bl_description = "Link missing YTYP entities using scene objects and indexed libraries"
    bl_options = {"UNDO"}
    mode = "Rebuild Props"


class GTA_SCENE_REBUILDER_OT_rebuild_scene(RebuildJob, bpy.types.Operator):
    bl_idname = "gta_scene_rebuilder.rebuild_scene"
    bl_label = "Rebuild scene"
    bl_description = "Resolve imported GTA names and rebuild the scene"
    bl_options = {"UNDO"}

    directory: bpy.props.StringProperty(subtype="DIR_PATH")
    mode = "Rebuild Scene"


class GTA_SCENE_REBUILDER_OT_find_missing_props(RebuildJob, bpy.types.Operator):
    bl_idname = "gta_scene_rebuilder.find_missing_props"
    bl_label = "Find Missing Props Here..."
    bl_description = "Scan a folder and import props matching non-linked YTYP entities"
    bl_options = {"UNDO"}

    directory: bpy.props.StringProperty(subtype='DIR_PATH')
    mode = "Find Missing Props"


class GTA_SCENE_REBUILDER_OT_rebuild_scene_help(bpy.types.Operator):
    bl_idname = "gta_scene_rebuilder.rebuild_scene_help"
    bl_label = "Rebuild Scene Help"
    bl_description = "Explain which folder to select and how existing objects are linked"

    def execute(self, context):
        show_warning_popup(
            context,
            "Specify the project folder from which the import was performed through Sollumz to resolve prop names from hashes and correctly and automatically place entities.",
        )
        return {"FINISHED"}


class GTA_SCENE_REBUILDER_OT_rebuild_props_help(bpy.types.Operator):
    bl_idname = "gta_scene_rebuilder.rebuild_props_help"
    bl_label = "Rebuild Props Help"
    bl_description = "Explain how indexed libraries supply missing props"

    def execute(self, context):
        show_warning_popup(
            context,
            "Searches for props in your libraries specified in the settings, restores the original name if it is hashed, links them to entities and places them correctly. This may take some time.",
        )
        return {"FINISHED"}



classes = (
    GTA_SCENE_REBUILDER_OT_analyze,
    GTA_SCENE_REBUILDER_OT_copy_missing,
    GTA_SCENE_REBUILDER_OT_rebuild_scene,
    GTA_SCENE_REBUILDER_OT_rebuild_props,
    GTA_SCENE_REBUILDER_OT_rebuild_scene_help,
    GTA_SCENE_REBUILDER_OT_rebuild_props_help,
    GTA_SCENE_REBUILDER_OT_hide_non_ytyp_props,
    GTA_SCENE_REBUILDER_OT_hide_non_entities_props,
    GTA_SCENE_REBUILDER_OT_show_non_linked_props,
    GTA_SCENE_REBUILDER_OT_find_missing_props,
)



def register():
    wm = bpy.types.WindowManager
    wm.gsr_scope = bpy.props.EnumProperty(name="Scope", items=SCOPES, options={"SKIP_SAVE"},
        description="Choose which entities to analyze or rebuild. Visibility tools affect the entire scene")
    wm.gsr_report = bpy.props.StringProperty(options={"SKIP_SAVE"})
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
    del bpy.types.WindowManager.gsr_scope
    del bpy.types.WindowManager.gsr_report
