# GTA Scene Rebuilder

Blender addon for searching for and correctly placing GTA V props according to YTYP entity data.

The addon restores prop names when they are hashed and the original names are available.

Designed for workflows using Sollumz.

[Watch the tutorial on YouTube](https://youtu.be/mIBBfeaEZWw)

## Features

### Open .rpf (1.4.0)

Open a GTA V Legacy interior or model library on Windows. Enable Sollumz with native szio
support and set the CodeWalker directory containing CodeWalker.Core.dll and
SharpDX.Mathematics.dll in **Preferences → Add-ons → GTA Scene Rebuilder**.
Check the GTA V Legacy path. By default, each import creates a new subfolder
beside the saved .blend file. Save the .blend first or select **Separate Folder**
and choose a project directory. **Current .blend File** adds the results to your
open project. **New .blend File** keeps them in separate projects and optionally
opens the first one. Both modes retain the generated files in the import folder.
The add-on uses the local Windows PowerShell and CodeWalker installation.

1. Select **Open .rpf** and pick the archive.
2. When there is no MLO, Blender imports YDR, YDD and YFT models into
   a new collection in the chosen project. It arranges models on a grid
   and keeps matching YFT and _hi.yft files together. The import folder
   contains library.blend and a report listing any custom YDR replacements.
   Keep the folder for external textures. Save the current scene to retain
   the collection. If import fails, the reason appears below **Open .rpf**.
3. If multiple MLOs are found, choose which ones to build. Each MLO must
   have an identifiable YBN. By default, each interior gets its own collection
   in the active scene. Enable **Open each MLO in a separate scene** under
   **Current .blend File** to keep interiors in individual scenes instead.
4. Blender builds the projects in separate background sessions. Esc stops
   the current operation. Completed projects and partial files remain on disk.
5. In separate-scene mode, Blender switches to the first imported interior.
   Use the scene selector to return to the original scene. Save to keep changes.
   Local MLO coordinates are the default. World placement requires one
   matching YMAP instance.

Archive models take precedence over custom props and the GTA asset library.
These fallback libraries use the existing indexes. No indexes are rebuilt.
Name resolution uses JOAAT on file names, document values and library names.
Ambiguous and missing hashes stay visible in the report. A missing timecycle
name does not block scene assembly.

The RPF Import Report groups unresolved hashes by priority. Asset names and
timecycles appear first. Expand manifest dependencies, other references or
animation metadata to inspect their source fields. A repeated hash appears
once with all its source files. **Copy missing resources and hashes** includes
the category, priority, fields and candidates even for collapsed groups.

Keep the entire import folder together. Its shared `rpf` directory contains
the original model and dictionary resources, including unplaced props,
and DDS files from external and embedded dictionaries. The importer sends
complete YTYP XML to Sollumz. In a merged scene each shared prop YTYP is
loaded once and its assets are checked across all imported interiors.
The importer also tries to import referenced YCDs as CodeWalker XML.
Imported clips may still need target bindings. The project report is saved
in reports/import.json. The log is in reports/import.log. The parent folder
contains the list of generated scenes in results.json.

The report distinguishes missing entities, archetypes without assets,
unresolved hashes and missing images. Check these before exporting.

### Rebuild Scene

Rebuilds entity placement using existing props in the scene.

* Resolves hashed prop and archetype names using JOAAT hashes
* Restores original names when matching source names are available
* Searches for existing props in the scene
* Automatically links props to YTYP entities
* Reuses existing props when possible
* Creates duplicates when multiple entities use the same archetype
* Applies entity transforms
* Restores YTYP archetype asset references
* Does not import missing props

The project folder used for the original Sollumz import is required for resolving hashed names.

### Rebuild Props

Searches for missing props in the configured GTA Asset Library and Custom Props Library.

* Restores hashed prop names when original names are available
* Uses indexed asset lookup
* Supports JOAAT hash lookup
* Restores missing GTA V props from Asset Library (.blend files)
* Batch imports assets for improved performance
* Searches for custom props
* Imports custom props through Sollumz
* Automatically links props to YTYP entities
* Creates duplicates when multiple entities use the same archetype
* Applies entity transforms

### GTA Asset Restoration

* GTA V Asset Library support
* Indexed asset lookup
* Original filename lookup
* JOAAT hash lookup
* Batch asset importing
* Automatic entity linking
* Automatic duplication support

### Custom Props Support

* Recursive folder indexing
* Custom prop database
* JOAAT hash lookup
* Import through Sollumz
* Hierarchy reconstruction
* Automatic entity linking
* Automatic duplication support

### Scene Organization

Automatically creates:

* props_gta
* custom_props
* Hidden props
* Missing props

collections.

### Hide Non-YTYP Props

Moves unused Sollumz props into the "Hidden props" collection and hides the collection from viewport and render.

### Analysis and recovery in 1.3.1

Choose All YTYPs, Active YTYP, Active MLO, Active room or Selected entities.
Selection follows the Sollumz Entities list. The scope applies to analysis,
rebuilding and Find Missing Props. The visibility tools and Show Non-Linked
Props always inspect the entire scene.

Run **Analyze Scene** to preview Rebuild Props without changing objects or
bindings. Source counts refer to entities. Library availability is estimated
from the indexes and file existence. An actual import can still fail.
The panel shows the latest report and can copy all unique missing names.

When several entities share an object, an owner outside the scope keeps it.
Otherwise the first owner in scene order keeps it. Rebuilding assigns free
instances or copies the hierarchy for the other owners inside the scope.

Press **Esc** to stop after the current step. A single file import can take
time. Completed changes remain in the scene and can be undone with Ctrl+Z.
Enable Debug Mode in add-on preferences for detailed console output.

### Find Missing Props Here...

* Recursive folder search for other props
* Automatic entity relinking
* Hierarchy duplication support

## Requirements

* Blender 5.1+ (earlier versions have not been tested)
* Sollumz 2.8.3+ (earlier versions have not been tested)
* GTA5 Props Assets Library (.blend or other formats imported using Sollumz)

## Installation

1. Download the latest release ZIP.
2. Open Blender.
3. Edit → Preferences → Add-ons.
4. Click Install.
5. Select the ZIP archive.
6. Enable GTA Scene Rebuilder.

## Setup

Use Check and Build to create a missing index or check an existing one.
The check compares source paths, sizes and modification times. Rebuild legacy
indexes once to enable full checks. Rebuilding replaces the JSON only after
the new index has been written. The add-on caches parsed indexes until the
path, size or modification time changes.

### GTA Asset Library

Open addon preferences.

Set:

- Asset Library Path

Then click:

- Check and Build Asset Index

The index stores both original asset names and JOAAT hashes for hash-based lookup.

### Custom Props

Set:

- Custom Props Path

Then click:

- Check and Build Custom Props Index

The index stores both original prop names and JOAAT hashes for hash-based lookup.

## Usage

### Rebuild Scene

Use this tool when the YTYP entity data has already been imported through Sollumz and the required props already exist in the scene.

1. Import project assets through Sollumz.
2. Import YTYP using Sollumz.
3. Open:

- View3D → Sidebar → GTA Scene Rebuilder

4. Specify the project folder from which the Sollumz import was performed.
5. Click:

- Rebuild Scene

The addon will:

* resolve hashed YTYP names
* restore original prop names when available
* find matching props already present in the scene
* link props to YTYP entities
* reuse existing props when possible
* create duplicates when required
* apply entity transforms

### Rebuild Props

Use this tool when props referenced by YTYP entities are missing from the scene.

Click:

- Rebuild props

The addon will:

* search the configured GTA Asset Library and Custom Props Library
* resolve hashed prop names
* restore original names when available
* import missing props
* link props to YTYP entities
* create duplicates when required
* apply entity transforms

This operation may take some time depending on the size of the asset libraries.

### Hide Unused Props

Click:

- Hide Non-YTYP Props

Objects not referenced by YTYP entities will be moved to the "Hidden props" collection.

### Find Missing Props Here...

Use this tool when some entities remain unlinked after running Rebuild props.

Click:

1. Find Missing Props Here...
2. Select a folder containing custom props.

The addon will:

* recursively scan the selected folder
* find matching props by archetype name
* import props through Sollumz
* restore entity links
* apply entity transforms
* create hierarchy duplicates when required

Imported objects will be placed into the "Missing props" collection.

## Hash Resolution

GTA Scene Rebuilder supports resolving hashed prop and archetype names using JOAAT hashes.

For example:

`hash_7305e0f3`

can be resolved to its original prop name when the corresponding original name is present in the configured asset library or project source files.

Hash matching is case-insensitive and supports normalized 32-bit JOAAT values.

If an original name cannot be found, the hashed name is preserved.

## Performance

Current version uses:

* Asset indexing
* Custom props indexing
* JOAAT hash indexing
* Batch blend importing
* Existing object reuse
* Hierarchy duplication only when required

## Current Limitations

* Matching custom props relies on file naming.
* Hashed names can only be restored when the corresponding original name is available.
* Rebuild Scene requires the project folder used for the original Sollumz import to resolve source filenames.
* Asset indexes should be rebuilt after adding new assets.

---

## Roadmap

---

## Support

If GTA Scene Rebuilder has been useful for your projects and saved you time, you can support its future development.

➡️ See DONATE.md
