"""Run CodeWalker and background Blender without blocking the viewport."""
from pathlib import Path
import json
import os
import subprocess
import tempfile
import time

import bpy

from .catalog import Catalog
from .project import read, save, prepare, archive_resources
from ..indexes import absolute, read_index

HERE = Path(__file__).parent


def process(command, directory, progress, detail=None, span=0):
    log = directory / "reports/import.log"
    log.parent.mkdir(exist_ok=True)
    with log.open("ab") as out:
        offset = out.tell()
        child = subprocess.Popen(command, stdout=out, stderr=subprocess.STDOUT,
                                 creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            while child.poll() is None:
                label = progress[1]
                fraction = progress[0]
                if detail:
                    try:
                        label = detail.read_text(encoding="utf8").strip() or label
                        if label.startswith("Archive models "):
                            i, count = label.split()[-1].split("/")
                            fraction += span * 0.75 * int(i) / int(count)
                        elif label.startswith(("Linking", "Resolving", "Saving")):
                            fraction += span * (0.95 if label.startswith("Saving") else 0.8)
                    except (OSError, ValueError):
                        pass
                if bpy.app.background:
                    time.sleep(0.1)
                yield fraction, label
        finally:
            if child.poll() is None:
                child.terminate()
                child.wait()
    if child.returncode:
        error = directory / "reports/error.txt"
        reason = f"{progress[1]} failed (exit {child.returncode})"
        if error.exists() and error.stat().st_size:
            trace = error.read_text(encoding="utf8").strip().splitlines()
            reason = next((line for line in reversed(trace) if line and not line[0].isspace()
                           and "Error:" in line), trace[-1] if trace else reason)
        elif log.exists():
            with log.open("rb") as stream:
                stream.seek(offset)
                lines = stream.read().decode("utf8", errors="replace").splitlines()
            if any("GTACrypto" in line for line in lines):
                reason = "CodeWalker could not read the encrypted archive header. Check GTA V Legacy and CodeWalker compatibility"
            else:
                detail = next((line for line in lines if line.strip()
                               and not line.startswith(("WARNING:", "Retrying RPF scan"))), "")
                reason += " · " + detail[:240]
        raise RuntimeError(f"{reason[:500]} · {log}")


def command(config, job, extract=False):
    shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    args = [str(shell), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
            "-File", str(HERE / "read_rpf.ps1"), "-Archive", config["archive"],
            "-CodeWalker", config["cw"], "-Job", str(job)]
    if config["game"]:
        args += ["-GtaRoot", config["game"]]
    if extract:
        args.append("-Extract")
    return args


def project_directory(prefs):
    if not prefs:
        raise ValueError("GTA Scene Rebuilder preferences are unavailable.")
    if prefs.rpf_separate_folder:
        if not prefs.rpf_projects.strip():
            raise ValueError("Choose a project directory in the RPF Import preferences.")
        return absolute(prefs.rpf_projects)
    if not bpy.data.is_saved or not bpy.data.filepath:
        raise ValueError("Save the current .blend file or select 'Separate Folder' in the RPF Import preferences.")
    return Path(bpy.data.filepath).parent


def scan(archive, prefs):
    output = project_directory(prefs)
    if not (absolute(prefs.rpf_codewalker) / "CodeWalker.Core.dll").is_file():
        raise ValueError("Check CodeWalker folder in preferences")
    if archive.suffix.lower() != ".rpf":
        raise ValueError("Choose a GTA V Legacy .rpf file")
    if not archive.is_file():
        raise ValueError(f"Archive not found: {archive}")
    if not archive.stat().st_size:
        raise ValueError(f"The archive is empty: {archive}")
    output.mkdir(parents=True, exist_ok=True)
    root = Path(tempfile.mkdtemp(prefix=archive.parent.name[:32] + "-", dir=output))
    config = dict(archive=str(archive), cw=str(absolute(prefs.rpf_codewalker)),
                  game=str(absolute(prefs.rpf_game)) if prefs.rpf_game else "",
                  custom=prefs.rpf_custom, gta=prefs.rpf_gta, textures=prefs.rpf_textures,
                  current=prefs.rpf_target == "CURRENT", auto_open=prefs.rpf_open,
                  separate_scenes=prefs.rpf_separate_scenes,
                  world=prefs.rpf_world, animations_enabled=prefs.rpf_animations)
    config["paths"] = {field: str(absolute(getattr(prefs, field))) if getattr(prefs, field) else ""
                       for field in ("custom_props_path", "custom_props_index_file_path",
                                     "asset_library_path", "index_file_path")}
    inventory = root / "archive.json"
    yield from process(command(config, inventory), root, (0.04, "Reading nested archives"))
    yield 0.11, "Resolving JOAAT names"
    extra = []
    strings = Path(config["cw"]) / "strings.txt"
    if strings.is_file():
        extra.extend(line.strip() for line in strings.read_text(encoding="utf8", errors="ignore").splitlines()
                     if line.strip() and not line.lstrip().startswith("//"))
    for custom, enabled in ((True, config["custom"]), (False, config["gta"])):
        if enabled:
            records, _, _, error = read_index(prefs, custom)
            if not error:
                extra.extend(records)
                if custom:
                    extra.extend(Path(path).name.split(".")[0] for path in records.values())
                else:
                    extra.extend(record["object"] for record in records.values())
    catalog = Catalog(read(inventory), extra)
    return root, config, catalog


def import_library(session, context, operator):
    from .library import plan_library, append_library
    root, config, catalog = session
    plan_library(root, config, catalog)
    job = root / "cache/plan.json"
    yield from process(command(config, job, True), root, (0.16, "Extracting library models"))
    args = [bpy.app.binary_path, "-b", "-Y", "--python-exit-code", "1",
            "--python", str(HERE / "worker.py"), "--", str(job)]
    yield from process(args, root, (0.28, "Starting Blender"), root / "cache/progress.txt", 0.7)
    if config["current"]:
        yield 0.99, "Adding collection to the current scene"
        info, name = append_library(context.scene, root)
        operator.changed = True
    else:
        info = read(root / "reports/import.json")
        name = info["collection"]
    context.window_manager.gsr_rpf_result = str(root / "library.blend")
    context.window_manager.gsr_library_report = json.dumps(dict(
        name=name, models=info["models"], replacements=len(info["substitutions"]),
        warnings=len(info["warnings"]), missing=len(info["missing_textures"])))
    summary = f"{name}: {info['models']} models"
    if info["warnings"] or info["missing_textures"]:
        operator.report({"WARNING"}, f"{summary}. See {root / 'reports/import.json'} for details.")
    return summary


def build(session, indices):
    root, config, catalog = session
    results = []
    resources = archive_resources(root, catalog)
    originals = {item["path"]: item["file"] for item in read(resources)["files"]}
    yield from process(command(config, resources, True), root, (0.14, "Saving complete RPF resources"))
    shared = set()
    for number, index in enumerate(indices):
        base = 0.15 + 0.84 * number / len(indices)
        folder = root / f"MLO-{index + 1}"
        yield base, catalog.label(index)
        plan = prepare(catalog, index, folder, config)
        job = folder / "cache/plan.json"
        plan["resources"] = str(root / "rpf")
        plan["extract_embedded"] = number == 0
        # Store binaries once. The per-interior resolved XML stays beside the project.
        paths = {f["file"]: "../" + originals[f["path"]] for f in plan["files"] if f["path"] in originals}
        plan["files"] = [f for f in plan["files"] if f["file"] not in paths]
        plan["models"] = {h: paths[file] for h, file in plan["models"].items()}
        if config["current"] and not config["separate_scenes"]:
            # Each shared prop dictionary belongs to one worker in a merged import.
            for xml in list(plan["imports"]):
                origin = plan["ytyp_sources"][xml]
                if origin in shared:
                    plan["imports"].remove(xml)
                elif not any(item.get("type") == "CMloArchetypeDef"
                             for item in catalog.docs[int(xml.split("/")[2])].findall("./archetypes/Item")):
                    shared.add(origin)
        save(job, plan)
        yield from process(command(config, job, True), folder, (base, "Extracting dependencies"))
        args = [bpy.app.binary_path, "-b", "-Y", "--python-exit-code", "1",
                "--python", str(HERE / "worker.py"), "--", str(job)]
        yield from process(args, folder, (base + 0.24 / len(indices), "Starting Blender"),
                           folder / "cache/progress.txt", 0.6 / len(indices))
        blend = folder / (plan["name"] + ".blend")
        info = read(folder / "reports/import.json")
        if not blend.is_file():
            raise RuntimeError(f"Missing output {blend}")
        results.append(dict(blend=str(blend), counts=info["counts"],
                            unknown=len(info["unknown"]), missing=len(info["missing_textures"])))
        save(root / "results.json", results)
    return results
