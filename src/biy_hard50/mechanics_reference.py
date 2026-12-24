"""Solution-neutral, vocabulary-scoped mechanics text for solver prompts.

The benchmark supplies an initial state, not a tutorial.  Nevertheless, a
planning benchmark must define its transition system.  This module gives every
symbolic task the same compact core contract and adds definitions only for
mechanics whose word tiles or initial parsed rules occur in that task.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from .solver_observations_v3 import normalize_solver_observation_v3


MECHANICS_REFERENCE_VERSION_2 = "biy-mechanics-reference/2"

_ALWAYS_PROPERTIES = {"push", "stop", "win", "you"}

_PROPERTY_ORDER = (
    "you",
    "push",
    "pull",
    "stop",
    "win",
    "defeat",
    "sink",
    "weak",
    "hot",
    "melt",
    "open",
    "shut",
    "move",
    "shift",
    "tele",
    "swap",
    "fall",
    "more",
    "float",
    "word",
    "up",
    "right",
    "down",
    "left",
    "sleep",
    "hide",
    "bonus",
    "done",
    "end",
    "red",
    "blue",
    "best",
)

_PROPERTY_DEFINITIONS = {
    "you": (
        "YOU — every unit with YOU receives the directional command. If "
        "there are several, all attempt it; one being blocked does not stop "
        "the others. An awake YOU faces the commanded direction even if "
        "blocked. WAIT gives YOU no displacement and does not change facing."
    ),
    "push": (
        "PUSH — a moving unit pushes it one cell in the same direction only "
        "if the entire contiguous PUSH chain has a legal destination; "
        "otherwise the mover and chain stay. Text is PUSH by the engine base "
        "rule. A unit with both STOP and PUSH is pushable."
    ),
    "pull": (
        "PULL — after a successful move, a PULL unit immediately behind the "
        "mover is dragged into the mover's vacated cell; compatible pull "
        "chains can propagate. PULL alone blocks being pushed from the front; "
        "a unit with both PULL and PUSH can be pushed."
    ),
    "stop": (
        "STOP — blocks entry. STOP by itself is not pushable. If STOP is "
        "removed and PUSH is absent, the unit remains where it is but becomes "
        "passable/overlappable; removing STOP never creates PUSH."
    ),
    "win": (
        "WIN — the level wins when a surviving YOU unit overlaps a WIN unit "
        "on the same plane. Names and sprites such as FLAG have "
        "no built-in WIN behavior."
    ),
    "defeat": (
        "DEFEAT — on a same-plane overlap, destroys overlapping units that "
        "have YOU. Other occupants survive unless another effect applies."
    ),
    "sink": (
        "SINK — when it overlaps another unit on the same plane, the "
        "SINK unit and overlapping unit are both destroyed; SINK does not "
        "normally remain after consuming something."
    ),
    "weak": (
        "WEAK — is destroyed when a same-plane other unit shares its "
        "cell or moves into it; a moving WEAK unit also dies if its own move "
        "is blocked, including by the edge. The other unit normally survives."
    ),
    "hot": (
        "HOT — destroys overlapping same-plane MELT units; HOT survives."
    ),
    "melt": "MELT — is destroyed by overlapping same-plane HOT units.",
    "open": (
        "OPEN — same-plane OPEN and SHUT objects sharing a cell destroy "
        "each other."
    ),
    "shut": (
        "SHUT — same-plane OPEN and SHUT objects sharing a cell destroy "
        "each other."
    ),
    "move": (
        "MOVE — in the automatic phase of every turn, including WAIT, it "
        "attempts one cell in its facing direction after any directional YOU "
        "movement and can push PUSH chains. If blocked, it turns 180 degrees "
        "and attempts the opposite step in that same turn; if also blocked, "
        "it stays facing the opposite direction."
    ),
    "shift": (
        "SHIFT — after YOU and MOVE movement, it moves each other same-plane "
        "unit sharing its cell one step in the SHIFT "
        "unit's facing direction, subject to collision/push rules, and gives "
        "the shifted unit that facing. This can happen on the turn a unit "
        "enters the SHIFT cell."
    ),
    "tele": (
        "TELE — sends each other same-plane, different-noun occupant to "
        "another TELE instance of the teleporter's noun, regardless of "
        "destination occupancy, while retaining the transported unit's "
        "facing. With more than two matches the engine selects a destination "
        "from hidden random state that this observation does not expose."
    ),
    "swap": (
        "SWAP — when movement brings a unit into a SWAP unit's cell, the "
        "destination unit is moved to the mover's former cell; a moving SWAP "
        "unit likewise swaps with destination occupants."
    ),
    "fall": (
        "FALL — during turn effects, moves straight down, not in its facing "
        "direction, repeatedly until the next step is blocked or reaches the "
        "edge. It stops above STOP/PUSH/PULL rather than pushing them and can "
        "pass through nonblocking units."
    ),
    "more": (
        "MORE — each turn attempts to copy the unit into each cardinally "
        "adjacent playable cell unless it is the edge, already contains that "
        "same object type, or contains STOP, PUSH, or PULL. A copy may overlap "
        "other nonblocking units."
    ),
    "float": (
        "FLOAT — marks a unit airborne for overlap-triggered effects. WIN, "
        "DEFEAT, SINK, WEAK, HOT/MELT, OPEN/SHUT, TELE, SHIFT, BONUS, and END "
        "require the same plane. FLOAT does not let a mover pass "
        "through a ground STOP/PUSH/PULL unit, and spatial rule conditions "
        "ignore FLOAT status."
    ),
    "word": (
        "WORD — each physical object of that type can also participate in a "
        "sentence as the noun word matching its type. It remains a physical "
        "object: it is not TEXT and is not automatically PUSH."
    ),
    "up": "UP — sets the object's facing to up; it does not itself grant MOVE.",
    "right": (
        "RIGHT — sets the object's facing to right; it does not itself grant MOVE."
    ),
    "down": (
        "DOWN — sets the object's facing to down; it does not itself grant MOVE."
    ),
    "left": (
        "LEFT — sets the object's facing to left; it does not itself grant MOVE."
    ),
    "sleep": (
        "SLEEP — prevents that unit's YOU- and MOVE-driven self-movement and "
        "normal facing updates while active. It still exists, blocks and "
        "overlaps normally, and can be pushed, pulled, shifted, swapped, "
        "teleported, or affected by FALL and overlap effects."
    ),
    "hide": (
        "HIDE — makes the unit invisible but does not remove its mechanics or "
        "occupancy."
    ),
    "bonus": (
        "BONUS — is collected and removed on a same-plane overlap with YOU; "
        "collecting it is not by itself a level win."
    ),
    "done": (
        "DONE — removes affected units during turn effects without triggering HAS."
    ),
    "end": (
        "END — a same-plane YOU/END overlap triggers the game's ending "
        "sequence rather than an ordinary WIN; this benchmark requires the "
        "native level-win event, not the ending sequence."
    ),
    "red": "RED — changes the unit's color state; it does not itself move or block.",
    "blue": (
        "BLUE — changes the unit's color state; it does not itself move or block."
    ),
    "best": (
        "BEST — cosmetic particles only; it has no puzzle-state, movement, "
        "collision, destruction, or win behavior."
    ),
}

_VERB_DEFINITIONS = {
    "has": (
        "X HAS Y — when an X is deleted by a destructive effect, create Y on "
        "its former cell. Noun conversion and DONE removal do not trigger "
        "HAS. X HAS TEXT creates the word tile X."
    ),
    "make": (
        "X MAKE Y — each turn, each X creates Y on its own cell if Y is not "
        "already there; X remains. X MAKE TEXT creates the word tile X."
    ),
    "write": (
        "X WRITE Y — replaces each X with the text tile spelling Y. The result "
        "is TEXT and therefore PUSH."
    ),
}

_CONDITION_DEFINITIONS = {
    "on": "X ON Y — X and another matching Y share one cell.",
    "near": (
        "X NEAR Y — another matching Y is anywhere in X's full 3x3 "
        "neighborhood, including diagonals and the same cell."
    ),
    "facing": (
        "X FACING Y — another matching Y occupies the cell immediately in "
        "front of X."
    ),
    "lonely": "LONELY X — no other unit shares that X unit's cell.",
}

_SPECIAL_NOUN_DEFINITIONS = {
    "text": (
        "TEXT means physical word/letter tiles, not ordinary objects. X IS "
        "TEXT replaces X with the text word X; X HAS TEXT and X MAKE TEXT "
        "also produce the text word X."
    ),
    "empty": (
        "EMPTY denotes each currently unit-free playable cell independently; "
        "hidden and FLOAT units still make a cell nonempty, and the edge is "
        "excluded. EMPTY IS an ordinary noun fills every such cell with that "
        "noun at rule update. X IS EMPTY removes X. EMPTY IS EMPTY protects "
        "the identity; other EMPTY properties apply at each empty cell."
    ),
    "level": (
        "LEVEL targets the whole playfield; LEVEL IS YOU or MOVE moves/scrolls "
        "that entity, and LEVEL IS RIGHT/UP/LEFT/DOWN rotates the view (DOWN "
        "is the native orientation). LEVEL interactions and noun conversions "
        "use dedicated global semantics. The engine base rule LEVEL IS STOP "
        "is separate from listed level-formed rules."
    ),
    "all": (
        "ALL IS P expands P to every ordinary object type available to the "
        "level, not merely visible instances. X IS ALL produces one of every "
        "available ordinary type on X's cell; an ordinary X remains as its X "
        "representative."
    ),
    "group": (
        "X IS GROUP adds type X to a rule-defined set; it does not transform "
        "X. GROUP IS P applies P to every current member. Recompute membership "
        "when rules change."
    ),
}


def _text_vocabulary(
    observation: Mapping[str, Any],
) -> dict[str, set[str]]:
    vocabulary: dict[str, set[str]] = defaultdict(set)
    for row in observation["rows"]:
        for run in row["runs"]:
            for item in run["cell"]:
                if item["kind"] == "text":
                    vocabulary[item["grammar"]].add(item["name"])
    for entry in observation["outside_frame_units"]:
        for item in entry["cell"]:
            if item["kind"] == "text":
                vocabulary[item["grammar"]].add(item["name"])
    return vocabulary


def _all_items(observation: Mapping[str, Any]):
    for row in observation["rows"]:
        for run in row["runs"]:
            yield from run["cell"]
    for entry in observation["outside_frame_units"]:
        yield from entry["cell"]


def _without_not(value: str) -> tuple[str, bool]:
    if value.startswith("not "):
        return value[4:], True
    return value, False


@dataclass(frozen=True)
class _GlossarySelection:
    """Task-local vocabulary selection shared by every reference version."""

    properties: frozenset[str]
    verbs: frozenset[str]
    conditions: frozenset[str]
    special_nouns: frozenset[str]
    has_negation: bool
    has_conjunction: bool
    has_identity_rule: bool
    has_letters: bool


def _select_glossary(observation: Mapping[str, Any]) -> _GlossarySelection:
    """Select the mechanics vocabulary that one observation makes relevant.

    Four core properties are always selected.  Every property, verb,
    condition, and special noun that occurs as a word tile or inside an
    initial parsed rule is added.  Letter levels select everything because
    the artifact does not carry the native valid-word dictionary.
    """

    vocabulary = _text_vocabulary(observation)

    properties = set(vocabulary.get("property", set())) | _ALWAYS_PROPERTIES
    verbs = set(vocabulary.get("verb", set())) - {"is"}
    conditions = (
        set(vocabulary.get("infix_condition", set()))
        | set(vocabulary.get("prefix_condition", set()))
    )
    nouns = set(vocabulary.get("noun", set()))
    has_negation = bool(vocabulary.get("negation"))
    has_conjunction = bool(vocabulary.get("conjunction"))
    has_identity_rule = False
    for rule in observation["initial_level_rules"]:
        verb, verb_negated = _without_not(rule["verb"])
        if verb != "is":
            verbs.add(verb)
        has_negation = has_negation or verb_negated
        if verb == "is" and rule["subject"] == rule["object"]:
            has_identity_rule = True
        for operand in (rule["subject"], rule["object"]):
            candidate, negated = _without_not(operand)
            has_negation = has_negation or negated
            if candidate in _SPECIAL_NOUN_DEFINITIONS:
                nouns.add(candidate)
            if candidate in _PROPERTY_DEFINITIONS:
                properties.add(candidate)
        for condition in rule["conditions"]:
            condition_name, negated = _without_not(condition["name"])
            conditions.add(condition_name)
            has_negation = has_negation or negated
            for argument in condition["arguments"]:
                candidate, argument_negated = _without_not(argument)
                has_negation = has_negation or argument_negated
                if candidate in _SPECIAL_NOUN_DEFINITIONS:
                    nouns.add(candidate)

    for item in _all_items(observation):
        if item.get("plane", "ground") == "float":
            properties.add("float")
        if item.get("visibility", "visible") == "hidden":
            properties.add("hide")

    # Letter chunks can form dormant words that are absent as whole-word
    # tiles and even absent from the initial parsed rules.  The artifact does
    # not carry the native valid-word dictionary, so letter levels receive the
    # complete mechanics dictionary rather than a falsely narrow selection.
    has_letters = bool(vocabulary.get("letter"))
    if has_letters:
        properties.update(_PROPERTY_DEFINITIONS)
        verbs.update(_VERB_DEFINITIONS)
        conditions.update(_CONDITION_DEFINITIONS)
        nouns.update(_SPECIAL_NOUN_DEFINITIONS)
        has_negation = True
        has_conjunction = True

    unknown_properties = properties - set(_PROPERTY_DEFINITIONS)
    if unknown_properties:
        raise ValueError(
            "mechanics glossary lacks property definitions: "
            + ", ".join(sorted(unknown_properties))
        )

    unknown_verbs = verbs - set(_VERB_DEFINITIONS)
    if unknown_verbs:
        raise ValueError(
            "mechanics glossary lacks verb definitions: "
            + ", ".join(sorted(unknown_verbs))
        )

    unknown_conditions = conditions - set(_CONDITION_DEFINITIONS)
    if unknown_conditions:
        raise ValueError(
            "mechanics glossary lacks condition definitions: "
            + ", ".join(sorted(unknown_conditions))
        )

    return _GlossarySelection(
        properties=frozenset(properties),
        verbs=frozenset(verbs),
        conditions=frozenset(conditions),
        special_nouns=frozenset(nouns & set(_SPECIAL_NOUN_DEFINITIONS)),
        has_negation=has_negation,
        has_conjunction=has_conjunction,
        has_identity_rule=has_identity_rule,
        has_letters=has_letters,
    )


_CONJUNCTION_SENTENCE = (
    "AND joins subjects, predicates, or condition arguments; all "
    "joined condition arguments require distinct matching units. "
    "LONELY counts every other unit regardless of name, FLOAT, "
    "or visibility."
)
_NEGATION_SENTENCE = (
    "NOT is structural: a NOT condition inverts that condition; "
    "X IS NOT P suppresses a matching positive P rule while the "
    "NOT rule's conditions hold; NOT X as a subject ranges over "
    "level-available ordinary types other than X; X IS NOT X "
    "destroys X. A negated multi-argument condition negates the "
    "aggregate test, not each argument separately."
)
_LETTERS_SENTENCE = (
    "Each LETTER tile is physical TEXT/PUSH. Adjacent letter-chunk "
    "strings concatenate horizontally or vertically into recognized "
    "native words; chunks such as AB and BA are indivisible "
    "multi-character tiles, and recognized overlapping/subwords can "
    "participate in rules. The initial observation does not expose "
    "the native valid-word dictionary."
)


# ---------------------------------------------------------------------------
# biy-mechanics-reference/2
#
# The rules text of prompt template /5.  Every sentence in it was checked
# against native replays or the Lua files of an installed copy of version
# 481d.  It must stay byte-identical, because all published results used it.
# ---------------------------------------------------------------------------

_DIRECTION_DEFINITION_V2 = (
    "UP / DOWN / LEFT / RIGHT — re-sets the object's facing to that "
    "direction every turn before automatic movement; it does not itself "
    "grant MOVE. A MOVE unit with DOWN that bounced back up therefore faces "
    "down again next turn."
)

_PROPERTY_DEFINITIONS_V2 = {
    **_PROPERTY_DEFINITIONS,
    "you": (
        "YOU — every unit with YOU receives the directional command. If "
        "there are several, all attempt it; one being blocked does not stop "
        "the others, and a YOU unit may enter a cell that another YOU unit "
        "is leaving in the same direction on the same command, so a "
        "contiguous block of STOP+YOU units moves as one and deforms only "
        "where a unit is blocked by a non-moving obstacle or the frame. An "
        "awake YOU faces the commanded direction even if blocked. WAIT gives "
        "YOU no displacement and does not change facing. If no unit is YOU, "
        "a directional action moves nothing directly, but the turn still "
        "passes exactly like WAIT: automatic MOVE/SHIFT, rule reparse, "
        "conversions and overlap effects still happen."
    ),
    "push": (
        "PUSH — a moving unit pushes it one cell in the same direction only "
        "if the entire contiguous PUSH chain has a legal destination; "
        "otherwise the mover and the whole chain stay. A pushed unit never "
        "moves in any direction other than the pusher's direction, and a "
        "chain whose last unit would enter the frame does not move at all. "
        "Text is PUSH by the engine base rule. A unit with both STOP and "
        "PUSH is pushable."
    ),
    "win": (
        "WIN — the level wins at the end of any turn in which a surviving "
        "YOU unit overlaps a WIN unit on the same plane. The YOU unit and "
        "the WIN unit may be the same unit: a unit that is both YOU and WIN "
        "wins immediately, without moving, on the turn the rules make it so "
        "(for example BABA IS YOU plus BABA IS WIN). SINK, WEAK, HOT/MELT, "
        "DEFEAT and OPEN/SHUT removals are resolved before the win check, so "
        "a YOU unit or a WIN unit destroyed by them on that turn cannot win "
        "(a WIN unit that is also WEAK is destroyed by the overlap and no "
        "win occurs). BONUS does not prevent the win: a unit that is both "
        "BONUS and WIN is collected and wins. Names and sprites such as FLAG "
        "have no built-in WIN behavior."
    ),
    "defeat": (
        "DEFEAT — on a same-plane overlap, destroys overlapping units that "
        "have YOU. A unit that itself has both YOU and DEFEAT is destroyed "
        "at effect resolution even with nothing else on its cell (TEXT IS "
        "YOU while TEXT IS DEFEAT holds destroys every text tile). Other "
        "occupants survive unless another effect applies."
    ),
    "open": (
        "OPEN — a unit with OPEN that moves (or is pushed) into a cell "
        "holding a same-plane SHUT unit is not blocked by that unit's STOP "
        "(any other STOP unit in that cell still blocks); the move resolves "
        "by destroying both the OPEN unit and the SHUT unit; the OPEN unit "
        "is removed where it stood and never enters the cell, and a unit "
        "that pushed it still completes its own step into the OPEN unit's "
        "former cell. The pairing is symmetric: a SHUT "
        "unit moving into an OPEN unit destroys both as well. A single unit "
        "that is both OPEN and SHUT is destroyed, and an OPEN unit and a "
        "SHUT unit that end a turn sharing a cell on the same plane are both "
        "destroyed."
    ),
    "shut": (
        "SHUT — does not by itself block entry (doors that block are also "
        "STOP). A same-plane OPEN unit moving into it destroys both; a "
        "single unit that is both OPEN and SHUT is destroyed."
    ),
    "move": (
        "MOVE — in the automatic phase of every turn, including WAIT, it "
        "attempts one cell in its facing direction after any directional YOU "
        "movement and can push PUSH chains. If blocked, it turns 180 degrees "
        "and attempts the opposite step in that same turn; if also blocked, "
        "it stays facing the opposite direction. A mover blocked on one turn "
        "moves on a later turn as soon as its path or push chain becomes "
        "legal."
    ),
    "up": _DIRECTION_DEFINITION_V2,
    "right": _DIRECTION_DEFINITION_V2,
    "down": _DIRECTION_DEFINITION_V2,
    "left": _DIRECTION_DEFINITION_V2,
}

_SPECIAL_NOUN_DEFINITIONS_V2 = {
    **_SPECIAL_NOUN_DEFINITIONS,
    "empty": (
        "EMPTY — denotes each currently unit-free playable cell "
        "independently; hidden and FLOAT units still make a cell nonempty, "
        "and the edge is excluded. EMPTY is a cell state, never a unit. "
        "EMPTY IS an ordinary noun fills every empty cell with that noun at "
        "rule update. X IS EMPTY removes X. EMPTY IS EMPTY protects the "
        "identity. Other EMPTY properties apply at each empty cell: with "
        "EMPTY IS YOU each empty cell acts as a mover in the commanded "
        "direction, and with EMPTY IS MOVE each empty cell pushes in the "
        "direction given by an EMPTY IS UP/DOWN/LEFT/RIGHT rule, otherwise "
        "in a seeded pseudo-random direction that cannot be predicted from "
        "the observation. Such an empty can push a legal PUSH chain, and the "
        "cell the pushed unit vacates becomes empty; an empty never enters "
        "or shares a cell with a unit that stays, so it never triggers or "
        "receives the overlap effects of other units' properties (WIN, "
        "DEFEAT, SINK, HOT/MELT, OPEN/SHUT); only properties written on "
        "EMPTY itself act at empty cells (EMPTY IS YOU together with EMPTY "
        "IS WIN, or with LEVEL IS WIN, wins at once). A level with FLAG IS "
        "WIN cannot be won by an empty reaching the flag."
    ),
    "level": (
        "LEVEL — denotes the whole playfield as one entity (engine base rule "
        "LEVEL IS STOP is always active and not listed). LEVEL IS WIN wins "
        "at once while any YOU unit on the level's plane exists (a ~float "
        "YOU unit counts only under LEVEL IS FLOAT), without any overlap. "
        "LEVEL IS RIGHT/UP/LEFT/DOWN has no effect on unit coordinates, the "
        "meaning of U/D/L/R, unit facings, sentence parsing or rules: every "
        "coordinate in this observation stays valid, and it never moves "
        "units, swaps grid dimensions, or breaks or forms other rules; at "
        "most it rotates the rendered view and sets the level's own facing, "
        "which only LEVEL IS MOVE/SHIFT use. LEVEL IS YOU or MOVE scrolls "
        "the level entity, not the units inside it."
    ),
    "all": (
        "ALL — ALL IS P expands P to every ordinary object type available "
        "to the level: every type that has existed in the level plus every "
        "noun spelled by a noun tile in the level, not merely visible "
        "instances; text tiles, EMPTY, LEVEL, ALL and GROUP are never "
        "included. X IS ALL re-applies at every rule update while it holds: "
        "at the end of every turn, after movement, one unit of every other "
        "available ordinary type that is not already on that cell is "
        "created on each X unit's cell, and those units persist; an "
        "ordinary X remains as its X representative. INITIAL STATE is "
        "captured before the first application, which happens at the end "
        "of turn 1 on each X unit's post-move cell."
    ),
}

_MECHANICS_HEADER_LINES_V2 = (
    "ACTIONS AND TURNS",
    "U=(0,-1), D=(0,+1), L=(-1,0), R=(+1,0): U decreases y, D increases y. "
    "Every action is exactly one turn. A blocked directional YOU attempt "
    "normally leaves that YOU in place; the turn still advances through "
    "automatic and overlap effects. WAIT is one turn with no directional "
    "YOU movement.",
    "On a directional turn, YOU movement resolves before automatic MOVE; "
    "SHIFT follows MOVE. Every movement phase of a turn, including the "
    "STOP/PUSH/PULL lookups it makes, uses the rules active at the start of "
    "the turn: a rule broken or formed by this turn's movement takes effect "
    "only after all movement is done, so a MOVE, SHIFT, STOP or PUSH change "
    "made this turn first matters next turn. After all movement finishes, "
    "sentences are reparsed, noun conversions occur, and teleport/overlap "
    "effects resolve; a newly formed overlap property acts in this turn's "
    "effect resolution. UP/DOWN/LEFT/RIGHT re-set a unit's facing every turn "
    "before automatic movement.",
    "TEXT AND RULES",
    "Fixed engine base rules, always active and not listed under "
    "INITIAL_LEVEL_RULES: TEXT IS PUSH (every text tile is a physical PUSH "
    "unit) and LEVEL IS STOP. A word tile is text only: a noun tile is not "
    "an object of the noun it spells, and a property tile (for example the "
    "tile WIN) does not have the property it spells — overlapping the WIN "
    "tile does not win unless a rule makes text WIN. Text facing does not "
    "affect sentence reading.",
    "A sentence is formed by text tiles in directly adjacent cells with no "
    "gap, read left-to-right or top-to-bottom, never diagonally; any cell "
    "without a text tile breaks the sentence. A sentence is SUBJECT VERB "
    "PREDICATE, usually SUBJECT IS PREDICATE; a second subject or a second "
    "predicate attaches only through AND (BABA IS YOU AND WIN). Words placed after a predicate without AND do not extend the "
    "sentence: WATER IS SINK BABA IS YOU forms only WATER IS SINK and BABA "
    "IS YOU, and BABA IS YOU WIN forms only BABA IS YOU. Condition words "
    "are ordinary pushable text tiles: a prefix condition (LONELY) sits "
    "immediately before the subject (LONELY BABA IS YOU); an infix "
    "condition (ON, NEAR, FACING) sits between the subject and IS (BABA ON "
    "ICE IS YOU). One tile can belong to a horizontal and a vertical "
    "sentence at the same time, and a tile that cannot be moved can still "
    "be the first or last word of a sentence formed by pushing other tiles "
    "next to it. INITIAL_LEVEL_RULES lists the parsed level rules at turn "
    "0. Reparse after movement; multiple valid rules apply together. *N on "
    "a listed rule means N copies; repeated MOVE or SHIFT rules can apply "
    "movement N times.",
    "X IS a property grants it only while that rule is active. Names and "
    "sprites grant no implicit STOP, PUSH, WIN, or hazard behavior. X IS a "
    "noun converts X objects into that noun; converted objects remain the "
    "new type if the sentence is later broken. Text spelling X is not "
    "converted unless a rule targets TEXT. Multiple noun predicates on X "
    "create one of each target on the same cell. IDENTITY: X IS X is an "
    "identity rule — while it holds, X objects ignore every other X IS "
    "<noun> rule, X IS EMPTY, X IS ALL and WRITE (no conversion, no removal "
    "and no extra copies); X's property rules are unaffected. To transform "
    "X, break the X IS X sentence first. This also holds for an X IS X "
    "formed during play; ALL IS <noun> and ALL IS EMPTY expand to X IS "
    "<noun> / X IS EMPTY and are blocked the same way.",
    "If an ordinary unit has none of STOP, PUSH, or PULL, it normally does "
    "not block entry and is not moved: another unit may enter and share its "
    "cell, after which any overlap effects apply. This includes pushed "
    "units: a PUSH chain can be pushed onto and through the cell of a unit "
    "that has none of STOP/PUSH/PULL (for example a YOU unit), which can "
    "step away afterwards.",
    "Same-plane means both units are ground or both are ~float. Overlap "
    "effects use this distinction; physical STOP/PUSH/PULL collision does "
    "not, so ground and ~float units can still block or push each other.",
    "RELEVANT PROPERTY WORDS",
)

_PLAN_CHECK_LINES_V2 = (
    "PLAN CHECK",
    "Before answering, simulate the exact submitted sequence from the given "
    "initial state, one action at a time. After every action: re-derive the "
    "active rules from the current text positions (a single push can break "
    "BABA IS YOU; with no YOU unit the remaining actions still pass turns "
    "but move nothing directly); update the position of every unit you "
    "moved (cells listed empty at turn 0 are not empty once you have pushed "
    "something into them); re-check every MOVE/SHIFT unit (a mover blocked "
    "earlier is unblocked as soon as any unit leaves its push chain); and "
    "check the arithmetic of each step (U decreases y, D increases y). "
    "Before relying on a cell being empty or a region being sealed, re-read "
    "the MAP row and the ROWS line for that cell; never infer a cell from "
    "neighbouring rows. Quote the TEXT_TILES line for every text tile your "
    "plan uses before simulating with it. Prefer a sequence you have "
    "verified to win; if you cannot verify one, still submit your best "
    "complete non-empty candidate rather than an empty list.",
)


def render_symbolic_mechanics_reference_v2(value: object) -> str:
    """Render ``biy-mechanics-reference/2`` scoped to one v3 observation.

    The per-task selection is the one used by /1.  Differences from /1: the
    corrected sentences recorded in the audit, the IDENTITY rule stated
    unconditionally inside TEXT AND RULES, the four directional properties
    merged into one entry, and a PLAN CHECK that refers to the ``MAP`` and
    ``TEXT_TILES`` blocks of ``BIY-ROWS/4``.  This reference is therefore
    defined for the symbolic track only.
    """

    observation = normalize_solver_observation_v3(value)
    selection = _select_glossary(observation)

    lines = [
        f"MECHANICS {MECHANICS_REFERENCE_VERSION_2} — authoritative rules, "
        "not a level-specific hint",
        *_MECHANICS_HEADER_LINES_V2,
    ]
    emitted: set[str] = set()
    for property in _PROPERTY_ORDER:
        if property not in selection.properties:
            continue
        definition = _PROPERTY_DEFINITIONS_V2[property]
        if definition in emitted:
            continue
        emitted.add(definition)
        lines.append(definition)

    if selection.verbs:
        lines.append("RELEVANT VERBS")
        lines.extend(
            _VERB_DEFINITIONS[verb] for verb in sorted(selection.verbs)
        )
    if selection.conditions:
        lines.append("RELEVANT CONDITIONS")
        lines.extend(
            _CONDITION_DEFINITIONS[condition]
            for condition in ("lonely", "on", "near", "facing")
            if condition in selection.conditions
        )
    if selection.has_conjunction:
        lines.append(_CONJUNCTION_SENTENCE)
    if selection.has_negation:
        lines.append(_NEGATION_SENTENCE)
    if selection.special_nouns:
        lines.append("RELEVANT SPECIAL NOUNS")
        lines.extend(
            _SPECIAL_NOUN_DEFINITIONS_V2[noun]
            for noun in ("text", "empty", "level", "all", "group")
            if noun in selection.special_nouns
        )
    if selection.has_letters:
        lines.append(_LETTERS_SENTENCE)

    lines.extend(_PLAN_CHECK_LINES_V2)
    return "\n".join(lines)


__all__ = [
    "MECHANICS_REFERENCE_VERSION_2",
    "render_symbolic_mechanics_reference_v2",
]
