"""Campaign instructions driven by the current area and confirmed checklist goals."""
from dataclasses import dataclass

from poe2_focus_act2 import ACT_TWO_ZONES, act_two_steps
from poe2_focus_act3 import ACT_THREE_ZONES, act_three_steps
from poe2_focus_act4 import ACT_FOUR_ZONES, act_four_steps
from poe2_language import CATALOG, display_label
from poe2_focus_steps import step
from poe2_r18_features import area_key


@dataclass(frozen=True)
class FocusView:
    current: str
    following: str
    check_id: str | None
    previous_check_id: str | None
    next_zone: str | None


FIRST_GEM = "run:hud-c08cfb3505695fb4d9e52eaa"
FIRST_TWO_RUNES = "route:a1-red-vale-obelisks"
THIRD_RUNE = "boss:rust-king"
RENLY_SPIKES = "run:red-vale-renly"
SPIKES_USED = "run:focus-a1-spikes-used"
UNA_QUEST = "run:grelwood-una"
GEONOR = "boss:geonor"
DEVOURER = "boss:devourer"
DEVOURER_REWARD = "run:devourer-support"
LACHLANN = "boss:lachlann"
LACHLANN_RING = "run:focus-a1-lachlann-ring"
EXECUTIONER = "boss:executioner"
LEITIS_REWARD = "route:a1-ogham-village"
FARROW_TOME = "run:a1-lost-catacombs-farrow"
FARROW_ANVIL = "run:a1-lost-catacombs-anvil"
BEIRA_REWARD = "run:beira-reward"
CROWBELL_REWARD = "route:a1-hunting-blood"
FREYTHORN_REWARD = "run:freythorn-reward"
FINN_CHARM = "run:freythorn-finn-charm"
UNA_LUTE_FOUND = "run:focus-a1-una-lute-found"
UNA_LUTE_REWARD = "route:a1-una-lute"
CANDLEMASS_REWARD = "route:a1-candlemass"
MANOR_ROUTE = "run:hud-9d7f24611022339eefe8e6e2"

LEAVE_CAMP = step(
    "Nimm den Ausgang nach Lichtfall.",
    "Nimm den Ausgang nach Clearfell.",
    "Take the exit to Clearfell.", to="Clearfell",
)
RENLY_FIRST_GEM = step(
    "Sprich beim ersten Besuch mit Renly und hol deine Gemme ab.",
    "Sprich beim ersten Besuch mit Renly und hol deine Gem ab.",
    "Speak to Renly on your first visit and claim your gem.", check=FIRST_GEM,
)
RETURN_TO_GRELWOOD = step(
    "Kehre in den Grelwald zurück.",
    "Kehre in den Grelwood zurück.",
    "Return to the Grelwood.", to="The Grelwood",
)
RETURN_TO_CAMP = step(
    "Kehre ins Lichtfall-Lager zurück.",
    "Kehre ins Clearfell Encampment zurück.",
    "Return to Clearfell Encampment.", to="Clearfell Encampment",
)
RETURN_TO_CEMETERY = step(
    "Kehre zum Friedhof der Ewigen zurück.",
    "Kehre ins Cemetery of the Eternals zurück.",
    "Return to the Cemetery of the Eternals.", to="Cemetery of the Eternals",
)
RENLY = step(
    "Tausche bei Renly deine drei Runen gegen die Runenstacheln.",
    "Tausche bei Renly deine drei Runen gegen die Runed Spikes.",
    "Trade your three runes for Runed Spikes at Renly.", check=RENLY_SPIKES, blocks_exit=True,
)
USE_SPIKES = step(
    "Setze die Runenstacheln am Baum der Seelen ein.",
    "Setze die Runed Spikes am Tree of Souls ein.",
    "Use the Runed Spikes at the Tree of Souls.", check=SPIKES_USED,
)
UNA = step(
    "Sprich mit Una über den Baum der Seelen.",
    "Sprich mit Una über den Tree of Souls.",
    "Speak to Una about the Tree of Souls.",
    check=UNA_QUEST,
)
GRIM_TANGLE = step(
    "Folge den leuchtenden Pilzen zum Düsteren Dickicht.",
    "Folge den leuchtenden Pilzen zum Grim Tangle.",
    "Follow the glowing mushrooms to the Grim Tangle.", to="The Grim Tangle",
)
ACT_TWO = step(
    "Sprich mit dem Verhüllten, um nach Akt 2 weiterzureisen.",
    "Sprich mit dem Hooded One, um nach Akt 2 weiterzureisen.",
    "Speak to the Hooded One to travel to Act 2.", to="Vastiri Outskirts",
)
GEONOR_CLEAR = step(
    "Ist Graf Geonor gefallen? Bestätige den Sieg. Falls er noch lebt, kehre ins Herrenhaus zurück.",
    "Ist Count Geonor gefallen? Bestätige den Sieg. Falls er noch lebt, kehre nach Ogham Manor zurück.",
    "Confirm the victory if Count Geonor has fallen. If he is still alive, return to Ogham Manor.",
    check=GEONOR, blocks_exit=True,
)
CHECK_TOWN_QUEST = step(
    "Schau im Aufgabenbuch nach, wer im Lager auf dich wartet.",
    "Schau im Questlog nach, wer im Lager auf dich wartet.",
    "Check your quest log to see who is waiting for you in camp.",
)
RETURN_TO_HUNTING_GROUNDS = step(
    "Kehre zu den Jagdgründen zurück.",
    "Kehre zu den Hunting Grounds zurück.",
    "Return to the Hunting Grounds.", to="Hunting Grounds",
)
TO_FREYTHORN = step(
    "Such das Ritual nahe der Mitte der Jagdgründe. Die violetten Heuschrecken weisen den Weg nach Freydorn.",
    "Such das Ritual nahe der Mitte der Hunting Grounds. Die violetten Heuschrecken weisen den Weg nach Freythorn.",
    "Find the ritual near the centre of the Hunting Grounds. The purple locusts point towards Freythorn.",
    to="Freythorn",
)
TO_FARMLANDS = step(
    "Suche nahe dem Ritualaltar die Hauptstraße zu den Ackerlanden von Ogham.",
    "Suche nahe dem Ritualaltar die Hauptstraße nach Ogham Farmlands.",
    "Find the main road near the ritual altar and follow it to Ogham Farmlands.",
    to="Ogham Farmlands",
)
TO_VILLAGE = step(
    "Folge dem gepflasterten Hauptweg nach Dorf Ogham.",
    "Folge dem gepflasterten Hauptweg nach Ogham Village.",
    "Follow the paved main road to Ogham Village.", to="Ogham Village",
)
TO_RAMPARTS = step(
    "Geh weiter zu den Festungsmauern des Herrenhauses.",
    "Geh weiter zu den Manor Ramparts.",
    "Continue to the Manor Ramparts.", to="The Manor Ramparts",
)
CROWBELL = step(
    "Blutspur oder Tierkadaver nahe dem Ritualaltar weisen zur Glockenkrähe. Besiege sie und benutze das Buch der Spezialisierung für +2 passive Fertigkeitspunkte für Waffensets.",
    "Blutspur oder Tierkadaver nahe dem Ritualaltar weisen zur Crowbell. Besiege sie und benutze das Book of Specialisation für +2 Waffen-Set-Passivpunkte.",
    "Look for a blood trail or animal carcass near the ritual altar to find the Crowbell. Defeat it and use the Book of Specialisation for +2 Weapon Set Passive Skill Points.",
    check=CROWBELL_REWARD, blocks_exit=True,
)
FREYTHORN_SKULL = step(
    "Benutze den Blühenden Gemmenschädel für +30 Wille.",
    "Benutze den Gembloom Skull für +30 Spirit.",
    "Use the Gembloom Skull for +30 Spirit.", check=FREYTHORN_REWARD, blocks_exit=True,
)
UNA_LUTE_PICKUP = step(
    "Such beim Kontrollpunkt nach Unas Hütte neben dem Schuppen mit den Karren. Nimm Unas Laute aus der Truhe.",
    "Such beim Checkpoint nach Una's Hut neben dem Schuppen mit den Karren. Nimm Una's Lute aus der Truhe.",
    "Find Una's Hut by the checkpoint and the shed with carts. Take Una's Lute from the chest.",
    check=UNA_LUTE_FOUND, blocks_exit=True,
)
UNA_LUTE_BOOK = step(
    "Gib Una ihre Laute und benutze das Buch der Spezialisierung für +2 passive Fertigkeitspunkte für Waffensets.",
    "Bring Una ihre Lute und benutze das Book of Specialisation für +2 Waffen-Set-Passivpunkte.",
    "Give Una her lute and use the Book of Specialisation for +2 Weapon Set Passive Skill Points.",
    check=UNA_LUTE_REWARD, blocks_exit=True,
)
UNA_RING = step(
    "Bring Lachlanns Ring zu Una.", "Bring Lachlanns Ring zu Una.",
    "Bring Lachlann's ring to Una.", check=LACHLANN_RING,
)
RENLY_DEVOURER = step(
    "Hol bei Renly die ungeschnittene Unterstützungsgemme und 100 Gold für den Verschlinger ab.",
    "Hol bei Renly die Uncut Support Gem und 100 Gold für The Devourer ab.",
    "Claim the Uncut Support Gem and 100 Gold from Renly for defeating the Devourer.", check=DEVOURER_REWARD,
)
FINN_REWARD = step(
    "Hol bei Finn die Saphir-Phiole für den Sieg in Freydorn ab.",
    "Hol bei Finn den Sapphire Charm für den Sieg in Freythorn ab.",
    "Claim the Sapphire Charm from Finn for the victory in Freythorn.", check=FINN_CHARM,
)
LEITIS_GEM = step(
    "Sprich mit Leitis, um die ungeschnittene Fertigkeitengemme abzuholen.",
    "Sprich mit Leitis, um die Uncut Skill Gem abzuholen.",
    "Speak to Leitis to claim the Uncut Skill Gem.", check=LEITIS_REWARD,
)
FARROW_CRAFT = step(
    "Sprich mit Farrow und bearbeite mit Verisium eine Rüstung am Amboss.",
    "Sprich mit Farrow und bearbeite mit Verisium eine Rüstung am Anvil.",
    "Speak to Farrow and use Verisium to reforge armour at the anvil.", check=FARROW_ANVIL,
)


def resume_in(german, hybrid, english, zone):
    return step(f"Setze die Kampagne {german} fort.", f"Setze die Kampagne {hybrid} fort.",
                f"Continue the campaign in {english}.", to=zone)


# Read from the furthest campaign area back to the start. A confirmed milestone can
# outweigh an older waypoint visit, including when the recent location log is empty.
TOWN_RETURNS = (
    (("manor ramparts",), (EXECUTIONER, LEITIS_REWARD, "run:hud-b3a837151b213741c48ed90c"),
     resume_in("an den Festungsmauern des Herrenhauses", "bei den Manor Ramparts", "the Manor Ramparts", "The Manor Ramparts")),
    (("ogham village",), ("run:hud-7eb3dfb550b89bec8b0fe243",),
     resume_in("im Dorf Ogham", "in Ogham Village", "Ogham Village", "Ogham Village")),
    (("ogham farmlands",), (UNA_LUTE_FOUND, UNA_LUTE_REWARD, FARROW_TOME, FARROW_ANVIL, "run:farmlands-waypoint"),
     resume_in("im Ackerland von Ogham", "in den Ogham Farmlands", "Ogham Farmlands", "Ogham Farmlands")),
    (("hunting grounds", "freythorn"), (CROWBELL_REWARD, FREYTHORN_REWARD, FINN_CHARM),
     resume_in("in den Jagdgründen", "in den Hunting Grounds", "the Hunting Grounds", "Hunting Grounds")),
    (("cemetery of the eternals", "mausoleum of the praetor", "tomb of the consort"),
     ("boss:asinia", "boss:draven", LACHLANN, LACHLANN_RING), RETURN_TO_CEMETERY),
    (("grim tangle",), (), resume_in("im Düsteren Dickicht", "im Grim Tangle", "the Grim Tangle", "The Grim Tangle")),
    ((), (RENLY_SPIKES, SPIKES_USED, UNA_QUEST), RETURN_TO_GRELWOOD),
    (("red vale",), (FIRST_TWO_RUNES, THIRD_RUNE),
     resume_in("im Roten Tal", "im Red Vale", "the Red Vale", "The Red Vale")),
    (("grelwood",), (), RETURN_TO_GRELWOOD),
    (("clearfell", "mud burrow"), (BEIRA_REWARD, DEVOURER, DEVOURER_REWARD),
     resume_in("in Lichtfall", "in Clearfell", "Clearfell", "Clearfell")),
)

LACHLANN_FIGHT = step(
    "Öffne mit beiden Schlüsselhälften das Tor, sprich mit Lachlann und besiege ihn.",
    "Öffne mit beiden Memorial Key Pieces das Memorial Gate, sprich mit Lachlann und besiege ihn.",
    "Use both Memorial Key Pieces to open the Memorial Gate. Speak to Lachlann and defeat him.",
    check=LACHLANN,
)
TO_HUNTING_GROUNDS = step(
    "Geh durch den Ausgang zu den Jagdgründen.",
    "Geh durch den Ausgang zu den Hunting Grounds.",
    "Take the exit to the Hunting Grounds.", to="Hunting Grounds",
)

AREA_STEPS = {
    "riverbank": (
        step("Hol deine Waffe und Gemme. Folge dem Ufer und besiege den Aufgedunsenen Müller.",
             "Hol deine Waffe und Gem. Folge dem Ufer und besiege The Bloated Miller.",
             "Pick up your weapon and gem. Follow the river and defeat the Bloated Miller.", check="boss:miller"),
        RETURN_TO_CAMP,
    ),
    "clearfell": (
        step("Besiege Beira bei den vereisten Baumstämmen und benutze den Kopf des Winterwolfs für +10 % Kältewiderstand.",
             "Besiege Beira bei den vereisten Baumstämmen und benutze den Head of the Winter Wolf für +10 % Cold Resistance.",
             "Defeat Beira by the frozen logs and use the Head of the Winter Wolf for +10% Cold Resistance.",
             check=BEIRA_REWARD, blocks_exit=True),
        step("Folge dem Gebietsrand bis zum Ausgang in den Grelwald.",
             "Folge dem Gebietsrand bis zum Ausgang in den Grelwood.",
             "Follow the edge of the area to the Grelwood.", to="The Grelwood"),
    ),
    "mud burrow": (
        step("Besiege den Verschlinger.", "Besiege The Devourer.",
             "Defeat the Devourer.", check=DEVOURER),
        RETURN_TO_CAMP,
    ),
    "grim tangle": (
        step("Suche zwischen den Särgen den Ausgang zum Friedhof der Ewigen.",
             "Suche zwischen den Särgen den Ausgang zum Cemetery of the Eternals.",
             "Look for the exit to the Cemetery of the Eternals among the coffins.", to="Cemetery of the Eternals"),
    ),
    "mausoleum of the praetor": (
        step("Suche hinter dem runden Raum Draven. Besiege ihn und nimm seine Schlüsselhälfte mit.",
             "Suche hinter dem runden Raum Draven. Besiege ihn und nimm sein Memorial Key Piece mit.",
             "Look beyond the round room for Draven. Defeat him and take his Memorial Key Piece.", check="boss:draven"),
        RETURN_TO_CEMETERY,
    ),
    "tomb of the consort": (
        step("Suche Asinia in den Seitengängen. Besiege sie und nimm ihre Schlüsselhälfte mit.",
             "Suche Asinia in den Seitengängen. Besiege sie und nimm ihr Memorial Key Piece mit.",
             "Look for Asinia in the side passages. Defeat her and take her Memorial Key Piece.", check="boss:asinia"),
        RETURN_TO_CEMETERY,
    ),
    "freythorn": (
        step("Schließe drei kleine Rituale ab und besiege am großen Altar den König in den Nebeln.",
             "Schließe drei kleine Rituale ab und besiege am großen Altar The King in the Mists.",
             "Complete three small rituals and defeat the King in the Mists at the main altar.",
             check="route:a1-freythorn-rituals"),
        FREYTHORN_SKULL,
        RETURN_TO_HUNTING_GROUNDS,
    ),
    "ogham village": (
        step("Besiege den Henker. Benutze danach den Hebel, um Leitis zu befreien.",
             "Besiege The Executioner. Benutze danach den Hebel, um Leitis zu befreien.",
             "Defeat the Executioner, then pull the lever to free Leitis.", check=EXECUTIONER),
        TO_RAMPARTS,
    ),
    "manor ramparts": (
        step("Folge dem U-förmigen Weg zum Herrenhaus von Ogham.",
             "Folge dem U-förmigen Weg nach Ogham Manor.",
             "Follow the U-shaped path to Ogham Manor.", to="Ogham Manor"),
    ),
    "ogham manor": (
        step("Besiege Lichtmess in den äußeren Räumen der ersten Etage und benutze die Essenz der Kerzenmasse für +20 maximales Leben.",
             "Besiege Candlemass in den äußeren Räumen der ersten Etage und benutze Candlemass' Essence für +20 Maximum Life.",
             "Defeat Candlemass in the outer rooms of the first floor and use Candlemass' Essence for +20 Maximum Life.",
             check=CANDLEMASS_REWARD, blocks_exit=True),
        step("Suche Brücken und Treppen zur letzten Etage. Besiege dort Graf Geonor.",
             "Suche Brücken und Treppen zur letzten Etage. Besiege dort Count Geonor.",
             "Use the bridges and stairs to reach the top floor and defeat Count Geonor.", check=GEONOR),
        RETURN_TO_CAMP,
    ),
    "lost catacombs": (
        step("Ruf Farrow herbei und sprich mit ihm über den Folianten.",
             "Ruf Farrow herbei und sprich mit ihm über den Tome.",
             "Summon Farrow and speak to him about the Tome.", check=FARROW_TOME),
        RETURN_TO_CAMP,
    ),
}

LOCALIZED_ZONE_KEYS = {
    area_key(row["de"]): area_key(row.get("en") or key)
    for key, row in CATALOG.get("areas", {}).items() if row.get("de")
}
ZONE_ALIASES = {
    "freydorn": "freythorn",
    "iron manor": "ogham manor",
    "ackerlande von ogham": "ogham farmlands",
    "dreadnaught": "dreadnought",
    "dreadnaught vanguard": "dreadnought vanguard",
    "vorhut der festungskarawane": "dreadnought vanguard",
    "utzaal (past)": "utzaal",
    "black chambers (past)": "black chambers",
    "ziggurat encampment (present)": "ziggurat encampment",
    "fernstation": "deserted post",
    "brunnen der seelen": "well of souls",
    "shark pit": "whakapanu island",
}
LATER_ACT_ROUTES = {
    **dict.fromkeys(ACT_TWO_ZONES, act_two_steps),
    **dict.fromkeys(ACT_THREE_ZONES, act_three_steps),
    **dict.fromkeys(ACT_FOUR_ZONES, act_four_steps),
}


def focus_zone_key(zone):
    key = area_key(zone)
    return ZONE_ALIASES.get(key, LOCALIZED_ZONE_KEYS.get(key, key))


def _town_route(checked, recent):
    campaign_checks = {key for key, value in checked.items() if value and not key.startswith("setup:")}
    if recent and recent[-1] == "riverbank" and campaign_checks <= {"boss:miller", FIRST_GEM}:
        return RENLY_FIRST_GEM, LEAVE_CAMP
    if "ogham manor" in recent or any(checked.get(key) for key in (GEONOR, CANDLEMASS_REWARD, MANOR_ROUTE)):
        if not checked.get(CANDLEMASS_REWARD):
            return (step("Kehre für den permanenten Lebensbonus von Lichtmess zum Herrenhaus von Ogham zurück.",
                         "Kehre für den permanenten Lebensbonus von Candlemass nach Ogham Manor zurück.",
                         "Return to Ogham Manor for Candlemass' permanent life bonus.", to="Ogham Manor"),)
        return GEONOR_CLEAR, ACT_TWO
    for areas, milestones, destination in TOWN_RETURNS:
        if any(area in recent for area in areas) or any(checked.get(key) for key in milestones):
            return (destination,)
    if ("riverbank" in recent or checked.get("boss:miller") or checked.get(FIRST_GEM)
            or not recent and not campaign_checks):
        return RENLY_FIRST_GEM, LEAVE_CAMP
    return (CHECK_TOWN_QUEST,)


def _town_steps(checked, recent):
    route = _town_route(checked, recent)
    tree_stage = route[-1].destination in {"The Red Vale", "The Grelwood"}
    ready_for_renly = (checked.get(FIRST_TWO_RUNES) and checked.get(THIRD_RUNE)
                       and not (checked.get(SPIKES_USED) or checked.get(UNA_QUEST)))
    hand_ins = (
        (tree_stage and ready_for_renly, RENLY),
        (tree_stage and checked.get(SPIKES_USED), UNA),
        (checked.get(LACHLANN) or checked.get(LACHLANN_RING), UNA_RING),
        (checked.get(UNA_LUTE_FOUND) or checked.get(UNA_LUTE_REWARD), UNA_LUTE_BOOK),
        (checked.get(DEVOURER) or checked.get(DEVOURER_REWARD), RENLY_DEVOURER),
        (checked.get(FREYTHORN_REWARD) and not checked.get(GEONOR), FINN_REWARD),
        (checked.get(EXECUTIONER) or checked.get(LEITIS_REWARD), LEITIS_GEM),
        (checked.get(FARROW_TOME) or checked.get(FARROW_ANVIL), FARROW_CRAFT),
    )
    return tuple(task for available, task in hand_ins if available) + route


def _cemetery_steps(checked):
    if checked.get(LACHLANN_RING):
        return (TO_HUNTING_GROUNDS,)
    if checked.get(LACHLANN):
        return LACHLANN_FIGHT, RETURN_TO_CAMP
    asinia = checked.get("boss:asinia")
    draven = checked.get("boss:draven")
    if not asinia and not draven:
        return (
            step("Such nahe der Außenmauer einen der beiden Grabeingänge. Nimm den, den du zuerst findest.",
                 "Such nahe der Außenmauer einen der beiden Grabeingänge. Nimm den, den du zuerst findest.",
                 "Look near the outer wall for either tomb entrance. Take the first one you find."),
            step("Hol dort die erste Schlüsselhälfte.", "Hol dort das erste Memorial Key Piece.",
                 "Recover your first Memorial Key Piece."),
        )
    if not asinia:
        return (step("Such das Grabmal der Gemahlin für Asinias Schlüsselhälfte.",
                     "Such das Tomb of the Consort für Asinias Memorial Key Piece.",
                     "Find the Tomb of the Consort for Asinia's Memorial Key Piece.", to="Tomb of the Consort"),)
    if not draven:
        return (step("Such das Mausoleum des Prätors für Dravens Schlüsselhälfte.",
                     "Such das Mausoleum of the Praetor für Dravens Memorial Key Piece.",
                     "Find the Mausoleum of the Praetor for Draven's Memorial Key Piece.", to="Mausoleum of the Praetor"),)
    return LACHLANN_FIGHT, RETURN_TO_CAMP


def _steps(zone, checked, recent):
    if route := LATER_ACT_ROUTES.get(zone):
        return route(zone, checked, recent)
    if zone == "clearfell encampment":
        return _town_steps(checked, recent)
    if zone == "cemetery of the eternals":
        return _cemetery_steps(checked)
    if zone == "mud burrow" and checked.get(DEVOURER_REWARD):
        return (step("Kehre nach Lichtfall zurück.", "Kehre nach Clearfell zurück.",
                     "Return to Clearfell.", to="Clearfell"),)
    if zone == "hunting grounds":
        return CROWBELL, TO_FARMLANDS if checked.get(FREYTHORN_REWARD) else TO_FREYTHORN
    if zone == "freythorn" and checked.get(FREYTHORN_REWARD):
        return FREYTHORN_SKULL, RETURN_TO_HUNTING_GROUNDS
    if zone == "ogham farmlands":
        if checked.get(UNA_LUTE_REWARD):
            return UNA_LUTE_BOOK, TO_VILLAGE
        return (
            UNA_LUTE_PICKUP,
            step("Bring Unas Laute zu Una ins Lichtfall-Lager.",
                 "Bring Una's Lute zu Una ins Clearfell Encampment.",
                 "Take Una's Lute to Una in Clearfell Encampment.", to="Clearfell Encampment"),
        )
    if zone == "ogham village" and checked.get(LEITIS_REWARD) and not checked.get(EXECUTIONER):
        return (TO_RAMPARTS,)
    if zone == "grelwood":
        if checked.get(UNA_QUEST):
            return (UNA, GRIM_TANGLE)
        if checked.get(SPIKES_USED):
            return USE_SPIKES, RETURN_TO_CAMP
        if checked.get(RENLY_SPIKES):
            return RENLY, USE_SPIKES, RETURN_TO_CAMP
        if checked.get(FIRST_TWO_RUNES) and checked.get(THIRD_RUNE):
            return (RETURN_TO_CAMP,)
        if recent and recent[-1] == "red vale":
            return (step("Hast du alle drei Runen? Geh zu Renly. Sonst kehr ins Rote Tal zurück.",
                         "Hast du alle drei Runen? Geh zu Renly. Sonst kehr ins Red Vale zurück.",
                         "Got all three runes? Go to Renly. If any are missing, return to the Red Vale."),)
        return (step("Folge dem Fluss aufwärts zum Ausgang ins Rote Tal.",
                     "Folge dem Fluss aufwärts zum Ausgang ins Red Vale.",
                     "Follow the river upstream to the Red Vale.", to="The Red Vale"),)
    if zone == "red vale":
        if checked.get(RENLY_SPIKES):
            return RENLY, RETURN_TO_GRELWOOD
        return (
            step("Hol je eine Rune von den ersten beiden Obelisken aus Rost.",
                 "Hol je eine Rune von den ersten beiden Obelisks of Rust.",
                 "Collect one rune from each of the first two Obelisks of Rust.", check=FIRST_TWO_RUNES),
            step("Besiege den Rostkönig am dritten Obelisken und nimm die letzte Rune mit.",
                 "Besiege The Rust King am dritten Obelisk und nimm die letzte Rune mit.",
                 "Defeat the Rust King at the third obelisk and collect the final rune.", check=THIRD_RUNE),
            RETURN_TO_CAMP,
        )
    return AREA_STEPS.get(zone, ())


def _pending(steps, checked):
    return [item for item in steps if not item.check or not checked.get(item.check)]


def focus_view(zone, checked, language, visited=()):
    """Return a focus card. Zone history supplies context, never quest completion."""
    key = focus_zone_key(zone)
    recent = tuple(area for value in visited if (area := focus_zone_key(value)) and area != key)
    steps = _steps(key, checked, recent)
    pending = _pending(steps, checked)
    if not pending:
        return None

    current = pending[0]
    first_act = key not in LATER_ACT_ROUTES
    following = pending[1:2] if first_act and not current.leaves_area else []
    if current.blocks_exit and following and following[0].leaves_area:
        following = []

    past = None
    # Later acts can reorder their steps after a hand-in. The HUD uses its actual confirmation order there.
    if first_act:
        for item in steps:
            if item is current:
                break
            if item.check and checked.get(item.check):
                past = item.check
    return FocusView(
        display_label(current.text, language),
        display_label(following[0].text, language) if following else "",
        current.check,
        past,
        current.destination,
    )
