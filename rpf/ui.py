import json
import textwrap
from pathlib import Path

import bpy

from .. import jobs, reports
from ..common import get_addon_preferences
from ..indexes import absolute
from . import pipeline
from .catalog import key as asset_key
from .worker import set_asset
from .hash_report import GROUPS, categorize, merge_unknown, report_for_display

_pending = None


class ArchiveJob(jobs.Job):
    poll_process = True

    def execute(self, context):
        context.window_manager.gsr_archive_error = ""
        return super().execute(context)

    def finish(self, context, message, stopped=False):
        if stopped and message != "Stopped":
            message = message.strip() or f"Failed during {self.progress[1]}"
            context.window_manager.gsr_archive_error = message
        return super().finish(context, message, stopped)


def open_generated_file(first, config):
    if not config["current"] and config["auto_open"] and not bpy.app.background:
        def open_result():
            bpy.ops.wm.open_mainfile("INVOKE_DEFAULT", filepath=first, display_file_selector=False,
                                     load_ui=False, use_scripts=False)
        bpy.app.timers.register(open_result, first_interval=0.2)


def merge_interior(target, source, folder, combined):
    info = json.loads(source["gsr_import"])
    offset = len(target.ytyps)
    origins = info.get("ytyp_sources", [])
    previous = (combined or {}).get("ytyp_sources", [])
    indices = {}
    group = bpy.data.collections.new(source.name)
    try:
        for child in source.collection.children:
            group.children.link(child)
        for obj in source.collection.objects:
            group.objects.link(obj)
        # Copy stored Sollumz properties, including nested collections and ID
        # pointers, without firing selection callbacks on the active scene.
        for i, ytyp in enumerate(source.ytyps):
            # A single source file may itself contain several MLOs. In that
            # case each worker needs its own MLO, but the scene needs one YTYP.
            if i < len(origins) and origins[i] in previous:
                index = offset - len(previous) + previous.index(origins[i])
                dst = target.ytyps[index]
                if [(a.name, len(a.entities)) for a in dst.archetypes] != [
                        (a.name, len(a.entities)) for a in ytyp.archetypes]:
                    raise ValueError(f"Inconsistent YTYP definitions for {ytyp.name}")
                indices[i] = index
                for old, new in zip(dst.archetypes, ytyp.archetypes):
                    if new.asset and not old.asset:
                        set_asset(old, new.asset)
                    for entity, incoming in zip(old.entities, new.entities):
                        if incoming.linked_object and not entity.linked_object:
                            entity.linked_object = incoming.linked_object
                continue
            indices[i] = len(target.ytyps)
            dst = target.ytyps.add()
            for key, value in ytyp.items():
                dst[key] = value
        group["gsr_project_folder"] = str(folder)
        target.collection.children.link(group)
    except Exception:
        while len(target.ytyps) > offset:
            target.ytyps.remove(len(target.ytyps) - 1)
        bpy.data.collections.remove(group)
        raise
    for key in ("non_linked_archetypes", "non_linked_entities"):
        for item in info[key]:
            if "ytyp_index" in item:
                item["ytyp_index"] = indices[item["ytyp_index"]]
    if combined is None:
        categorize(info["unknown"])
        combined = info
        combined["folders"] = []
    else:
        combined["ytyp_sources"] = list(dict.fromkeys(previous + origins))
        for key in ("counts", "sources"):
            for name, count in info[key].items():
                combined[key][name] = combined[key].get(name, 0) + count
        for key in ("files", "textures_found"):
            combined[key] += info[key]
        merge_unknown(combined["unknown"], info["unknown"])
        combined["resolved"].update(info["resolved"])
        for key in ("animations", "placements", "non_linked_archetypes", "non_linked_entities",
                    "missing_textures", "warnings"):
            combined[key].extend(info[key])
    combined["folders"].append(str(folder))
    target["gsr_import"] = json.dumps(combined, ensure_ascii=False)
    target["gsr_project_folder"] = combined["folders"][0]
    return combined


def reconcile_assets(scene, start, report):
    # Only inspect this import. Existing user YTYPs may contain edited assets.
    arcs = [(i, j, a) for i, y in enumerate(scene.ytyps) if i >= start
            for j, a in enumerate(y.archetypes)]
    links = {}
    for _, _, arc in arcs:
        for entity in arc.entities:
            if entity.linked_object:
                links.setdefault(asset_key(entity.archetype_name), entity.linked_object)
    for _, _, arc in arcs:
        if arc.asset is None and arc.type != "sollumz_archetype_mlo":
            obj = links.get(asset_key(arc.name))
            if obj:
                set_asset(arc, obj)
    report["non_linked_archetypes"] = [
        dict(ytyp=scene.ytyps[i].name, ytyp_index=i, archetype=arc.name, archetype_index=j)
        for i, j, arc in arcs if not arc.asset]
    entities = [(i, j, a, n, e) for i, j, a in arcs for n, e in enumerate(a.entities)]
    report["non_linked_entities"] = [
        dict(ytyp=scene.ytyps[i].name, ytyp_index=i, archetype=a.name, archetype_index=j,
             entity_index=n, prop=e.archetype_name)
        for i, j, a, n, e in entities if not e.linked_object]
    report["counts"].update(ytyps=len(scene.ytyps) - start, entities=len(entities),
                            linked_entities=len(entities) - len(report["non_linked_entities"]),
                            mlo_archetypes=sum(a.type == "sollumz_archetype_mlo" for _, _, a in arcs))
    scene["gsr_import"] = json.dumps(report, ensure_ascii=False)


def display(context, results, config, operator):
    if config["current"]:
        imported = []
        combined = None
        target = context.scene
        start = len(target.ytyps)
        for result in results:
            path = result["blend"]
            with bpy.data.libraries.load(path, link=False) as (source, dest):
                if len(source.scenes) != 1:
                    raise ValueError(f"Expected one interior scene in {path}")
                dest.scenes = list(source.scenes)
            scene = dest.scenes[0]
            if scene is None:
                raise RuntimeError(f"Could not add the scene from {path}")
            operator.changed = True
            if config.get("separate_scenes"):
                scene["gsr_project_folder"] = str(Path(path).parent)
                imported.append(scene)
            else:
                try:
                    combined = merge_interior(target, scene, Path(path).parent, combined)
                finally:
                    bpy.data.scenes.remove(scene)
        if imported:
            context.window.scene = imported[0]
        elif combined:
            reconcile_assets(target, start, combined)
    reports.show("RPF")
    context.window_manager.gsr_library_report = ""
    first = results[0]["blend"]
    context.window_manager.gsr_rpf_result = first
    if config["current"]:
        if not imported:
            return f"Added {len(results)} interior collection(s) to the active scene"
        return f"Added {len(imported)} interior scene(s) to the current .blend file"
    open_generated_file(first, config)
    return f"{len(results)} project(s) · {sum(i['unknown'] for i in results)} unresolved hashes · {first}"


def assemble(context, session, indices, operator):
    results = yield from pipeline.build(session, indices)
    if session[1]["current"]:
        yield 0.99, "Adding interiors to the current .blend file"
    return display(context, results, session[1], operator)


class GSR_PG_interior(bpy.types.PropertyGroup):
    selected: bpy.props.BoolProperty(default=True,
        description="Include this interior in the import")
    index: bpy.props.IntProperty(options={"HIDDEN"})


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


class GSR_OT_choose_interiors(ArchiveJob, bpy.types.Operator):
    bl_options = {"UNDO"}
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
        config = _pending[1]
        label = "One new .blend file per MLO"
        if config["current"]:
            label = ("One scene per MLO" if config["separate_scenes"]
                     else "One collection per MLO in the active scene")
        self.layout.label(text=label)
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
        return (yield from assemble(context, session, indices, self))


class GSR_OT_open_rpf(ArchiveJob, bpy.types.Operator):
    bl_idname = "gta_scene_rebuilder.open_rpf"
    bl_label = "Open .rpf"
    bl_options = {"UNDO"}
    bl_description = "Import interiors or model libraries into the current .blend file or a new one"
    filepath: bpy.props.StringProperty(subtype="FILE_PATH")
    filter_glob: bpy.props.StringProperty(default="*.rpf", options={"HIDDEN"})

    def invoke(self, context, event):
        try:
            pipeline.project_directory(get_addon_preferences(context))
        except ValueError as exc:
            context.window_manager.gsr_archive_error = str(exc)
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
        if count == 0:
            summary = yield from pipeline.import_library(session, context, self)
            open_generated_file(context.window_manager.gsr_rpf_result, session[1])
            reports.show("RPF")
            return summary
        if count > 1 and not bpy.app.background:
            _pending = session
            def choose():
                bpy.ops.gta_scene_rebuilder.choose_interiors("INVOKE_DEFAULT")
            bpy.app.timers.register(choose, first_interval=0.1)
            return f"Found {count} interiors"
        return (yield from assemble(context, session, list(range(count)), self))


class GSR_OT_dismiss_error(bpy.types.Operator):
    bl_idname = "gta_scene_rebuilder.dismiss_archive_error"
    bl_label = "Dismiss import error"
    bl_description = "Hide the last archive error without removing its log"

    def execute(self, context):
        context.window_manager.gsr_archive_error = ""
        return {"FINISHED"}


def draw_error(layout, context):
    message = context.window_manager.gsr_archive_error
    if not message:
        return
    box = layout.box()
    row = box.row()
    row.label(text="RPF import failed", icon="ERROR")
    row.operator("gta_scene_rebuilder.dismiss_archive_error", text="", icon="X", emboss=False)
    width = max(22, int(context.region.width / (8 * context.preferences.system.ui_scale)) - 5)
    for line in textwrap.wrap(message, width):
        box.label(text=line)


class GSR_OT_copy_issues(bpy.types.Operator):
    bl_idname = "gta_scene_rebuilder.copy_rpf_issues"
    bl_label = "Copy missing resources and hashes"
    bl_description = "Copy missing resources, unresolved hashes and warnings as JSON"

    def execute(self, context):
        info = report_for_display(context.scene["gsr_import"])
        keys = ("unknown", "non_linked_entities", "non_linked_archetypes", "missing_textures", "warnings")
        context.window_manager.clipboard = json.dumps({k: info[k] for k in keys if info[k]}, indent=2, ensure_ascii=False)
        return {"FINISHED"}


def draw_hashes(box, context, unknown):
    wm = context.window_manager
    box.label(text=f"Unresolved hashes {len(unknown)}", icon="INFO")
    for key, (label, priority) in GROUPS.items():
        entries = [(h, item) for h, item in unknown.items() if item["category"] == label]
        if not entries:
            continue
        prop = "gsr_hash_" + key
        expanded = getattr(wm, prop)
        box.prop(wm, prop, text=f"{priority} · {label} ({len(entries)})", emboss=False,
                 icon="TRIA_DOWN" if expanded else "TRIA_RIGHT")
        if not expanded:
            continue
        scale = context.preferences.system.ui_scale or 1.0
        width = max(16, int(context.region.width / (8 * scale)) - 6)
        for name, item in sorted(entries):
            box.label(text=name, icon="ERROR" if priority == "High" else "INFO")
            for field in sorted(item["fields"]):
                for line in textwrap.wrap(field, width, break_on_hyphens=False):
                    box.label(text=line)


def draw(layout, context):
    wm = context.window_manager
    result = wm.gsr_rpf_result
    if not context.scene.get("gsr_import") and (not result or result == bpy.data.filepath):
        return
    box = layout.box()
    reports.header(box, wm, "gsr_show_rpf_report", "RPF")
    if not wm.gsr_show_rpf_report:
        return
    if result and result != bpy.data.filepath:
        folder = Path(result).parent
        if folder.name.startswith("MLO-"):
            folder = folder.parent
        box.operator("wm.path_open", text="Last import folder").filepath = str(folder)
        if wm.gsr_library_report:
            library = json.loads(wm.gsr_library_report)
            box.label(text=library["name"], icon="OUTLINER_COLLECTION")
            box.label(text=f"Models {library['models']}")
            for key, label in (("replacements", "Custom replacements"), ("missing", "Missing textures"),
                               ("warnings", "Warnings")):
                if library[key]:
                    box.label(text=f"{label} {library[key]}", icon="INFO")
            for title, file in (("Import details", "import.json"), ("Import log", "import.log")):
                box.operator("wm.path_open", text=title).filepath = str(folder / "reports" / file)
            return
    if not context.scene.get("gsr_import"):
        return
    info = report_for_display(context.scene["gsr_import"])
    counts = info["counts"]
    def row(**values):
        text = " · ".join(f"{k} {v}" for k, v in values.items() if v)
        if text:
            box.label(text=text)

    if counts["entities"]:
        box.label(text=f"Entities {counts['linked_entities']}/{counts['entities']}")
    row(Rooms=counts["rooms"], Portals=counts["portals"], **{"Entity sets": counts["entity_sets"]})
    row(**info["sources"])
    row(Textures=info["textures_found"], Animations=len(info["animations"]))
    row(**{"Resolved hashes": len(info["resolved"])})
    issues = {"Unlinked entities": len(info["non_linked_entities"]),
              "Missing assets": len(info["non_linked_archetypes"]),
              "Missing textures": len(info["missing_textures"]), "Warnings": len(info["warnings"])}
    for label, count in issues.items():
        if count:
            box.label(text=f"{label} {count}", icon="ERROR")
    if info["unknown"]:
        draw_hashes(box, context, info["unknown"])
    if info["unknown"] or any(issues.values()):
        box.operator("gta_scene_rebuilder.copy_rpf_issues", icon="COPYDOWN")
    project = Path(context.scene.get("gsr_project_folder") or bpy.path.abspath("//"))
    if len(info.get("folders", [])) > 1:
        box.operator("wm.path_open", text="Project folder").filepath = str(project.parent)
        for folder in info["folders"]:
            path = Path(folder)
            box.operator("wm.path_open", text=f"Import log · {path.name}").filepath = str(path / "reports/import.log")
        return
    box.operator("wm.path_open", text="Project folder").filepath = str(project)
    box.operator("wm.path_open", text="Import log").filepath = str(project / "reports/import.log")


classes = (GSR_OT_dismiss_error, GSR_PG_interior, GSR_UL_interiors, GSR_OT_toggle_interiors, GSR_OT_choose_interiors,
           GSR_OT_open_rpf, GSR_OT_copy_issues)


def register():
    for key, (label, priority) in GROUPS.items():
        setattr(bpy.types.WindowManager, "gsr_hash_" + key, bpy.props.BoolProperty(
            name=label, description="Show all unresolved hashes and source fields in this category",
            default=priority == "High", options={"SKIP_SAVE"}))
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.WindowManager.gsr_rpf_result = bpy.props.StringProperty(options={"SKIP_SAVE"})
    bpy.types.WindowManager.gsr_library_report = bpy.props.StringProperty(options={"SKIP_SAVE"})
    bpy.types.WindowManager.gsr_archive_error = bpy.props.StringProperty(options={"SKIP_SAVE"})
    bpy.types.WindowManager.gsr_show_rpf_report = bpy.props.BoolProperty(
        name="RPF Import Report", description="Show or hide import details, missing resources and project links",
        default=False, options={"SKIP_SAVE"})
    bpy.types.WindowManager.gsr_interiors = bpy.props.CollectionProperty(type=GSR_PG_interior, options={"SKIP_SAVE"})
    bpy.types.WindowManager.gsr_active_interior = bpy.props.IntProperty(options={"SKIP_SAVE"})


def unregister():
    global _pending
    for key in GROUPS:
        delattr(bpy.types.WindowManager, "gsr_hash_" + key)
    report_for_display.cache_clear()
    _pending = None
    del bpy.types.WindowManager.gsr_rpf_result
    del bpy.types.WindowManager.gsr_library_report
    del bpy.types.WindowManager.gsr_archive_error
    del bpy.types.WindowManager.gsr_show_rpf_report
    del bpy.types.WindowManager.gsr_interiors
    del bpy.types.WindowManager.gsr_active_interior
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
