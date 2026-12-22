"""Resolve names across the archive before selecting dependency files."""
from collections import defaultdict
from pathlib import Path
import re
from xml.etree import ElementTree as ET

from ..common import get_joaat_hash

HASH = re.compile(r"(?i)(?:hash_|0x)([0-9a-f]{1,8})\b")
TOKEN = re.compile(r"[\w.-]+")
REFS = ("name", "assetName", "textureDictionary", "drawableDictionary",
        "physicsDictionary", "clipDictionary")


def safe(name):
    if (not name or name.endswith((" ", ".")) or re.search(r'[<>:"/\\|?*\x00-\x1f]', name)
            or re.fullmatch(r"(?i:CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])", name.split(".")[0])):
        raise ValueError(f"Invalid archive filename {name!r}")
    return name


def key(value):
    m = HASH.fullmatch(value)
    return m[1].zfill(8).lower() if m else get_joaat_hash(value).lower()


class Catalog:
    def __init__(self, entries, extra=()):
        self.entries = entries
        self.names = defaultdict(set)
        self.docs = {}
        self.files = defaultdict(list)
        self.warnings = []
        self.defs = defaultdict(list)
        self.mlos = []
        self.parents = defaultdict(set)
        for i, entry in enumerate(entries):
            file = Path(safe(entry["name"]))
            self.add(file.name)
            self.add(file.stem)
            self.add(file.stem.removesuffix("_col"))
            if entry["issue"]:
                self.warnings.append(f"{file}: {entry['issue']}")
            doc = (entry["document"] or "").strip("\ufeff \t\n\r")
            if not doc:
                continue
            try:
                tree = ET.fromstring(doc)
            except ET.ParseError:
                if file.suffix.lower() == ".ytyp":
                    self.warnings.append(f"Invalid YTYP: {file}")
                for token in TOKEN.findall(doc):
                    self.add(token)
                    if "." in token:
                        self.add(Path(token).stem)
                continue
            self.docs[i] = tree
            for node in tree.iter():
                for v in (node.text, *node.attrib.values()):
                    if v and v.strip():
                        v = v.strip()
                        self.add(v)
                        for token in TOKEN.findall(v):
                            self.add(token)
                            if "." in token:
                                self.add(Path(token).stem)
                parent, child = node.findtext("parent"), node.findtext("child")
                if parent and child:
                    self.parents[key(child)].add(key(parent))

        # Names from outside the archive must not mask a unique archive hit.
        local = set(self.names)
        for value in extra:
            if key(value) not in local:
                self.add(value)
        for i, entry in enumerate(entries):
            file = Path(entry["name"])
            ext = file.suffix.lower()
            self.files[ext, key(file.stem)].append(i)
            if ext == ".ytyp" and i in self.docs:
                for arch in self.docs[i].findall("./archetypes/Item"):
                    h = key(arch.findtext("name") or "")
                    if arch.get("type") == "CMloArchetypeDef":
                        self.mlos.append((i, arch))
                    else:
                        self.defs[h].append((i, arch))

    def add(self, name):
        if name and len(name) <= 256 and not HASH.fullmatch(name) and not name.isnumeric():
            self.names[key(name)].add(name.lower())

    def resolve(self, text):
        if not text or not HASH.fullmatch(text):
            return text
        candidates = self.names.get(key(text), ())
        return next(iter(candidates)) if len(candidates) == 1 else text

    def label(self, index):
        i, arch = self.mlos[index]
        name = self.resolve(arch.findtext("name"))
        return f"{name}  ({self.entries[i]['name']})"

    def bound(self, i, arch):
        scores = {}
        stem = Path(self.entries[i]["name"]).stem.lower()
        for j, entry in enumerate(self.entries):
            file = Path(entry["name"].lower())
            if file.suffix != ".ybn":
                continue
            base = file.stem.removesuffix("_col")
            aliases = {key(base), key(file.stem)}
            score = sum(weight for tag, weight in (("physicsDictionary", 8), ("assetName", 4), ("name", 2))
                        if arch.findtext(tag) and key(arch.findtext(tag)) in aliases)
            if base == stem:
                score += 1
            if score:
                scores[j] = score
        best = [j for j in scores if scores[j] == max(scores.values())]
        if len(best) != 1:
            raise ValueError(f"Missing or ambiguous YBN for {stem}")
        return best[0]

    def choose(self, index):
        i, arch = self.mlos[index]
        bound = self.bound(i, arch)
        refs = {key(n.text) for n in arch.iter("archetypeName") if n.text}
        definitions = defaultdict(list)
        definitions[i].append(arch)
        selected = {i, bound}
        assets, dictionaries = {}, {}
        pending = list(refs)
        seen = set()
        while pending:
            h = pending.pop()
            if h in seen:
                continue
            seen.add(h)
            choices = self.defs.get(h, [])
            if not choices:
                continue
            if len(choices) > 1:
                self.warnings.append(f"Multiple definitions for hash_{h}")
            j, item = min(choices, key=lambda x: x[0] != i)
            definitions[j].append(item)
            selected.add(j)
            pending.extend(key(n.text) for n in item.iter("archetypeName") if n.text)

        # Entity references select dictionaries, never individual definitions.
        for j in definitions:
            definitions[j] = list(self.docs[j].findall("./archetypes/Item"))
        targets = set(refs)
        for items in definitions.values():
            for item in items:
                for tag in REFS:
                    if item.findtext(tag):
                        targets.add(key(item.findtext(tag)))
                h = key(item.findtext("name"))
                assets[h] = key(item.findtext("assetName") or item.findtext("name"))
                if item.findtext("textureDictionary"):
                    dictionaries[h] = key(item.findtext("textureDictionary"))

        pending = list(targets)
        while pending:
            for parent in self.parents[pending.pop()]:
                if parent not in targets:
                    targets.add(parent)
                    pending.append(parent)

        mlo_hash = key(arch.findtext("name"))
        for (ext, h), ids in self.files.items():
            if ext in {".ydr", ".ydd", ".yft", ".ybn", ".ycd", ".ytd"} and h in targets:
                selected.update(ids)
            elif ext in {".ymap", ".ymf", ".meta", ".xml", ".ymt", ".rel", ".ytd"}:
                for j in ids:
                    if ext == ".ymap" and j in self.docs:
                        if not any(key(n.text) == mlo_hash for n in self.docs[j].iter("archetypeName") if n.text):
                            continue
                    selected.add(j)
        return bound, definitions, selected, assets, dictionaries
