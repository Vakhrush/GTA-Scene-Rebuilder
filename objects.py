from pathlib import Path

import bpy

from .common import debug, get_blender_base_name

PROPS_GTA_COLLECTION_NAME = "props_gta"
PROPS_RPF_COLLECTION_NAME = "props_rpf"
CUSTOM_PROPS_COLLECTION_NAME = "custom_props"
HIDDEN_PROPS_COLLECTION_NAME = "Hidden props"
MISSING_PROPS_COLLECTION_NAME = "Missing props"


def find_layer_collection(layer_collection, collection):
    if layer_collection.collection == collection:
        return layer_collection

    for child_layer_collection in layer_collection.children:
        found_layer_collection = find_layer_collection(child_layer_collection, collection)

        if found_layer_collection:
            return found_layer_collection

    return None


def ensure_props_gta_collection(context):
    return ensure_scene_collection(context, PROPS_GTA_COLLECTION_NAME)


def prop_destination(context, template):
    # Reuse the actual nested MLO collection, including Blender's .001 suffix.
    for collection in template.users_collection:
        base = get_blender_base_name(collection.name)
        if base in (PROPS_RPF_COLLECTION_NAME, CUSTOM_PROPS_COLLECTION_NAME, PROPS_GTA_COLLECTION_NAME):
            return collection
    return ensure_props_gta_collection(context)


def ensure_scene_collection(context, collection_name):
    collection = bpy.data.collections.get(collection_name)

    if collection is None:
        collection = bpy.data.collections.new(collection_name)

    if collection.name not in context.scene.collection.children.keys():
        context.scene.collection.children.link(collection)

    collection.hide_viewport = False

    layer_collection = find_layer_collection(context.view_layer.layer_collection, collection)

    if layer_collection:
        layer_collection.exclude = False
        layer_collection.hide_viewport = False

    return collection


def ensure_missing_props_collection(context):
    return ensure_scene_collection(context, MISSING_PROPS_COLLECTION_NAME)


def ensure_custom_props_collection(context):
    return ensure_scene_collection(context, CUSTOM_PROPS_COLLECTION_NAME)


def ensure_object_visible(obj):
    obj.hide_viewport = False
    obj.hide_render = False
    obj.hide_set(False)


def link_object_to_props_collection(obj, collection):
    if obj.name not in collection.objects.keys():
        collection.objects.link(obj)

    ensure_object_visible(obj)


def move_hierarchy_to_collection(root_object, collection):
    for obj in get_object_hierarchy(root_object):
        if obj.name not in collection.objects.keys():
            collection.objects.link(obj)

        for source_collection in list(obj.users_collection):
            if source_collection != collection:
                source_collection.objects.unlink(obj)

        ensure_object_visible(obj)


def duplicate_hierarchy(root_object, collection):
    source_to_copy = {}

    for source_object in get_object_hierarchy(root_object):
        copied_object = source_object.copy()
        source_to_copy[source_object] = copied_object
        collection.objects.link(copied_object)
        ensure_object_visible(copied_object)

    for source_object, copied_object in source_to_copy.items():
        if source_object.parent in source_to_copy:
            copied_object.parent = source_to_copy[source_object.parent]

    return source_to_copy[root_object]


def ensure_hidden_props_collection(context):
    collection = bpy.data.collections.get(HIDDEN_PROPS_COLLECTION_NAME)

    if collection is None:
        collection = bpy.data.collections.new(HIDDEN_PROPS_COLLECTION_NAME)

    if collection.name not in context.scene.collection.children.keys():
        context.scene.collection.children.link(collection)

    return collection


def get_object_hierarchy(root_object):
    return [root_object, *root_object.children_recursive]


def object_is_in_collection(obj, collection_name):
    return any(collection.name == collection_name for collection in obj.users_collection)


def hierarchy_uses_collection(hierarchy_objects, collection_name):
    return any(object_is_in_collection(obj, collection_name) for obj in hierarchy_objects)


def object_is_sollumz(obj):
    """Heuristic to detect Sollumz-created objects.

    Rules:
    - Always ignore cameras, lights, speakers, light probes.
    - For empties: treat as Sollumz only if they have any custom property that mentions 'sollum' (case-insensitive).
    - For other object types (mesh/curve/etc.) assume they are props (Sollumz) and process them.
    """
    if obj.type in ("CAMERA", "LIGHT", "SPEAKER", "LIGHT_PROBE"):
        return False

    if obj.type == "EMPTY":
        # Consider empty a Sollumz object only if it exposes a sollumz-specific custom property
        for key in obj.keys():
            if isinstance(key, str) and "sollum" in key.lower():
                return True

        return False

    # For mesh/curve/font/etc. assume it's a prop
    return True


def hierarchy_is_sollumz(hierarchy_objects):
    # If any object in hierarchy is considered Sollumz, treat the whole hierarchy as Sollumz
    return any(object_is_sollumz(obj) for obj in hierarchy_objects)



def import_custom_prop(custom_prop_file_path, archetype_name, custom_props_collection, context):
    file_path = Path(custom_prop_file_path)

    if not file_path.is_file():
        return None

    debug('imports', file_path)
    objects_before_import = set(bpy.data.objects)

    try:
        bpy.ops.sollumz.import_assets(
            directory=str(file_path.parent),
            files=[{"name": file_path.name}],
        )
    except Exception as error:
        debug("imports", f"CUSTOM PROP IMPORT ERROR: {file_path}")
        debug("imports", error)
        return None

    imported_objects = [obj for obj in bpy.data.objects if obj not in objects_before_import]
    imported_root_objects = [obj for obj in imported_objects if obj.parent is None]
    matching_root_objects = [
        obj
        for obj in imported_root_objects
        if get_blender_base_name(obj.name)  .lower() == archetype_name.lower()
    ]

    if matching_root_objects:
        root_object = matching_root_objects[0]
    elif imported_root_objects:
        root_object = imported_root_objects[0]
    else:
        return None

    move_hierarchy_to_collection(root_object, custom_props_collection)
    return root_object



def bind_entity(entity, obj):
    obj.location = entity.position
    rotation = entity.rotation
    if obj.rotation_mode == "QUATERNION":
        obj.rotation_quaternion = rotation
    elif obj.rotation_mode == "AXIS_ANGLE":
        axis, angle = rotation.to_axis_angle()
        obj.rotation_axis_angle = (angle, *axis)
    else:
        obj.rotation_euler = rotation.to_euler(obj.rotation_mode)
    obj.scale = (entity.scale_xy, entity.scale_xy, entity.scale_z)
    entity.linked_object = obj



def append_batch(path, records):
    """Return requested names mapped to objects, retaining Blender's result order."""
    try:
        with bpy.data.libraries.load(path, assets_only=True) as (source, target):
            available = set(source.objects)
            names = list(dict.fromkeys(r["object"] for r in records if r["object"] in available))
            target.objects = names.copy()
        return dict(zip(names, target.objects))
    except Exception as exc:
        debug("imports", "Import failed", path, exc)
        return {}
