import json
from pathlib import Path

import bpy

from .. import jobs
from ..common import get_addon_preferences
from ..indexes import absolute
from . import pipeline

_pending = None


def display(context, results, auto_open):
    first = results[0]["blend"]
    context.window_manager.gsr_rpf_result = first
    if auto_open and not bpy.app.background:
        def open_result():
            # Blender's invoke path handles the save/discard/cancel dialog.
            bpy.ops.wm.open_mainfile("INVOKE_DEFAULT", filepath=first, display_file_selector=False,
                                     load_ui=False, use_scripts=False)
        bpy.app.timers.register(open_result, first_interval=0.2)
    return f"{len(results)} project(s) · {sum(i['unknown'] for i in results)} unresolved hashes · {first}"


def assemble(context, session, indices):
    results = yield from pipeline.build(session, indices)
    return display(context, results, session[1]["auto_open"])


class GSR_PG_interior(bpy.types.PropertyGroup):
    selected: bpy.props.BoolProperty(default=True,
        description="Build this interior as a separate .blend project")
    index: bpy.props.IntProperty()


class GSR_UL_interiors(bpy.types.UIList):
    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        layout.prop(item, "selected", text=item.name)


class GSR_OT_toggle_interiors(bpy.types.Operator):
    bl_idname = "gta_scene_rebuilder.toggle_interiors"
    bl_label = "Select interiors"
    bl_description = "Change the selection for all interiors"
    select: bpy.props.BoolProperty()

    @classmethod
    def description(cls, context, properties):
        return "Select every interior for import" if properties.select else "Clear all interior checkboxes"

    def execute(self, context):
        for item in context.window_manager.gsr_interiors:
            item.selected = self.select
        return {"FINISHED"}


class GSR_OT_choose_interiors(jobs.Job, bpy.types.Operator):
    poll_process = True
    bl_idname = "gta_scene_rebuilder.choose_interiors"
    bl_label = "Build selected interiors"
    bl_description = "Create a separate project for each checked interior"

    def invoke(self, context, event):
        if not _pending:
            return {"CANCELLED"}
        self.interactive = True
        catalog = _pending[2]
        items = context.window_manager.gsr_interiors
        items.clear()
        for i in range(len(catalog.mlos)):
            item = items.add()
            item.index = i
            item.name = catalog.label(i)
        return context.window_manager.invoke_props_dialog(self, width=510)

    def draw(self, context):
        self.layout.label(text="One project per MLO. The first selected project opens automatically." if
                          _pending[1]["auto_open"] else "One project per MLO")
        wm = context.window_manager
        self.layout.template_list("GSR_UL_interiors", "", wm, "gsr_interiors", wm, "gsr_active_interior",
                                  rows=min(10, len(wm.gsr_interiors)))
        row = self.layout.row(align=True)
        row.operator("gta_scene_rebuilder.toggle_interiors", text="Select all").select = True
        row.operator("gta_scene_rebuilder.toggle_interiors", text="Clear all").select = False

    def cancel(self, context):
        global _pending
        _pending = None
        super().cancel(context)

    def run(self, context):
        global _pending
        session, _pending = _pending, None
        indices = [item.index for item in context.window_manager.gsr_interiors if item.selected]
        if not session or not indices:
            raise ValueError("Choose at least one MLO")
        return (yield from assemble(context, session, indices))


class GSR_OT_open_rpf(jobs.Job, bpy.types.Operator):
    poll_process = True
    bl_idname = "gta_scene_rebuilder.open_rpf"
    bl_label = "Open .rpf"
    bl_description = "Build a separate Blender project from a GTA V Legacy archive"
    filepath: bpy.props.StringProperty(subtype="FILE_PATH")
    filter_glob: bpy.props.StringProperty(default="*.rpf", options={"HIDDEN"})

    def invoke(self, context, event):
        try:
            pipeline.project_directory(get_addon_preferences(context))
        except ValueError as exc:
            self.report({"WARNING"}, str(exc))
            return {"CANCELLED"}
        self.interactive = True
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def run(self, context):
        global _pending
        if not hasattr(context.scene, "ytyps"):
            raise ValueError("Enable Sollumz before opening an RPF")
        session = yield from pipeline.scan(absolute(self.filepath), get_addon_preferences(context))
        count = len(session[2].mlos)
        if count > 1 and not bpy.app.background:
            _pending = session
            def choose():
                bpy.ops.gta_scene_rebuilder.choose_interiors("INVOKE_DEFAULT")
            bpy.app.timers.register(choose, first_interval=0.1)
            return f"Found {count} interiors"
        return (yield from assemble(context, session, list(range(count))))


class GSR_OT_copy_issues(bpy.types.Operator):
    bl_idname = "gta_scene_rebuilder.copy_rpf_issues"
    bl_label = "Copy missing resources and hashes"
    bl_description = "Copy missing resources, unresolved hashes and warnings as JSON"

    def execute(self, context):
        info = json.loads(context.scene["gsr_import"])
        keys = ("unknown", "non_linked_entities", "non_linked_archetypes", "missing_textures", "warnings")
        context.window_manager.clipboard = json.dumps({k: info[k] for k in keys}, indent=2, ensure_ascii=False)
        return {"FINISHED"}


def draw(layout, context):
    box = layout.box()
    box.scale_y = 1.15
    box.operator("gta_scene_rebuilder.open_rpf", icon="FILE_FOLDER")
    result = context.window_manager.gsr_rpf_result
    if result and result != bpy.data.filepath:
        box.operator("wm.path_open", text="Last import folder").filepath = str(Path(result).parents[1])
    if not context.scene.get("gsr_import"):
        return
    info = json.loads(context.scene["gsr_import"])
    counts = info["counts"]
    box.label(text=f"Entities {counts['linked_entities']}/{counts['entities']} · Rooms {counts['rooms']} · Portals {counts['portals']}")
    box.label(text=f"Entity sets {counts['entity_sets']} · Missing assets {len(info['non_linked_archetypes'])}")
    box.label(text=" · ".join(f"{k} {v}" for k, v in info["sources"].items()))
    box.label(text=f"Textures {info['textures_found']} · Missing {len(info['missing_textures'])}")
    box.label(text=f"Animations {len(info['animations'])} · Warnings {len(info['warnings'])}")
    box.label(text=f"Resolved hashes {len(info['resolved'])}")
    if info["unknown"]:
        box.label(text=f"Unresolved hashes {len(info['unknown'])}", icon="ERROR")
        for h, detail in sorted(info["unknown"].items(), key=lambda x: "timecycle" not in str(x).lower())[:4]:
            box.label(text=h + " · " + detail["fields"][0].split(" / ")[-1])
    box.operator("gta_scene_rebuilder.copy_rpf_issues", icon="COPYDOWN")
    box.operator("wm.path_open", text="Project folder").filepath = bpy.path.abspath("//")
    box.operator("wm.path_open", text="Import log").filepath = bpy.path.abspath("//reports/import.log")


classes = (GSR_PG_interior, GSR_UL_interiors, GSR_OT_toggle_interiors, GSR_OT_choose_interiors,
           GSR_OT_open_rpf, GSR_OT_copy_issues)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.WindowManager.gsr_rpf_result = bpy.props.StringProperty(options={"SKIP_SAVE"})
    bpy.types.WindowManager.gsr_interiors = bpy.props.CollectionProperty(type=GSR_PG_interior, options={"SKIP_SAVE"})
    bpy.types.WindowManager.gsr_active_interior = bpy.props.IntProperty(options={"SKIP_SAVE"})


def unregister():
    global _pending
    _pending = None
    del bpy.types.WindowManager.gsr_rpf_result
    del bpy.types.WindowManager.gsr_interiors
    del bpy.types.WindowManager.gsr_active_interior
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
