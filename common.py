import bpy


def get_blender_base_name(object_name):
    name_parts = object_name.rsplit(".", 1)

    if len(name_parts) == 2 and name_parts[1].isdigit():
        return name_parts[0]

    return object_name


def get_joaat_hash(value):
    """Return GTA's JOAAT hash as an uppercase 32-bit hex string."""
    hash_value = 0

    for character in value.lower():
        hash_value = (hash_value + ord(character)) & 0xFFFFFFFF
        hash_value = (hash_value + ((hash_value << 10) & 0xFFFFFFFF)) & 0xFFFFFFFF
        hash_value ^= (hash_value >> 6)

    hash_value = (hash_value + ((hash_value << 3) & 0xFFFFFFFF)) & 0xFFFFFFFF
    hash_value ^= (hash_value >> 11)
    hash_value = (hash_value + ((hash_value << 15) & 0xFFFFFFFF)) & 0xFFFFFFFF

    return f"{hash_value & 0xFFFFFFFF:08X}"


def get_hashed_asset_name(asset_name):
    return f"hash_{get_joaat_hash(asset_name)}"


def normalize_hash_value(value):
    try:
        return f"{int(value, 16) & 0xFFFFFFFF:08x}"
    except ValueError:
        return None


def get_addon_preferences(context):
    addon_names = (
        __package__,
        "GTA_Scene_Rebuilder",
        "gta_scene_rebuilder",
    )

    for addon_name in addon_names:
        if addon_name and addon_name in context.preferences.addons:
            return context.preferences.addons[addon_name].preferences

    return None


def show_warning_popup(context, message):
    def draw(self, context):
        self.layout.label(text=message)

    context.window_manager.popup_menu(draw, title="GTA Scene Rebuilder", icon="ERROR")



def debug(category, *args):
    prefs = get_addon_preferences(bpy.context)
    if prefs and prefs.enable_debug_output and getattr(prefs, "debug_" + category, True):
        print(f"[GTA Scene Rebuilder · {category}]", *args)


def notify(operator, message):
    prefs = get_addon_preferences(bpy.context)
    if getattr(prefs, "notify_success", True):
        operator.report({"INFO"}, message)


CUSTOM_PROP_EXTENSIONS = (
    ".ydr", ".ydr.xml", ".ydd", ".ydd.xml",
    ".yft", ".yft.xml", ".ybn", ".ybn.xml",
)


def prop_candidates(paths, conflicts=None):
    """Prefer drawables to collision bounds regardless of traversal order."""
    candidates = {}
    for path in paths:
        for priority, extension in enumerate(CUSTOM_PROP_EXTENSIONS):
            if path.name.lower().endswith(extension):
                name = get_blender_base_name(path.name[:-len(extension)])
                if name and path.is_file():
                    key = name.lower()
                    if conflicts is not None and key in candidates:
                        conflicts.add(key)
                    rank = (priority, str(path))
                    if key not in candidates or rank < candidates[key][0]:
                        candidates[key] = (rank, name, path)
                break
    for _, name, path in candidates.values():
        yield name, path




def iter_prop_files(directory):
    return prop_candidates(directory.rglob("*"))
