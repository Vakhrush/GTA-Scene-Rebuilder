import json

import bpy

from . import jobs
from .rpf import ui


class GTA_SCENE_REBUILDER_PT_viewport_panel(bpy.types.Panel):
    bl_idname = "GTA_SCENE_REBUILDER_PT_viewport_panel"
    bl_label = "GTA Scene Rebuilder"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "GTA Tools"

    def draw(self, context):
        wm = context.window_manager
        jobs.draw_progress(self.layout)
        layout = self.layout.column()
        layout.operator_context = "INVOKE_DEFAULT"
        layout.enabled = jobs.active is None
        ui.draw(layout, context)
        layout.separator()
        layout.prop(wm, "gsr_scope")
        layout.operator("gta_scene_rebuilder.analyze", icon="VIEWZOOM")
        row = layout.row(align=True)
        row.operator(
            "gta_scene_rebuilder.rebuild_scene",
            text="Rebuild scene",
            icon="OUTLINER_OB_GROUP_INSTANCE",
        )
        row.operator(
            "gta_scene_rebuilder.rebuild_scene_help",
            text="",
            icon="QUESTION",
        )
        row = layout.row(align=True)
        row.operator(
            "gta_scene_rebuilder.rebuild_props",
            text="Rebuild props",
            icon="OUTLINER_OB_GROUP_INSTANCE",
        )
        row.operator(
            "gta_scene_rebuilder.rebuild_props_help",
            text="",
            icon="QUESTION",
        )
        layout.operator("gta_scene_rebuilder.find_missing_props", icon="FILE_FOLDER")
        if wm.gsr_report:
            data = json.loads(wm.gsr_report)
            box = layout.box()
            box.label(text=data["title"] + " · " + data["scope"].lower())
            for name, value in data["counts"].items():
                row = box.row()
                row.label(text=name)
                row.label(text=str(value))
            for message in data["warnings"]:
                box.label(text=message, icon="ERROR")
            if data["missing"]:
                for name in data["missing"][:5]:
                    box.label(text=name)
                box.operator("gta_scene_rebuilder.copy_missing", icon="COPYDOWN")
        layout = layout.box()
        layout.label(text="Entire scene")
        layout.operator(
            "gta_scene_rebuilder.hide_non_ytyp_props",
            text="Hide non-YTYP props",
            icon="HIDE_ON",
        )
        layout.operator(
            "gta_scene_rebuilder.hide_non_entities_props",
            text="Hide non-entities props",
            icon="HIDE_ON",
        )
        layout.operator(
            "gta_scene_rebuilder.show_non_linked_props",
            text="Show Non-Linked Props",
            icon="INFO",
        )



classes = (
    GTA_SCENE_REBUILDER_PT_viewport_panel,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
