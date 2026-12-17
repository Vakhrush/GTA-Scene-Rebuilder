import bpy

from .common import debug, get_blender_base_name
from .objects import (PROPS_GTA_COLLECTION_NAME, ensure_hidden_props_collection,
                      find_layer_collection, get_object_hierarchy, hierarchy_is_sollumz,
                      hierarchy_uses_collection)

class GTA_SCENE_REBUILDER_OT_show_non_linked_props(bpy.types.Operator):
    bl_idname = "gta_scene_rebuilder.show_non_linked_props"
    bl_label = "Show Non-Linked Props"
    bl_description = "List YTYP archetypes without assets and entities without linked objects"
    bl_options = {"REGISTER"}

    def execute(self, context):
        scene = context.scene
        non_linked_archetypes = []
        non_linked_entities = []

        for ytyp_index, ytyp in enumerate(scene.ytyps):
            for archetype_index, archetype in enumerate(ytyp.archetypes):
                location = f"YTYP [{ytyp_index}] {ytyp.name}, Archetype [{archetype_index}] {archetype.name}"
                if archetype.asset is None:
                    non_linked_archetypes.append(location)

                for entity_index, entity in enumerate(archetype.entities):
                    if entity.linked_object is None:
                        non_linked_entities.append(
                            f"{location}, Entity [{entity_index}] {entity.archetype_name}"
                        )

        print("=== Non-Linked Props ===")

        print("Archetypes without assets (asset is None):")
        for location in non_linked_archetypes:
            print(location)
        print(f"Non-linked archetypes: {len(non_linked_archetypes)}")

        print("")
        print("Entities without linked objects (linked_object is None):")
        for location in non_linked_entities:
            print(location)
        print(f"Non-linked entities: {len(non_linked_entities)}")
        self.report(
            {'INFO'},
            f"Found {len(non_linked_archetypes)} archetypes without assets and "
            f"{len(non_linked_entities)} entities without linked objects. See console for details."
        )

        return {"FINISHED"}


class GTA_SCENE_REBUILDER_OT_hide_non_ytyp_props(bpy.types.Operator):
    bl_idname = "gta_scene_rebuilder.hide_non_ytyp_props"
    bl_label = "Hide non-YTYP props"
    bl_description = "Move and hide root object hierarchies not referenced by any YTYP entity"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        scene = context.scene
        ytyp_archetype_names = set()
        hidden_hierarchies_count = 0
        moved_objects_count = 0
        hidden_props_collection = ensure_hidden_props_collection(context)

        for ytyp in scene.ytyps:
            for archetype in ytyp.archetypes:

                ytyp_archetype_names.add(
                    get_blender_base_name(archetype.name)
                )

                for entity in archetype.entities:
                    ytyp_archetype_names.add(
                        get_blender_base_name(entity.archetype_name)
                    )

        root_objects = [obj for obj in scene.objects if obj.parent is None]

        for root_object in root_objects:
            normalized_root_name = get_blender_base_name(root_object.name)

            if normalized_root_name in ytyp_archetype_names:
                continue

            hierarchy_objects = get_object_hierarchy(root_object)

            if hierarchy_uses_collection(hierarchy_objects, PROPS_GTA_COLLECTION_NAME):
                continue

            # Only process Sollumz objects and ignore cameras, lights, non-Sollumz empties,
            # helper objects and Blender scene tools.
            if not hierarchy_is_sollumz(hierarchy_objects):
                continue

            hidden_hierarchies_count += 1

            for obj in hierarchy_objects:
                if obj.name not in hidden_props_collection.objects.keys():
                    hidden_props_collection.objects.link(obj)

                for collection in list(obj.users_collection):
                    if collection != hidden_props_collection:
                        collection.objects.unlink(obj)

                # Do not modify per-object visibility. The entire Hidden props collection
                # will be hidden in Outliner and render below.
                moved_objects_count += 1

        # Hide the Hidden props collection in the viewport/outliner and in render.
        try:
            hidden_props_collection.hide_viewport = False
            hidden_props_collection.hide_render = False

            layer_col = find_layer_collection(context.view_layer.layer_collection, hidden_props_collection)

            if layer_col:
                # Exclude and hide in outliner for the active view layer
                layer_col.exclude = True
                layer_col.hide_viewport = False
        except Exception:
            # If any of these fail (older/newer Blender API), ignore and continue
            pass

        debug(f"Hidden hierarchies: {hidden_hierarchies_count}")
        debug(f"Moved objects: {moved_objects_count}")
        debug(f"Hidden props collection objects: {len(hidden_props_collection.objects)}")

        self.report({"INFO"}, f"Hidden {hidden_hierarchies_count} non-YTYP hierarchies.")
        return {"FINISHED"}


class GTA_SCENE_REBUILDER_OT_hide_non_entities_props(bpy.types.Operator):
    bl_idname = "gta_scene_rebuilder.hide_non_entities_props"
    bl_label = "Hide non-entities props"
    bl_description = "Move and hide root object hierarchies not referenced by MLO entities"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        scene = context.scene
        ytyp_archetype_names = set()
        hidden_hierarchies_count = 0
        moved_objects_count = 0
        hidden_props_collection = ensure_hidden_props_collection(context)

        for ytyp in scene.ytyps:
            for archetype in ytyp.archetypes:

                # Keep MLO collision archetypes visible
                if archetype.type == "sollumz_archetype_mlo":
                    ytyp_archetype_names.add(
                        get_blender_base_name(archetype.name)
                    )

                for entity in archetype.entities:
                    ytyp_archetype_names.add(
                        get_blender_base_name(entity.archetype_name)
                    )

        root_objects = [obj for obj in scene.objects if obj.parent is None]

        for root_object in root_objects:
            normalized_root_name = get_blender_base_name(root_object.name)

            if normalized_root_name in ytyp_archetype_names:
                continue

            hierarchy_objects = get_object_hierarchy(root_object)

            if hierarchy_uses_collection(hierarchy_objects, PROPS_GTA_COLLECTION_NAME):
                continue

            if not hierarchy_is_sollumz(hierarchy_objects):
                continue

            hidden_hierarchies_count += 1

            for obj in hierarchy_objects:
                if obj.name not in hidden_props_collection.objects.keys():
                    hidden_props_collection.objects.link(obj)

                for collection in list(obj.users_collection):
                    if collection != hidden_props_collection:
                        collection.objects.unlink(obj)

                moved_objects_count += 1

        try:
            hidden_props_collection.hide_viewport = False
            hidden_props_collection.hide_render = False

            layer_col = find_layer_collection(context.view_layer.layer_collection, hidden_props_collection)

            if layer_col:
                layer_col.exclude = True
                layer_col.hide_viewport = False
        except Exception:
            pass

        debug(f"Hidden hierarchies: {hidden_hierarchies_count}")
        debug(f"Moved objects: {moved_objects_count}")
        debug(f"Hidden props collection objects: {len(hidden_props_collection.objects)}")

        self.report({"INFO"}, f"Hidden {hidden_hierarchies_count} non-entities hierarchies.")
        return {"FINISHED"}
