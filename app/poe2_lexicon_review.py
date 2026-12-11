"""Review state of the Runbook's hand-written lexicon texts.

Every hand text in poe2_lexicon_practice.json is written against one game text: the effect of a currency,
the stats of a passive or the modifiers of an item such as a unique, a base or a tablet. poe2_lexicon_review.json keeps a stamp per text with a
fingerprint of that game text, the data patch and the glossary entries the text links. When a new game
export changes the game text, the fingerprint no longer matches. The practice card then shows IN PRÜFUNG and
tools/check_authored_refs.py names the entry until `python tools/stamp_lexicon_texts.py --id <id>` stamps it
again after the review. A glossary link the text lost on the way (a renamed German term) is reported too.

The same file lists every standard text the Runbook has written into shared data (templateTexts), so a
copy of an older template in currency.v1.json is never taken for a hand text.
"""

from datetime import date
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path

from poe2_lexicon import catalogue, lexicon_practice, node_rows

REVIEW = Path(__file__).with_name("poe2_lexicon_review.json")
SCHEMA = "buildschmiede.lexicon-review.v1"
SECTIONS = ("currency", "items", "nodes")
LANGUAGES = ("de", "hybrid", "en")


def load_review(path=None):
    try:
        data = json.loads(Path(path or REVIEW).read_text(encoding="utf-8"))
    except FileNotFoundError:
        data = {}
    return {"schema": SCHEMA, "templateTexts": {}, "stamps": {}, **data}


@lru_cache(maxsize=1)
def review_data():
    return load_review()


def save_review(data, path=None):
    stamps = {section: dict(sorted(data["stamps"].get(section, {}).items())) for section in SECTIONS}
    texts = {language: sorted(set(data["templateTexts"].get(language, ()))) for language in LANGUAGES}
    content = json.dumps({"schema": SCHEMA, "templateTexts": texts, "stamps": stamps}, ensure_ascii=False, indent=1)
    Path(path or REVIEW).write_text(content + "\n", encoding="utf-8")
    review_data.cache_clear()


def recorded_template_texts():
    return (text for texts in review_data()["templateTexts"].values() for text in texts)


@lru_cache(maxsize=1)
def _items():
    """Every item but currencies by English name; a unique wins over a base of the same name."""
    rows = [row for row in catalogue()["items"] if row.get("kind") != "currency"]
    return {row["name"]: row for row in sorted(rows, key=lambda row: row.get("kind") == "unique")}


@lru_cache(maxsize=1)
def _nodes():
    return {str(ident): row for _, ident, row, _ in node_rows(catalogue())}


def _clean(text):
    return " ".join(str(text or "").split())


def game_text(section, ident):
    """The English game text a hand text explains, or None when the catalogue no longer has the entry."""
    from poe2_lexicon_explain import augments, currencies
    if section == "currency":
        row = currencies().get(ident)
        if not row:
            return None
        parts = [row.get("name"), (row.get("description") or {}).get("en")]
        for slot, effects in sorted(augments().get(ident, {}).items()):
            parts.append(f"{slot}: " + " | ".join(effects.get("en", ())))
    elif section == "items":
        row = _items().get(ident)
        if not row:
            return None
        parts = [row["name"], (row.get("item") or {}).get("implicit"), *row.get("stats", ()), *row.get("variants", ()),
                 (row.get("description") or {}).get("en")]
    else:
        row = _nodes().get(str(ident))
        if not row:
            return None
        parts = [row.get("name"), *row.get("stats", ())]
    return "\n".join(_clean(part) for part in parts if part)


def fingerprint(text):
    return "sha256:" + sha256(text.encode("utf-8")).hexdigest()[:16]


def stamp(section, ident):
    return review_data()["stamps"].get(section, {}).get(str(ident))


def needs_review(section, ident):
    """True when the game text changed since the hand text was last checked."""
    current, recorded = game_text(section, ident), stamp(section, ident)
    return bool(recorded and current is not None and fingerprint(current) != recorded["game"])


def entry_key(entry):
    """(section, ID) of the hand text a lexicon entry shows, or None."""
    target = entry.target
    row = target.get("row") or {}
    if target["group"] == "items" and target.get("facet") == "currency":
        key = ("currency", row.get("currencyId"))
    elif target["group"] == "items":
        key = ("items", row.get("name"))
    elif target["group"] == "nodes":
        key = ("nodes", str(target.get("ident")))
    else:
        return None
    return key if key[1] in lexicon_practice().get(key[0], {}) else None


def entry_needs_review(entry):
    key = entry_key(entry)
    return bool(key and needs_review(*key))


def authored_paragraphs(section, ident, language):
    from poe2_lexicon_explain import localized_copy
    note = lexicon_practice()[section][str(ident)]
    texts = [note.get("summary"), note.get("notice"), *note.get("article", ())]
    return [text for text in (localized_copy(value, language) for value in texts if value) if text]


def linked_terms(section, ident, indexes):
    """Glossary entry IDs the hand text links, per language. indexes: {language: (index, exact)}."""
    from poe2_r18_features import term_key
    from poe2_term_tooltip import tooltip_spans
    result = {}
    for language in LANGUAGES:
        index, exact = indexes[language]
        found = set()
        for text in authored_paragraphs(section, ident, language):
            for start, end in tooltip_spans(text, index, exact):
                article = index.get(term_key(text[start:end]))
                if article:
                    found.add(article[-1])
        result[language] = sorted(found)
    return result


def tooltip_indexes(lexicon=None):
    """The tooltip index of the shipped glossary, as the stamps record it (no live website data)."""
    from poe2_lexicon import merge_published_lexicon
    from poe2_term_tooltip import tooltip_terms
    lexicon = merge_published_lexicon(None) if lexicon is None else lexicon
    return {language: tooltip_terms(lexicon, language, include_ids=True) for language in LANGUAGES}


def data_patch():
    from poe2_shared_content import SHARED
    return SHARED.current("lexicon.v1.json").get("source", {}).get("patch", "")


def make_stamp(section, ident, indexes):
    return {"game": fingerprint(game_text(section, ident) or ""), "patch": data_patch(),
            "checked": date.today().isoformat(), "terms": linked_terms(section, ident, indexes)}
