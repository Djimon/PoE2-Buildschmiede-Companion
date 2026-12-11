"""Project shared website data onto the native catalogues while preserving game mechanics and stable IDs."""
from copy import deepcopy
from functools import lru_cache
import json
from pathlib import Path
from poe2_shared_catalogs import CATALOG_FILES, native_icons

LEXICON, CURRENCY, TRANSLATIONS = CATALOG_FILES

def current(name):
    from poe2_shared_content import SHARED
    return SHARED.current(name)

def native_ref(row, previous=None):
    icon=row.get("icon")
    if icon and previous and icon==previous.get("icon"):
        return row.get("imageLocal") or native_icons().get(icon,"")
    return native_icons().get(icon,"") or row.get("imageLocal","")

# Fields the currency catalogue import (tools/import_currency_catalog.py) owns. They always come from the
# newest import, never from an older currency.v1.json, so new numbers from a game export reach the HUD at once.
GAME_FIELDS=frozenset(("name","de","description","tags","source","sourceDe","kind","currencyFamily",
                       "gameId","gameIds","image","type","referenceOnly","aliases"))
CORRECTIONS=Path(__file__).with_name("poe2_currency_corrections.json")

@lru_cache(maxsize=1)
def _corrections_file():
    return json.loads(CORRECTIONS.read_text(encoding="utf-8"))

@lru_cache(maxsize=1)
def currency_corrections():
    """Runbook corrections that lie on top of every import, grouped by currency ID."""
    grouped={}
    for correction in _corrections_file()["corrections"]:
        grouped.setdefault(correction["currencyId"],[]).append(correction)
    return grouped

def currency_typos():
    """Typos in GGG's game text, fixed in every description that still carries them."""
    return tuple(_corrections_file().get("typos",()))

def correct_currency(row):
    """A correction with "from" only applies while the import still carries the old value."""
    for correction in currency_corrections().get(row["currencyId"],()):
        if all(row.get(field)==value for field,value in correction.get("from",{}).items()):
            row.update(deepcopy(correction["set"]))
    description=row.get("description")
    if isinstance(description,dict):
        for typo in currency_typos():
            for language in typo["languages"]:
                text=description.get(language)
                if isinstance(text,str) and typo["from"] in text:
                    description[language]=text.replace(typo["from"],typo["to"])
    return row

def currency_rows(offline):
    """Game fields from the catalogue import, website fields (visibility, icon, texts) and rows the
    catalogue lacks from currency.v1.json, Runbook corrections on top."""
    from poe2_shared_content import bundled
    defaults={r["currencyId"]:r for r in bundled(CURRENCY)["items"]}
    catalogue={r["currencyId"]:r for r in offline}
    shared={r["currencyId"]:r for r in current(CURRENCY)["items"]}
    rows=[]
    for ident in dict.fromkeys((*shared,*catalogue)):
        row=deepcopy(shared.get(ident,{}))
        if game:=catalogue.get(ident):
            row={key:value for key,value in row.items() if key not in GAME_FIELDS}
            row.update({key:deepcopy(value) for key,value in game.items() if key in GAME_FIELDS or key not in row})
        row["kind"]="currency"
        correct_currency(row)
        row["imageLocal"]=native_ref(row,defaults.get(ident))
        rows.append(row)
    return rows

def localized_game_rows(data,supplement):
    """Match English source, stable ID and numeric effects before applying German data."""
    from poe2_passive_de import passive_records, effect_numbers
    groups=[(data["skills"].items(),supplement.get("skills",{})),
            (data["supports"].items(),supplement.get("supports",{})),
            (passive_records(data),supplement.get("passives",{}))]
    for rows,records in groups:
        for ident,row in rows:
            record=records.get(ident,{})
            if not record or row["name"]!=record["name"]:
                continue
            for field in ("de","tagsDe","familyDe"):
                if record.get(field):
                    row[field]=record[field]
            original=row.get("stats",[])
            translated=record.get("statsDe",[])
            if original and translated and original==record.get("stats") and effect_numbers(original)==effect_numbers(translated):
                row["statsDe"]=translated
            source=record.get("description",{})
            current_desc=row.get("description",{})
            if source.get("en") and source["en"]==current_desc.get("en"):
                row["description"]={**current_desc,**{k:v for k,v in source.items() if k in ("de","hybrid") and v}}
    for mod in data["mods"]:
        pair=supplement.get("affixNames",{}).get(mod["id"])
        if pair and mod["name"]==pair[0]:
            mod["de"]=pair[1]
        original=mod.get("stats",[])
        if original and all(line in supplement.get("statLines",{}) for line in original):
            translated=[supplement["statLines"][line] for line in original]
            if effect_numbers(original)==effect_numbers(translated):
                mod["statsDe"]=translated
    for item in data["items"]:
        if item.get("kind")=="currency":
            continue
        ident=item.get("gameId") or ("unique:"+item["name"] if item.get("kind")=="unique" else "")
        pair=supplement.get("items",{}).get(ident)
        if pair and pair[0]==item["name"]: item["de"]=pair[1]

def local_editorial_changes(name, dataset):
    """Only an explicit local import wins over an older optional website feed."""
    from poe2_shared_content import SHARED, bundled
    if not (SHARED.directory/name).is_file(): return {}
    original={r["id"]:r for r in bundled(name)["entries"]}
    return {r["id"]:{k:v for k,v in r.items() if original.get(r["id"],{}).get(k)!=v}
            for r in dataset["entries"] if r!=original.get(r["id"])}

