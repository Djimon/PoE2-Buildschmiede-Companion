"""Switchable 1.0 preview: announced content laid over the catalogues until the game export arrives.

tools/import_preview.py builds app/preview/ from the website's PoE 2 patch plugin. Without that folder the Runbook
shows the catalogues alone. Catalogue entries always win: a preview entry whose English name the catalogue knows
stays hidden, while the announced changes stay attached to the catalogue entry by its English name.
"""

from collections import defaultdict
from functools import lru_cache
import gzip
import json
from pathlib import Path
import re


PREVIEW_DIR = Path(__file__).with_name("preview")
DATA = PREVIEW_DIR / "poe2-1.0.json.gz"
ART = PREVIEW_DIR / "poe2-1.0-art.zip"
# German wording of the announced changes, by English text. Outside app/preview: tools/import_preview.py keeps the
# preview English-only, so a new import never drops the translations.
CHANGES_DE = Path(__file__).with_name("poe2_preview_changes_de.json")
SCHEMA = "buildschmiede.preview.v1"
# The 1.0 affixes of the website's release catalogue (tools/import_release_affixes.py), keyed by its IDs.
AFFIXES = PREVIEW_DIR / "poe2-1.0-affixes.json.gz"
AFFIX_SCHEMA = "buildschmiede.preview-affixes.v1"
# The website's IDs of the announced 1.0 skills and supports, from the same catalogue (bsh-poe2-1-0-…).
GEMS = PREVIEW_DIR / "poe2-1.0-gems.json.gz"
GEM_SCHEMA = "buildschmiede.preview-gems.v1"
GEM_GROUPS = {"skill": "skills", "support": "supports"}
AFFIX_CATEGORIES = {"jewel": "jewels"}
CHANGE_LABELS = {
    "buff": ("Buff", "Buff", "Buff"), "nerf": ("Nerf", "Nerf", "Nerf"), "new": ("Neu", "Neu", "New"),
    "rework": ("Überarbeitet", "Rework", "Rework"), "removed": ("Entfernt", "Entfernt", "Removed"),
    "bugfix": ("Fehlerbehebung", "Bugfix", "Bug fix"), "qol": ("Komfort", "QoL", "Quality of life"),
}
CHANGES_HEADINGS = {
    "announced": ("Für 1.0 angekündigt", "Für 1.0 angekündigt", "Announced for 1.0"),
    "changed": ("Mit 1.0 geändert", "Mit 1.0 geändert", "Changed in 1.0"),
}
PREVIEW_NOTE = (
    "Vorschau aus den 1.0-Patchnotes, GGGs Vorstellungen und PoE2DB. Werte können sich bis zum Start noch ändern. "
    "Deutsche Namen und Texte kommen mit dem Spielclient.",
    "Vorschau aus den 1.0-Patchnotes, GGGs Vorstellungen und PoE2DB. Werte können sich bis zum Start noch ändern. "
    "Deutsche Namen und Texte kommen mit dem Spielclient.",
    "Preview from the 1.0 patch notes, GGG's reveals and PoE2DB. Values can still change before launch.",
)
ASCENDANCY_LABELS = ("Aufstiegsklasse", "Ascendancy", "Ascendancy")
CLASS_LABELS = ("Klasse", "Klasse", "Class")
RELATION_LABELS = {
    "class": CLASS_LABELS,
    "ascendancy": ASCENDANCY_LABELS,
    "ascendancies": ("Aufstiegsklassen", "Ascendancies", "Ascendancies"),
    "start": ("Startpunkt", "Startpunkt", "Starting point"),
    "notables": ("Bedeutende Knoten", "Notables", "Notables"),
    "skills": ("Gewährte Fertigkeiten", "Gewährte Skills", "Granted skills"),
    "grants": ("Gewährt", "Gewährt", "Grants"),
    "granted": ("Gewährt durch", "Gewährt durch", "Granted by"),
    "options": ("Wahlmöglichkeiten", "Wahlmöglichkeiten", "Options"),
    "choice": ("Option von", "Option von", "Option of"),
}
SOURCE_LABELS = {
    "web.poecdn.com": ("GGG · Vorstellung", "GGG · Reveal", "GGG · reveal"),
    "www.pathofexile.com": ("GGG · Ankündigung", "GGG · Announcement", "GGG · announcement"),
    "poe2db.tw": ("PoE2DB", "PoE2DB", "PoE2DB"),
    "vaal.tools": ("vaal.tools", "vaal.tools", "vaal.tools"),
}


# Unique names the preview sources spell differently from the game client (tools/import_client_uniques.py).
CLIENT_SPELLING = {"Blue Tongue": "Bluetongue"}


def name_key(name):
    """The English name as tools/import_preview.py keys it."""
    return re.sub(r"\s+", " ", (name or "").replace("’", "'").casefold()).strip()


def _slug(name):
    return re.sub(r"[^a-z0-9]+", "-", name_key(name).replace("'", "")).strip("-")


def _parts(version):
    return tuple(int(part) for part in re.findall(r"\d+", str(version or ""))[:3])


def reached(version, patch):
    """Whether catalogue data of this version already stems from the previewed patch."""
    return bool(_parts(version)) and _parts(version) >= _parts(patch)


@lru_cache(maxsize=1)
def preview():
    """The preview document, or {} where app/preview is missing or unreadable."""
    try:
        with gzip.open(DATA, "rt", encoding="utf-8") as source:
            document = json.load(source)
    except (OSError, ValueError, EOFError):
        return {}
    if not isinstance(document, dict) or document.get("schema") != SCHEMA:
        return {}
    return document


@lru_cache(maxsize=1)
def release_affixes():
    """The 1.0 affixes by the Build Editor's catalogue ID, or {} without the file."""
    try:
        with gzip.open(AFFIXES, "rt", encoding="utf-8") as source:
            document = json.load(source)
    except (OSError, ValueError, EOFError):
        return {}
    if not isinstance(document, dict) or document.get("schema") != AFFIX_SCHEMA:
        return {}
    return {ident: {**row, "patch": document["patch"]} for ident, row in document.get("affixes", {}).items()}


def _document(path, schema):
    try:
        with gzip.open(path, "rt", encoding="utf-8") as source:
            document = json.load(source)
    except (OSError, ValueError, EOFError):
        return {}
    return document if isinstance(document, dict) and document.get("schema") == schema else {}


@lru_cache(maxsize=1)
def release_gems():
    """The website's 1.0 skills and supports by its ID, {} without the file. Alias rows name their main ID."""
    return _document(GEMS, GEM_SCHEMA).get("gems", {})


def website_gem_ids(kind, known=()):
    """English name to the website's ID of a 1.0 gem, and the alias IDs of each ID.

    IDs the catalogue already holds stay with the catalogue; an alias row only points to its main row.
    """
    ids, aliases = {}, defaultdict(list)
    for ident, row in release_gems().items():
        if row.get("kind") != kind or ident in known:
            continue
        if row.get("canonicalId"):
            aliases[row["canonicalId"]].append(ident)
            continue
        for name in (row.get("name"), *row.get("aliases", ())):
            if name_key(name):
                ids.setdefault(name_key(name), ident)
    return ids, dict(aliases)


def preview_assets(data, kind):
    """What build references can name beyond the catalogue: the preview entries under their IDs, and the website's
    other announced 1.0 gems by name alone, so every gem of a 1.0 build from the Build Editor shows its name."""
    if kind == "passive":
        return dict(data.get("previewNodes", {}))
    group = GEM_GROUPS.get(kind)
    if not group:
        return {}
    rows = dict(data.get("preview" + group.title(), {}))
    named = {name_key(row.get("name")) for row in (*data.get(group, {}).values(), *rows.values())}
    _, aliases = website_gem_ids(kind, data.get(group, {}))
    for ident, row in release_gems().items():
        if (row.get("kind") != kind or row.get("canonicalId") or ident in rows or ident in data.get(group, {})
                or name_key(row.get("name")) in named):
            continue
        rows[ident] = {"name": row["name"], "sources": list(row.get("sources", ())), "preview": True,
                       "patch": "1.0", "patchStatus": "announced"}
        if aliases.get(ident):
            rows[ident]["aliasIds"] = aliases[ident]
    return rows


def affix_label(ident, row=None):
    """The Build Editor's label of a wish affix: its text or name, tier and bases."""
    row = row if row is not None else release_affixes().get(ident)
    if not row:
        return ident
    text = row["lines"][0] if row.get("lines") else row.get("name") or ident
    return " · ".join(filter(None, (text, f"T{row['tier']}" if row.get("tier") else "", "/".join(row.get("bases", ())))))


def preview_mods():
    """The 1.0 affixes in the shape of catalogue modifiers, one family per family ID and bases, for the Lexicon."""
    rows = []
    for ident, row in release_affixes().items():
        family = row.get("familyId") or ident
        rows.append({
            "id": ident, "name": row["name"], "group": f"preview:{family}:{'/'.join(row['bases'])}",
            "category": AFFIX_CATEGORIES.get(row["kind"], "equipment"), "side": row.get("side", ""),
            "level": row.get("ilvl") or 1, "tier": row.get("tier"), "stats": list(row["lines"]), "statsDe": [],
            "bases": list(row["bases"]), "tags": [], "weights": [], "source": next(iter(row.get("sources", ())), None),
            "preview": True, "patch": row["patch"], "patchStatus": "announced",
        })
    return rows


def _status(row, document):
    result = {key: value for key, value in row.items() if key != "image"}
    if row.get("image"):
        # A reference into the preview artwork pack, as the Lexicon resolves local art.
        result["imageLocal"] = row["image"]
    return {**result, "preview": True, "patch": document["patch"], "patchStatus": "announced"}


def apply_preview(data):
    """Add the preview entries the catalogue does not know yet under keys of their own.

    The catalogue's skills, supports and nodes stay untouched. The Lexicon reads previewSkills,
    previewSupports, previewNodes and previewItems. Gems and nodes carry the website's IDs where it has them
    (release catalogue), so builds from the Build Editor find them; others get IDs of their own. An ascendancy
    the catalogue's tree already holds needs no announced nodes: the game's own records replace them.
    The item bases of the new 1.0 classes are in the catalogue already, hidden as unreleased: the preview marks
    them as announced (previewBase), so the Lexicon shows them with its badge, as verified once the catalogue stems
    from that patch.
    """
    document = preview()
    data["previewMods"] = preview_mods()
    for key in ("previewSkills", "previewSupports", "previewNodes"):
        data[key] = {}
    data["previewItems"] = []
    if not document:
        return data
    gems = {name_key(row["name"]) for group in ("skills", "supports") for row in data[group].values()}
    for group, kind in (("skills", "skill"), ("supports", "support")):
        target = data["preview" + group.title()]
        website, aliases = website_gem_ids(kind, data[group])
        for row in document.get(group, ()):
            if name_key(row["name"]) in gems:
                continue
            ident = website.get(name_key(row["name"]))
            if not ident or ident in target:
                ident = f"preview-{kind}-{_slug(row['name'])}"
            target[ident] = _status(row, document)
            if aliases.get(ident):
                target[ident]["aliasIds"] = aliases[ident]
    # GGG writes Master-at-Arms in its posts, the tree export Master at Arms.
    def class_key(name):
        return name_key((name or "").replace("-", " "))
    nodes = {(class_key(row.get("class")), name_key(row["name"])) for row in data["nodes"].values()}
    known = {key[0] for key in nodes if key[0]}
    for row in document.get("nodes", ()):
        key = (class_key(row.get("class")), name_key(row["name"]))
        if key not in nodes and key[0] not in known:
            data["previewNodes"][f"preview-node-{_slug(row.get('class'))}-{_slug(row['name'])}"] = _status(row, document)
    announced = {name_key(row["name"]) for row in document.get("bases", ())}
    # Once the catalogue stems from the previewed patch's client (tools/import_client_items.py), its own records confirm
    # these bases.
    versions = data.get("versions", {})
    status = "verified" if reached(versions.get("items") or versions.get("skills"), document["patch"]) else "announced"
    for row in data["items"]:
        if (row.get("kind") or "base") == "base" and name_key(row["name"]) in announced:
            row.update(previewBase=True, preview=True, patch=document["patch"], patchStatus=status)
    items = {(row.get("kind") or "base", name_key(row["name"])) for row in data["items"]}
    for row in document.get("uniques", ()):
        if ("unique", name_key(CLIENT_SPELLING.get(row["name"], row["name"]))) not in items:
            # The Lexicon links the item's own PoE2DB page by name.
            data["previewItems"].append(_status({key: value for key, value in row.items() if key != "source"}, document))
    return data


def preview_terms():
    """The new classes and ascendancies as Lexicon terms, by ID."""
    document = preview()
    entries = {}
    if not document:
        return entries
    for row in document.get("ascendancies", ()):
        name, german = row["name"], row.get("de") or row["name"]
        ascendancy = row.get("role") == "ascendancy"
        # Nodes, skills and the class are linked as buttons below the article, see preview_relations.
        article = [_every_mode(note) for note in row.get("notes", ())]
        ident = f"preview.{'ascendancy' if ascendancy else 'class'}.{row['id']}"
        entry = {
            "id": ident, "slug": f"vorschau-{row['id']}",
            "title": {"de": german, "hybrid": name, "en": name},
            "summary": _every_mode(row.get("summary")), "article": [paragraph for paragraph in article if paragraph],
            "aliases": list(dict.fromkeys(filter(None, (name, row.get("de"), row.get("class"))))),
            "role": "gem", "topic": "ascendancy" if ascendancy else "class",
            "topicLabel": ASCENDANCY_LABELS if ascendancy else CLASS_LABELS,
            "ascendancy": ascendancy, "preview": True,
            "patch": document["patch"], "patchStatus": "announced", "links": [],
        }
        if notes := document.get("sources", {}).get("patchNotes"):
            entry["links"].append({"label": {"de": "GGG · Patchnotes 1.0", "hybrid": "GGG · Patchnotes 1.0",
                                             "en": "GGG · 1.0 patch notes"}, "url": notes})
        entry["links"].extend(source_links(row.get("sources", ())))
        if row.get("image"):
            entry["imageLocal"] = row["image"]
        entries[ident] = entry
    return entries


def _every_mode(text):
    """Lexicon terms fill no gaps between languages: the English-only preview text is shown in every mode."""
    text = {key: value for key, value in (text or {}).items() if value}
    return {mode: text.get(mode) or text.get("en", "") for mode in ("de", "hybrid", "en")} if text.get("en") else text


def source_links(urls):
    """Label the sources of a preview entry by site; several pictures of one reveal are numbered."""
    links, seen = [], {}
    for url in urls:
        host = re.sub(r"^https://([^/]+)/.*$", r"\1", url)
        labels = SOURCE_LABELS.get(host)
        if not labels:
            continue
        seen[host] = seen.get(host, 0) + 1
        count = sum(1 for other in urls if other.startswith(f"https://{host}/"))
        suffix = f" {seen[host]}" if count > 1 else ""
        links.append({"label": dict(zip(("de", "hybrid", "en"), (label + suffix for label in labels))), "url": url})
    return links


def _relations_index(document):
    granted = {}
    for node in document.get("nodes", ()):
        for skill in node.get("grants", ()):
            granted.setdefault(name_key(skill), []).append(node)
    return granted


def preview_relations(group, facet, record):
    """Related Lexicon entries of a preview or catalogue entry, grouped under RELATION_LABELS keys.

    Each reference is ("term", id), ("gem", name) or ("node", ascendancy, name); the Lexicon resolves them to
    whatever entry carries that name now, so the links keep working when the game export replaces the preview.
    """
    document = preview()
    if not document:
        return ()
    terms = preview_terms()
    ascendancies = {name_key(row["name"]): row for row in document.get("ascendancies", ())}

    def term(name, role):
        ident = f"preview.{role}.{_slug(name)}"
        return [("term", ident)] if ident in terms else []

    groups = []
    if group == "terms" and record.get("preview"):
        row = ascendancies.get(name_key(record["title"]["en"]), {})
        if row.get("role") == "class":
            groups.append(("ascendancies", [ref for other in document.get("ascendancies", ())
                                            if other.get("class") == row["name"]
                                            for ref in term(other["name"], "ascendancy")]))
        elif row:
            groups.append(("class", term(row.get("class", ""), "class")))
            groups.append(("notables", [("node", node["class"], node["name"]) for node in document.get("nodes", ())
                                        if name_key(node.get("class")) == name_key(row["name"])]))
            groups.append(("skills", [("gem", name) for name in row.get("skills", ())]))
    elif group == "nodes" and facet in ("skill", "support"):
        nodes = _relations_index(document).get(name_key(record.get("name")), ())
        groups.append(("granted", [("node", node["class"], node["name"]) for node in nodes]))
        groups.append(("ascendancy", [ref for owner in dict.fromkeys(node["class"] for node in nodes)
                                      for ref in term(owner, "ascendancy")]))
    elif group == "nodes" and record.get("class"):
        groups.append(("ascendancy", term(record["class"], "ascendancy")))
        node = next((node for node in document.get("nodes", ()) if name_key(node.get("class")) == name_key(record["class"])
                     and name_key(node["name"]) == name_key(record.get("name"))), {})
        groups.append(("grants", [("gem", name) for name in node.get("grants", ())]))
        # A choice node lists its options as lines that name other nodes of the same Ascendancy (Veil of Night).
        siblings = [other for other in document.get("nodes", ())
                    if name_key(other.get("class")) == name_key(record["class"]) and other is not node]
        lines = [name_key(line) for line in node.get("stats", ())]
        options = sorted((other for other in siblings if name_key(other["name"]) in lines),
                         key=lambda other: lines.index(name_key(other["name"])))
        groups.append(("options", [("node", other["class"], other["name"]) for other in options]))
        groups.append(("choice", [("node", other["class"], other["name"]) for other in siblings
                                  if name_key(record.get("name")) in {name_key(line) for line in other.get("stats", ())}]))
    return tuple((key, refs) for key, refs in groups if refs)


def change_key(group, facet, record):
    name = name_key(record.get("name") or (record.get("title") or {}).get("en"))
    if group == "nodes":
        if facet in ("skill", "support"):
            return f"{facet}:{name}"
        return f"node:{name_key(record.get('class'))}:{name}"
    if group == "items":
        kind = record.get("kind") or "base"
        if kind in ("unique", "base", "currency"):
            return f"{kind}:{name}"
    return ""


def preview_changes(group, facet, record):
    """The announced 1.0 changes of a catalogue or preview entry, oldest patch-note order."""
    document = preview()
    if not document or not (key := change_key(group, facet, record)):
        return ()
    changes = document.get("changes", {})
    found = changes.get(key)
    for older in (record.get("name05"), *record.get("aliases", ())):
        if found is not None:
            break
        if older:
            # Renamed in 1.0: the patch notes announced the change under the 0.5 name.
            found = changes.get(change_key(group, facet, {**record, "name": older}))
    if found is None and group == "nodes" and facet in ("skill", "support"):
        other = "support" if facet == "skill" else "skill"
        found = changes.get(other + key[len(facet):])
    return tuple(found or ())


def changes_heading(version):
    document = preview()
    return CHANGES_HEADINGS["changed" if document and reached(version, document["patch"]) else "announced"]


@lru_cache(maxsize=1)
def changes_de():
    """English change text -> German, or {} where the file is missing or unreadable."""
    try:
        return json.loads(CHANGES_DE.read_text(encoding="utf-8"))["texts"]
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def change_text(change, language):
    text = change.get("text") or {}
    german = text.get("de") or changes_de().get(text.get("en", ""), "")
    value = text.get(language) or (german if language in ("de", "hybrid") else "") or text.get("en", "")
    labels = CHANGE_LABELS.get(change.get("type"))
    if labels and value:
        label = labels[{"de": 0, "hybrid": 1}.get(language, 2)]
        return f"{label}: {value}"
    return value


def preview_counts():
    document = preview()
    return {field: len(document.get(field, ())) for field in ("skills", "supports", "uniques", "ascendancies",
                                                                "nodes", "changes")} if document else {}
