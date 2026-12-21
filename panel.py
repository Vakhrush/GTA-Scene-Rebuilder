import json

import bpy

from . import jobs, visibility, reports
from .common import get_addon_preferences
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
        prefs = get_addon_preferences(context)
        if wm.gsr_report and reports.visible("SCENE") and (not prefs or prefs.show_report):
            draw_report(layout.box(), wm)
        main = layout
        layout = main.box()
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
        report = visibility.last_report
        if report and reports.visible("LINKS") and report[0] == context.scene.session_uid and (not prefs or prefs.show_non_linked_report):
            draw_non_linked(layout.box(), wm, report)
        main.separator()
        archive = main.box()
        archive.scale_y = 1.15
        archive.operator("gta_scene_rebuilder.open_rpf", icon="FILE_FOLDER")
        ui.draw_error(main, context)
        if reports.visible("RPF") and (not prefs or prefs.show_rpf_report):
            ui.draw(main, context)


def draw_non_linked(box, wm, report):
    reports.header(box, wm, "gsr_non_linked_expanded", "LINKS")
    if not wm.gsr_non_linked_expanded:
        return
    _, assets, entities, details = report
    if not details:
        box.label(text="All links present", icon="CHECKMARK")
        return
    for label, group in (("Missing assets", assets), ("Unlinked entities", entities)):
        if group:
            box.label(text=f"{label} · {sum(group.values())}", icon="ERROR")
            for name, count in group.most_common(5):
                box.label(text=f"{count} × {name}" if count > 1 else name)
            if len(group) > 5:
                box.label(text=f"{len(group) - 5} more names")
    box.operator("gta_scene_rebuilder.copy_non_linked", icon="COPYDOWN")


class GSR_OT_copy_non_linked(bpy.types.Operator):
    bl_idname = "gta_scene_rebuilder.copy_non_linked"
    bl_label = "Copy full report"
    bl_description = "Copy all missing links with YTYP, archetype and entity indices"

    def execute(self, context):
        report = visibility.last_report
        if not report or report[0] != context.scene.session_uid or not report[3]:
            return {"CANCELLED"}
        context.window_manager.clipboard = report[3]
        return {"FINISHED"}


def draw_report(box, wm):
    reports.header(box, wm, "gsr_report_expanded", "SCENE")
    if not wm.gsr_report_expanded:
        return
    data = json.loads(wm.gsr_report)
    box.label(text=data["title"] + " · " + data["scope"].lower())
    for name, value in data["counts"].items():
        if not value and name != "Entities":
            continue
        row = box.row()
        row.label(text=name)
        row.label(text=str(value))
    for message in data["warnings"]:
        box.label(text=message, icon="ERROR")
    if data["missing"]:
        for name in data["missing"][:5]:
            box.label(text=name)
        box.operator("gta_scene_rebuilder.copy_missing", icon="COPYDOWN")


classes = (
    reports.GSR_OT_close_report,
    GSR_OT_copy_non_linked,
    GTA_SCENE_REBUILDER_PT_viewport_panel,
)


def register():
    bpy.app.handlers.load_post.append(reports.reset)
    bpy.types.WindowManager.gsr_non_linked_expanded = bpy.props.BoolProperty(
        name="Non-Linked Props Report", default=False, options={"SKIP_SAVE"},
        description="Expand or collapse the latest scan of the entire scene")
    bpy.types.WindowManager.gsr_report_expanded = bpy.props.BoolProperty(
        name="Scene Report", default=False, options={"SKIP_SAVE"},
        description="Expand or collapse the latest analysis or rebuild report")
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    bpy.app.handlers.load_post.remove(reports.reset)
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
    del bpy.types.WindowManager.gsr_report_expanded
    del bpy.types.WindowManager.gsr_non_linked_expanded
