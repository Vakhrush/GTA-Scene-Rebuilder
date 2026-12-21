"""Session-only report visibility. Never change the saved import report."""
import bpy

_closed = set()


def show(kind):
    _closed.discard(kind)


def visible(kind):
    return kind not in _closed


def header(box, wm, prop, kind):
    row = box.row(align=True)
    row.prop(wm, prop, emboss=False, icon="TRIA_DOWN" if getattr(wm, prop) else "TRIA_RIGHT")
    row.operator("gta_scene_rebuilder.close_report", text="", icon="X", emboss=False).kind = kind


class GSR_OT_close_report(bpy.types.Operator):
    bl_idname = "gta_scene_rebuilder.close_report"
    bl_label = "Close report"
    bl_description = "Hide this report until the next scan, rebuild or import that generates it"
    kind: bpy.props.EnumProperty(items=[(k, k, "") for k in ("SCENE", "LINKS", "RPF")],
                                options={"HIDDEN", "SKIP_SAVE"})

    def execute(self, context):
        _closed.add(self.kind)
        for window in context.window_manager.windows:
            for area in window.screen.areas:
                if area.type == "VIEW_3D":
                    area.tag_redraw()
        return {"FINISHED"}


@bpy.app.handlers.persistent
def reset(_):
    _closed.clear()
