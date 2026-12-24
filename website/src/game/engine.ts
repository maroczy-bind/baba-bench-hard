/**
 * A small version of the game, for the levels on the page that explains it. It knows only the words those levels use.
 * A turn runs in the order the rules text for the models describes: you move and push, the words are read again, things
 * turn into other things, DEFEAT destroys you if you touch it, and then the level may be won.
 */

const NOUNS = ["baba", "wall", "rock", "flag", "jelly", "crab"] as const;
const PROPERTIES = ["you", "win", "stop", "push", "defeat"] as const;
export type Noun = (typeof NOUNS)[number];
export type Property = (typeof PROPERTIES)[number];
export type Word = Noun | Property | "is";
export type Direction = "U" | "D" | "L" | "R";

export const isNoun = (word: Word | undefined): word is Noun => (NOUNS as readonly (Word | undefined)[]).includes(word);

/** One thing in a level: a block with a word on it, or an object. It keeps its id for as long as it exists. */
export interface Unit {
  readonly id: number;
  readonly word: Word;
  /** True for a block with the word on it, false for the object itself. */
  readonly text: boolean;
  readonly x: number;
  readonly y: number;
}
export interface Rule {
  readonly subject: Noun;
  readonly is: Noun | Property;
  /** Ids of the three blocks that spell it. */
  readonly blocks: readonly [number, number, number];
}
export interface State {
  readonly width: number;
  readonly height: number;
  readonly units: readonly Unit[];
  readonly rules: readonly Rule[];
  readonly won: boolean;
}

const STEP: Record<Direction, readonly [number, number]> = { U: [0, -1], D: [0, 1], L: [-1, 0], R: [1, 0] };

/** Read every rule in the level, left to right and top to bottom. */
function read(width: number, units: readonly Unit[]): Rule[] {
  const at = new Map<number, Unit>();
  for (const u of units) if (u.text) at.set(u.y * width + u.x, u);
  const rules: Rule[] = [];
  for (const [place, middle] of at) {
    if (middle.word !== "is") continue;
    for (const step of [1, width]) {
      if (step === 1 && (middle.x === 0 || middle.x === width - 1)) continue;
      const [first, last] = [at.get(place - step), at.get(place + step)];
      if (first && last && isNoun(first.word) && last.word !== "is") rules.push({ subject: first.word, is: last.word, blocks: [first.id, middle.id, last.id] });
    }
  }
  return rules;
}

const has = (rules: readonly Rule[], u: Unit, property: Property) => !u.text && rules.some((r) => r.is === property && r.subject === u.word);

/** Everything that happens in a turn after the movement. */
function settle(width: number, height: number, moved: readonly Unit[]): State {
  let units = moved;
  const rules = read(width, units);
  if (rules.some((r) => isNoun(r.is))) {
    const becomes = (u: Unit) => {
      const nouns = u.text ? [] : [...new Set(rules.filter((r) => r.subject === u.word && isNoun(r.is)).map((r) => r.is))];
      return nouns.includes(u.word as Noun) ? [] : nouns;
    };
    let id = Math.max(...units.map((u) => u.id));
    units = units.flatMap((u) => {
      const nouns = becomes(u);
      return nouns.length ? nouns.map((word, i) => ({ ...u, word, id: i ? ++id : u.id })) : [u];
    });
  }
  const together = (u: Unit, property: Property) => units.some((v) => has(rules, v, property) && v.x === u.x && v.y === u.y);
  units = units.filter((u) => !(has(rules, u, "you") && together(u, "defeat")));
  const won = units.some((u) => has(rules, u, "you") && together(u, "win"));
  return { width, height, units, rules, won };
}

/** One turn. A level that is won stays as it is. */
export function move(state: State, direction: Direction): State {
  if (state.won) return state;
  const [dx, dy] = STEP[direction];
  const { width, height, rules } = state;
  const units = [...state.units];
  const moved = new Set<number>();
  const shift = (i: number) => {
    units[i] = { ...units[i]!, x: units[i]!.x + dx, y: units[i]!.y + dy };
    moved.add(i);
  };
  /** Make room for a step from here by pushing things out of the way, or say that it can't be done. Words can always be pushed. */
  function clear(from: Unit): boolean {
    const [x, y] = [from.x + dx, from.y + dy];
    if (x < 0 || y < 0 || x >= width || y >= height) return false;
    const push: number[] = [];
    for (const [i, u] of units.entries()) {
      if (u.x !== x || u.y !== y) continue;
      if (u.text || has(rules, u, "push")) push.push(i);
      else if (has(rules, u, "stop")) return false;
    }
    if (push.length && !clear(units[push[0]!]!)) return false;
    push.forEach(shift);
    return true;
  }
  // Those in front go first, so that several in a row can move together. What was pushed doesn't move again.
  const you = units.map((u, i) => ({ u, i })).filter(({ u }) => has(rules, u, "you")).sort((a, b) => (b.u.x - a.u.x) * dx + (b.u.y - a.u.y) * dy);
  for (const { i } of you) if (!moved.has(i) && clear(units[i]!)) shift(i);
  return settle(width, height, units);
}

const OBJECTS: Record<string, Noun> = { b: "baba", w: "wall", r: "rock", f: "flag", j: "jelly", c: "crab" };
const BLOCKS: Record<string, Word> = { BA: "baba", WL: "wall", RO: "rock", FL: "flag", JE: "jelly", CR: "crab", IS: "is", YO: "you", WI: "win", ST: "stop", PU: "push", DE: "defeat" };

/** Build a level from text, as in levels.json: ".." is an empty place, "b." an object from OBJECTS, "BA" a block from BLOCKS. */
export function level(lines: readonly string[]): State {
  const rows = lines.map((line) => line.split(" "));
  const width = rows[0]!.length;
  const units: Unit[] = [];
  rows.forEach((row, y) => {
    if (row.length !== width) throw new Error(`Line ${y + 1} has ${row.length} places instead of ${width}`);
    row.forEach((cell, x) => {
      if (cell === "..") return;
      const word = BLOCKS[cell] ?? OBJECTS[cell[0]!];
      if (!word) throw new Error(`Nothing is called ${cell}`);
      units.push({ id: units.length, word, text: cell in BLOCKS, x, y });
    });
  });
  return settle(width, rows.length, units);
}

/** Every state from the start to the end of a list of moves. */
export const replay = (start: State, moves: string): State[] => [...moves].reduce((states, m) => [...states, move(states.at(-1)!, m as Direction)], [start]);

/** The rules in force, as "wall is stop", each once. */
export const ruleTexts = (state: State): string[] => [...new Set(state.rules.map((r) => `${r.subject} is ${r.is}`))];

const WORDS: readonly Word[] = [...NOUNS, ...PROPERTIES, "is"];
/** The same text for two states that differ only in the order or the ids of their units. */
export function fingerprint({ width, units }: State): string {
  const codes = units.map((u) => ((u.y * width + u.x) * WORDS.length + WORDS.indexOf(u.word)) * 2 + Number(u.text)).sort((a, b) => a - b);
  return String.fromCharCode(...codes);
}
