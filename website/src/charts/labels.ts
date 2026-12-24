/** Place point labels so they never cover each other or a dot. Labels that do not fit are left out. */
export interface Dot {
  id: string;
  x: number;
  y: number;
  r: number;
  text: string | null;
  priority: number;
}
export interface Placed {
  id: string;
  /** Offset of the text's left edge and baseline from the dot. */
  dx: number;
  dy: number;
  /** A thin connector for a label that is not right beside its dot, as offsets from the dot. */
  leader?: Line;
}
export type Box = [x0: number, y0: number, x1: number, y1: number];
type Line = [x0: number, y0: number, x1: number, y1: number];

const overlaps = (a: Box, b: Box) => a[0] < b[2] && b[0] < a[2] && a[1] < b[3] && b[1] < a[3];

/** Distance from a point to a box. */
const toBox = (x: number, y: number, b: Box) => Math.hypot(Math.max(b[0] - x, 0, x - b[2]), Math.max(b[1] - y, 0, y - b[3]));

/** Whether two lines cross. Lines that only touch at an end don't. */
function cross(a: Line, b: Line): boolean {
  const side = (l: Line, x: number, y: number) => Math.sign((l[2] - l[0]) * (y - l[1]) - (l[3] - l[1]) * (x - l[0]));
  return side(a, b[0], b[1]) * side(a, b[2], b[3]) < 0 && side(b, a[0], a[1]) * side(b, a[2], a[3]) < 0;
}

/** Length of the part of a line that runs through a box. */
function through(l: Line, b: Box): number {
  let t0 = 0;
  let t1 = 1;
  const d = [l[2] - l[0], l[3] - l[1]] as const;
  for (const [p, q] of [[-d[0], l[0] - b[0]], [d[0], b[2] - l[0]], [-d[1], l[1] - b[1]], [d[1], b[3] - l[1]]] as const) {
    if (p === 0) {
      if (q < 0) return 0;
    } else if (p < 0) t0 = Math.max(t0, q / p);
    else t1 = Math.min(t1, q / p);
  }
  return t1 > t0 ? Math.hypot(...d) * (t1 - t0) : 0;
}

/** Spots that cost this much or more are away from the dot and get a connector. */
const FAR = 9;
/** Above this a name does more harm than good. */
const TOO_MUCH = 26;
/** Room between two names above each other, or they read like one. */
const AIR = 3;
/** What it costs to lie on a line, for every pixel. */
const ON_LINE = 0.6;
/** Closer than this, in pixels, a name seems to belong to a dot that has none itself. */
const MISTAKEN = 6;

interface Choice {
  dot: Dot;
  place: Placed;
  cost: number;
  box: Box;
  leader?: Line;
}

/** With `tight`, a name stands right beside its dot, clear of the lines, or not at all. For charts with little room. */
export function placeLabels(dots: Dot[], lines: Line[], bounds: Box, width: (s: string) => number, height = 15, reserved: readonly Box[] = [], tight = false): Placed[] {
  const limit = tight ? 6.5 : TOO_MUCH;
  const blocked: Box[] = [...dots.map((d): Box => [d.x - d.r - 1, d.y - d.r - 1, d.x + d.r + 1, d.y + d.r + 1]), ...reserved];

  /** Whether a name starts or ends right beside a dot, at the same height. That's where readers look for its name first. */
  const beside = (d: Dot, box: Box) => {
    const gap = Math.max(box[0] - d.x, d.x - box[2]) - d.r;
    return d.y > box[1] - 1 && d.y < box[3] + 1 && gap > -2 && gap < 14;
  };
  /** Whether a name there seems to belong to another dot: it's beside or closer to that one, or a line keeps it from its own. */
  function misleads(dot: Dot, box: Box): boolean {
    if (!beside(dot, box) && dots.some((d) => d !== dot && Math.hypot(d.x - dot.x, d.y - dot.y) > 3 && beside(d, box))) return true;
    const own = toBox(dot.x, dot.y, box) - dot.r;
    if (dots.some((d) => d !== dot && toBox(d.x, d.y, box) - d.r < (d.text ? own : Math.max(own, MISTAKEN)))) return true;
    const near: Line = [dot.x, dot.y, Math.min(Math.max(dot.x, box[0]), box[2]), Math.min(Math.max(dot.y, box[1]), box[3])];
    return lines.some((l) => cross(near, l));
  }

  /** The cheapest spot for a dot's name that leaves the names already chosen alone. */
  function choose(dot: Dot, others: readonly Choice[]): Choice | undefined {
    const w = width(dot.text!);
    const g = dot.r + 4;
    const up = height * 0.72;
    // Every spot leaves the dot's own box free, or it could never be used.
    const spots: [dx: number, dy: number, cost: number][] = [
      [g, 4, 0], [-w / 2, -g - 3, 1], [-g - w, 4, 1.5], [-w / 2, g + up, 2],
      [g - 4, -g - 2, 2.5], [-w - g + 4, -g - 2, 3], [g - 4, g + up - 1, 3.5], [-w - g + 4, g + up - 1, 4],
      // Beside the dot, a little up or down, to slip past a neighbor.
      [g, -1, 0.6], [g, 9, 0.8], [-g - w, -2, 1.8], [-g - w, 10, 2.1],
      [-w * 0.65, -g - 3, 2.8], [-w * 0.35, -g - 3, 2.8], [-w * 0.65, g + up, 3.2], [-w * 0.35, g + up, 3.2],
      [-w * 0.8, -g - 3, 4.5], [-w * 0.2, -g - 3, 4.5], [-w * 0.8, g + up, 5], [-w * 0.2, g + up, 5],
    ];
    if (!tight) for (const far of [26, 40, 58]) spots.push([far * 0.6, -far, FAR + far / 8], [-w - far * 0.6, -far, FAR + 0.5 + far / 8], [far * 0.6, far + 6, FAR + 1 + far / 8], [-w - far * 0.6, far + 6, FAR + 1.5 + far / 8], [-w / 2, -far, FAR + 1 + far / 8], [-w / 2, far + 8, FAR + 1.5 + far / 8]);
    let best: Choice | undefined;
    for (const [dx, dy, base] of spots) {
      if (base >= (best?.cost ?? limit)) continue;
      const x = dot.x + dx;
      const y = dot.y + dy;
      const box: Box = [x - 2, y - up - 1, x + w + 2, y + height * 0.28];
      if (box[0] < bounds[0] || box[1] < bounds[1] || box[2] > bounds[2] || box[3] > bounds[3]) continue;
      if (blocked.some((t) => overlaps(box, t)) || others.some((o) => overlaps(box, [o.box[0], o.box[1] - AIR, o.box[2], o.box[3] + AIR]) || (o.leader && through(o.leader, box) > 0))) continue;
      // A connector says whose name it is. Without one, no name is better than one that seems to belong to another dot.
      if (base < FAR && misleads(dot, box)) continue;
      const cost = base + lines.reduce((sum, l) => sum + through(l, box) * ON_LINE, 0);
      if (cost >= (best?.cost ?? limit)) continue;
      if (base < FAR) {
        best = { dot, place: { id: dot.id, dx, dy }, cost, box };
        continue;
      }
      const end: [number, number] = [Math.min(Math.max(0, dx), dx + w), dy + (dy < 0 ? 4 : -12)];
      const leader: Line = [dot.x, dot.y, dot.x + end[0], dot.y + end[1]];
      // A connector that touches another dot would give that dot the wrong name. One that crosses a name strikes it out.
      if (dots.some((d) => Math.hypot(d.x - dot.x, d.y - dot.y) > 1 && through(leader, [d.x - d.r, d.y - d.r, d.x + d.r, d.y + d.r]) > 0)) continue;
      if (others.some((o) => through(leader, o.box) > 0 || (o.leader && cross(leader, o.leader)))) continue;
      best = { dot, place: { id: dot.id, dx, dy, leader: [0, 0, ...end] }, cost, box, leader };
    }
    return best;
  }

  const order = dots.filter((d) => d.text).sort((a, b) => b.priority - a.priority);
  let chosen: Choice[] = [];
  for (const dot of order) {
    const choice = choose(dot, chosen);
    if (choice) chosen.push(choice);
  }
  // A name without a good spot may still get one if a single other name moves over.
  for (const dot of order) {
    const now = chosen.find((c) => c.dot === dot);
    if (now && now.cost < FAR) continue;
    let best: { saved: number; chosen: Choice[] } | undefined;
    for (const other of chosen) {
      if (other === now) continue;
      const rest = chosen.filter((c) => c !== now && c !== other);
      const mine = choose(dot, rest);
      const theirs = mine && choose(other.dot, [...rest, mine]);
      if (!theirs) continue;
      const saved = (now?.cost ?? limit) + other.cost - mine.cost - theirs.cost;
      if (saved > (best?.saved ?? 1)) best = { saved, chosen: [...rest, mine, theirs] };
    }
    if (best) chosen = best.chosen;
  }
  return chosen.map((c) => c.place);
}

/** Move values apart until neighbors are `gap` away from each other, each as little as possible. Expects them sorted. */
export function spread(values: readonly number[], gap: number): number[] {
  // Values that would overlap form a group, which sits around its own average.
  const groups: { center: number; size: number }[] = [];
  for (const v of values) {
    let g = { center: v, size: 1 };
    for (let last = groups.at(-1); last && g.center - last.center < (gap * (g.size + last.size)) / 2; last = groups.at(-1)) {
      groups.pop();
      g = { center: (g.center * g.size + last.center * last.size) / (g.size + last.size), size: g.size + last.size };
    }
    groups.push(g);
  }
  return groups.flatMap(({ center, size }) => Array.from({ length: size }, (_, i) => center + (i - (size - 1) / 2) * gap));
}
