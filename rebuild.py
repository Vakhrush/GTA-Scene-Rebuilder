from collections import Counter, defaultdict
import json
from pathlib import Path

from . import objects, reports
from .common import (debug, get_addon_preferences, get_blender_base_name,
                     get_joaat_hash, normalize_hash_value, prop_candidates)
from .indexes import absolute, read_index, scan
from .selection import plan, selection


def resolve(name, hashes):
    if name.lower().startswith("hash_"):
        return hashes.get(normalize_hash_value(name[5:]), name)
    return name


def rebuild(job, context, mode, *, libraries=None):
    scene = context.scene
    wm = context.window_manager
    scope = "ALL" if libraries is not None else wm.gsr_scope
    arcs, selected_arcs, entities = selection(scene, scope)
    preview = mode == "Analyze Scene"
    folder_mode = mode == "Find Missing Props"
    local = mode == "Rebuild Scene"
    report = Counter({"Entities": len(entities), "Preserved": 0, "Unlinked": 0})
    missing, warnings = set(), []
    assets, custom, hashes = {}, {}, {}
    yield 0.01, "Reading sources"
    if local or folder_mode:
        if not job.directory or not absolute(job.directory).is_dir():
            raise ValueError("Select a source directory")
        files = yield from scan(absolute(job.directory), True)
        for name, path in prop_candidates(map(Path, files)):
            custom[name.lower()] = str(path)
            hashes.setdefault(get_joaat_hash(name).lower(), name)
    elif libraries is not None:
        assets, custom = libraries
    else:
        prefs = get_addon_preferences(context)
        assets, gta_hashes, _, issue = read_index(prefs, False)
        if issue:
            warnings.append("GTA · " + issue)
        yield 0.1, "Reading custom props"
        custom, custom_hashes, _, issue = read_index(prefs, True)
        if issue:
            warnings.append("Custom · " + issue)
        hashes = {**custom_hashes, **gta_hashes}

    reserved, updates = set(), []
    if local and scope not in {"ROOM", "SELECTED"}:
        roots = {}
        for obj in scene.objects:
            if obj.parent is None:
                roots.setdefault(get_blender_base_name(obj.name).lower(), obj)
        for arc in selected_arcs:
            name = resolve(arc.name, hashes)
            obj = roots.get(name.lower()) if arc.asset is None else None
            if obj:
                reserved.add(obj)
            if obj or name != arc.name:
                updates.append((arc, name, obj))

    names = {e.as_pointer(): resolve(e.archetype_name, hashes) for e in entities}
    groups, conflicts, templates, free = yield from plan(scene, arcs, entities, names, reserved, report)
    batches = defaultdict(list)
    # Finish a whole .blend batch before opening the next library.
    for key, group in groups.items():
        if folder_mode and not any(e.linked_object for e in group):
            templates.pop(key, None)
            free[key].clear()
        if key in templates:
            batches[None].append(key)
        elif not folder_mode and key in assets and Path(assets[key]["blend"]).is_file():
            batches[assets[key]["blend"]].append(key)
        else:
            batches[None].append(key)

    yield 0.31, "Preparing bindings"
    if local:
        for entity in entities:
            name = names[entity.as_pointer()]
            if entity.archetype_name != name:
                job.changed = True
                entity.archetype_name = name
                report["Names resolved"] += 1
    for arc, name, obj in updates:
        job.changed = True
        if arc.name != name:
            arc.name = name
        if obj:
            try:
                arc.asset = obj
                report["Restored assets"] += 1
            except (AttributeError, TypeError) as exc:
                debug("links", "Cannot assign asset", name, exc)
                report["Asset errors"] += 1

    total = sum(map(len, groups.values()))
    processed = 0
    for path, keys in batches.items():
        loaded = {}
        if path and not preview:
            job.changed = True
            loaded = objects.append_batch(path, [assets[k] for k in keys])
        for key in keys:
            group = groups[key]
            template = templates.get(key)
            source = "Scene"
            collection = None
            if template is None and path:
                source = "GTA library"
                if not preview:
                    template = loaded.get(assets[key]["object"])
            if template is None and not (preview and path):
                file = custom.get(key) or custom.get("hash_" + get_joaat_hash(key).lower())
                if local or not file or not Path(file).is_file():
                    source = "Missing"
                else:
                    source = "Custom library"
                    if not preview:
                        job.changed = True
                        collection = (objects.ensure_missing_props_collection(context) if folder_mode
                                      else objects.ensure_custom_props_collection(context))
                        template = objects.import_custom_prop(file, key, collection, context)
            debug("links", key, source, len(group))
            if source == "Missing" or (not preview and template is None):
                missing.add(names[group[0].as_pointer()])
                report["Missing"] += len(group)
                processed += len(group)
            elif preview:
                report[source] += len(group)
                report["Copies needed"] += max(0, len(group) - (len(free[key]) if template else 1))
                processed += len(group)
            else:
                job.changed = True
                if collection is None:
                    collection = (objects.ensure_custom_props_collection(context)
                                  if objects.object_is_in_collection(template, objects.CUSTOM_PROPS_COLLECTION_NAME)
                                  else objects.ensure_props_gta_collection(context))
                if source != "Scene":
                    free[key].append(template)
                    report["Imported"] += 1
                for entity in group:
                    if free[key]:
                        obj = free[key].popleft()
                        objects.link_object_to_props_collection(obj, collection)
                        if source == "Scene":
                            report["Reused"] += 1
                    else:
                        obj = objects.duplicate_hierarchy(template, collection)
                        report["Duplicated"] += 1
                    ptr = entity.as_pointer()
                    if entity.archetype_name != names[ptr]:
                        entity.archetype_name = names[ptr]
                    objects.bind_entity(entity, obj)
                    if ptr in conflicts:
                        report["Conflicts fixed"] += 1
                    report["Linked"] += 1
                    processed += 1
                    yield 0.32 + 0.67 * processed / total, f"{processed}/{total} · {key}"
            yield 0.32 + 0.67 * processed / total, f"{processed}/{total} · {key}"

    wm.gsr_report = json.dumps(dict(title=mode, scope=scope, counts=report, missing=sorted(missing),
                                    warnings=warnings))
    reports.show("SCENE")
    debug("reports", wm.gsr_report)
    if preview:
        return f"{len(entities)} entities, {len(conflicts)} conflicts, {report['Missing']} missing"
    return f"Linked {report['Linked']}, fixed {report['Conflicts fixed']}, missing {report['Missing']}"
