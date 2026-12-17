from collections import Counter, defaultdict, deque

from .common import get_blender_base_name

SCOPES = (
    ("ALL", "All YTYPs", "All entities in the scene"),
    ("YTYP", "Active YTYP", "Only the active YTYP in Sollumz"),
    ("MLO", "Active MLO", "Only the active MLO in Sollumz"),
    ("ROOM", "Active room", "Entities attached to the active room"),
    ("SELECTED", "Selected entities", "Selection in the Sollumz Entities list"),
)


def selection(scene, scope):
    if not hasattr(scene, "ytyps"):
        raise ValueError("Enable Sollumz first")
    all_arcs = [a for y in scene.ytyps for a in y.archetypes]
    arcs = all_arcs
    if scope != "ALL":
        if not 0 <= scene.ytyp_index < len(scene.ytyps):
            raise ValueError("Select a YTYP in Sollumz")
        ytyp = scene.ytyps[scene.ytyp_index]
        arcs = list(ytyp.archetypes)
        if scope != "YTYP":
            arc = ytyp.selected_archetype
            if not arc or arc.type != "sollumz_archetype_mlo":
                raise ValueError("Select an MLO in Sollumz")
            arcs = [arc]

    entities = [e for a in arcs for e in a.entities]
    if scope == "ROOM":
        if not arc.selected_room:
            raise ValueError("Select a room in Sollumz")
        entities = [e for e in entities if e.attached_room_id == str(arc.selected_room.id)]
    elif scope == "SELECTED":
        selected = {e.as_pointer() for e in arc.entities.selected_items}
        entities = [e for e in entities if e.as_pointer() in selected]
    if not entities and scope in {"ROOM", "SELECTED"}:
        raise ValueError("No entities in this selection")
    return all_arcs, arcs, entities


def plan(scene, all_arcs, entities, names, reserved, report):
    """Keep out-of-scope owners first, then the first in-scope owner."""
    selected = {e.as_pointer() for e in entities}
    owners = set()
    occupied = set(reserved)
    usage = Counter()
    for arc in all_arcs:
        if arc.asset:
            occupied.add(arc.asset)
        for e in arc.entities:
            obj = e.linked_object
            if obj:
                occupied.add(obj)
                usage[obj] += 1
                if e.as_pointer() not in selected:
                    owners.add(obj)

    groups = defaultdict(list)
    conflicts = set()
    shared = set()
    fallback = {}
    for e in entities:
        obj = e.linked_object
        if obj and usage[obj] > 1:
            shared.add(obj)
        if obj and obj not in owners:
            owners.add(obj)
            report["Preserved"] += 1
            continue
        key = names[e.as_pointer()].lower()
        if obj:
            conflicts.add(e.as_pointer())
            fallback.setdefault(key, obj)
        else:
            report["Unlinked"] += 1
        groups[key].append(e)
    report["Shared objects"] = len(shared)
    report["Conflicts"] = len(conflicts)

    templates = {}
    free = defaultdict(deque)
    for i, obj in enumerate(scene.objects):
        if i % 256 == 0:
            yield 0.2 + 0.1 * i / max(1, len(scene.objects)), "Checking scene objects"
        if obj.parent is not None:
            continue
        key = get_blender_base_name(obj.name).lower()
        if key in groups:
            templates.setdefault(key, obj)
            if obj not in occupied:
                free[key].append(obj)
    for key, obj in fallback.items():
        templates.setdefault(key, obj)
    return groups, conflicts, templates, free
