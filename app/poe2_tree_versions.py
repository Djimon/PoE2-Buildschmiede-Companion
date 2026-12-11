"""The passive tree the build views draw: the game's tree in the catalogue.

tools/import_passive_tree.py writes it from PoE2DB's export of the game client into the catalogue's plannerTree
and node records. There is one tree; the 0.5 tree and the switchable 1.0 preview are gone. A build's targetPatch
and treeVersion no longer pick a tree, its node IDs are the game's in either case.
"""

from poe2_lexicon import catalogue


def tree_catalogue():
    """The catalogue as the tree views read it: plannerTree and the node records."""
    return catalogue()


def planner_tree():
    return catalogue().get("plannerTree", {})


def website_ids():
    """The website's own IDs of 1.0 nodes and the game's ID of each.

    Builds saved with the Schmiedeplan's reconstructed 1.0 tree name new ascendancy nodes by such IDs (11201879426
    for Bannerlord). Since plugin 0.9.11-rc.26.22.31.40.1 the website draws the game's tree and maps them itself.
    """
    return planner_tree().get("websiteIds") or {}


def game_node_ids(setup):
    """The setup with the game's IDs wherever it names a node by the website's own ID; changed in place."""
    ids = website_ids()
    if not ids or not isinstance(setup, dict):
        return setup

    def game(value):
        return ids.get(value, value) if isinstance(value, str) else value

    def unique(values):
        return list(dict.fromkeys(game(value) for value in values))

    # Two old IDs can name one game node (a placeholder and the node it stood for); it counts once, as on the website.
    if isinstance(setup.get("tree"), dict):
        setup["tree"] = {path: unique(nodes) if isinstance(nodes, list) else nodes
                         for path, nodes in setup["tree"].items()}
    for field in ("treeOptions", "treeNotes"):
        if isinstance(setup.get(field), dict):
            setup[field] = {game(node): value for node, value in setup[field].items()}
    if isinstance(setup.get("treeOrder"), list):
        order, seen = [], set()
        for row in setup["treeOrder"]:
            row = {**row, "id": game(row.get("id"))} if isinstance(row, dict) else game(row)
            key = (row.get("group"), row.get("id")) if isinstance(row, dict) else row
            if key not in seen:
                seen.add(key)
                order.append(row)
        setup["treeOrder"] = order
    if isinstance(setup.get("clusterEnds"), list):
        setup["clusterEnds"] = unique(setup["clusterEnds"])
    for item in setup["gear"].values() if isinstance(setup.get("gear"), dict) else ():
        if isinstance(item, dict) and "node" in item:
            item["node"] = game(item["node"])
    return setup


def game_build_ids(build):
    """A whole build with the game's node IDs: its own setup, each phase's and each bundled build's; in place."""
    if not isinstance(build, dict):
        return build
    game_node_ids(build)
    for phase in build.get("phases") or ():
        if isinstance(phase, dict):
            game_node_ids(phase.get("setup"))
    for entry in build.get("builds") or ():
        game_build_ids(entry)
    return build
