/** Helpers for painting pixels. Everything in a level is painted with these, one pixel of a drawing at a time. */

/** A square is 24 by 24 pixels, like a drawing of a mascot. */
export const SIZE = 24;
export type Brush = CanvasRenderingContext2D;
/** A picture as rows of letters. Each letter is a color, and a dot is empty. Rows can be indented. */
export type Rows = readonly string[];
export const rows = (text: string): string[] => text.trim().split("\n").map((r) => r.trim());

/** Paint rows of letters. Runs of the same color are one rectangle. */
export function put(brush: Brush, picture: Rows, colors: Readonly<Record<string, string>>, x: number, y: number, flip = false): void {
  picture.forEach((row, dy) => {
    for (let i = 0; i < row.length; ) {
      let end = i + 1;
      while (end < row.length && row[end] === row[i]) end++;
      const color = colors[row[i]!];
      if (color) {
        brush.fillStyle = color;
        brush.fillRect(x + (flip ? row.length - end : i), y + dy, end - i, 1);
      }
      i = end;
    }
  });
}
export function box(brush: Brush, color: string, x: number, y: number, width: number, height: number): void {
  brush.fillStyle = color;
  brush.fillRect(x, y, width, height);
}
/** Left half to a whole picture. */
export const mirror = (half: Rows): string[] => half.map((r) => r + [...r].reverse().join(""));

/** A color with this share of itself and the rest of another one. */
export const mix = (color: string, share: number, other: string): string => `#${[1, 3, 5].map((i) => Math.round(parseInt(color.slice(i, i + 2), 16) * share + parseInt(other.slice(i, i + 2), 16) * (1 - share)).toString(16).padStart(2, "0")).join("")}`;

/** The same number between 0 and 1 for the same input. */
export function chance(...seed: number[]): number {
  let n = 2166136261;
  for (const s of seed) n = Math.imul(n ^ (s + 0x9e37), 16777619) ^ (n >>> 13);
  return ((n ^ (n >>> 15)) >>> 0) / 4294967296;
}

/** Picked by eye. With others, some words or the sheep have two drawings that are the same, and don't wobble evenly. */
const VARIANT = { wool: 401, lines: 49 };

/**
 * Another drawing of something with a soft outline, like wool: a few short pieces of it move by a pixel, as if it had been
 * drawn again by hand. Drawing 0 is the original. Letters in keep never change, and neither does anything right next to them.
 */
export function redraw(picture: Rows, drawing: number, keep: string): string[] {
  if (!drawing) return [...picture];
  const width = Math.max(...picture.map((r) => r.length));
  const at = picture.map((r) => [...r.padEnd(width, ".")]);
  const get = (x: number, y: number) => at[y]?.[x] ?? ".";
  const kept = (x: number, y: number) => [-1, 0, 1].some((dy) => [-1, 0, 1].some((dx) => get(x + dx, y + dy) !== "." && keep.includes(get(x + dx, y + dy))));
  const out = at.map((r) => [...r]);
  for (let y = 0; y < at.length; y++)
    for (let x = 0; x < width; x++) {
      // Pieces of two or three pixels along the outline go in or out together.
      for (const [dx, dy, along] of [[0, -1, x], [0, 1, x], [-1, 0, y], [1, 0, y]] as const) {
        if (get(x, y) === "." || get(x + dx, y + dy) !== "." || kept(x, y)) continue;
        const roll = chance(drawing * 7 + VARIANT.wool, dx + 2, dy + 2, dx ? x : y, Math.floor((along + drawing) / 3));
        if (roll < 0.08 && out[y + dy]?.[x + dx] !== undefined) out[y + dy]![x + dx] = get(x, y);
        else if (roll > 0.92 && get(x - dx, y - dy) !== ".") out[y]![x] = ".";
      }
    }
  return out.map((r) => r.join(""));
}

/**
 * Follow the outline of a drawing again, by hand: here and there a straight piece of it bends out by a pixel, or half of
 * it is cut a little shorter. Strokes never get thinner than two pixels, gaps never close, and nothing gets into the edge,
 * which is that many pixels wide.
 */
export function retrace(picture: Rows, drawing: number, amount: number, edge = 0): string[] {
  const [out, height, width] = [picture.map((r) => [...r]), picture.length, picture[0]!.length];
  const get = (x: number, y: number) => picture[y]?.[x] ?? ".";
  if (drawing)
    [[0, -1], [0, 1], [-1, 0], [1, 0]].forEach(([dx, dy], way) => {
      const at = (line: number, along: number): [number, number] => (dy ? [along, line] : [line, along]);
      const straight = (line: number, along: number) => {
        const [x, y] = at(line, along);
        return get(x, y) !== "." && get(x + dx!, y + dy!) === ".";
      };
      const free = (x: number, y: number) => {
        const inside = Math.min(x + dx!, y + dy!, width - 1 - x - dx!, height - 1 - y - dy!) >= edge;
        return inside && [2, 3].every((far) => [-1, 0, 1].every((s) => (out[y + far * dy! + s * dx!]?.[x + far * dx! + s * dy!] ?? ".") === "."));
      };
      const [lines, length] = dy ? [height, width] : [width, height];
      for (let line = 0; line < lines; line++)
        for (let from = 0; from < length; from++) {
          if (!straight(line, from)) continue;
          let to = from;
          while (straight(line, to + 1)) to++;
          const roll = chance(drawing * 31 + VARIANT.lines, way * 7, line, from);
          const half = Math.floor((from + to) / 2);
          const [first, last] = roll < amount ? [from + 1, to - from > 8 ? half : to - 1] : roll < 1.5 * amount ? [from, half - 1] : [half + 2, to];
          const piece = Array.from({ length: Math.max(0, last - first + 1) }, (_, i) => at(line, first + i));
          if (to - from >= 5 && roll < amount && piece.every(([x, y]) => free(x, y))) {
            for (const [x, y] of piece) out[y + dy!]![x + dx!] = get(x, y);
          } else if (to - from >= 3 && roll >= amount && roll < 2 * amount && piece.every(([x, y]) => get(x - dx!, y - dy!) !== "." && get(x - 2 * dx!, y - 2 * dy!) !== ".")) {
            for (const [x, y] of piece) out[y]![x] = ".";
          }
          from = to;
        }
    });
  return out.map((r) => r.join(""));
}

const kept = new Map<string, HTMLCanvasElement>();
/** Paint something once and use it again. The key has to name everything that it depends on. */
export function sprite(key: string, width: number, height: number, draw: (brush: Brush) => void): HTMLCanvasElement {
  let canvas = kept.get(key);
  if (!canvas) {
    canvas = Object.assign(document.createElement("canvas"), { width, height });
    draw(canvas.getContext("2d")!);
    kept.set(key, canvas);
  }
  return canvas;
}
/**
 * A drawing that is kept, with a thin edge in the color of the ground. Nobody sees the edge on the ground, but it keeps
 * things apart where they lie on top of each other. The edge makes it a pixel larger on every side.
 */
export function edged(key: string, ground: string, draw: (brush: Brush) => void): HTMLCanvasElement {
  const inner = sprite(`${key} ${ground} without its edge`, SIZE, SIZE, draw);
  return sprite(`${key} ${ground}`, SIZE + 2, SIZE + 2, (brush) => {
    for (const [x, y] of [[0, 1], [2, 1], [1, 0], [1, 2]] as const) brush.drawImage(inner, x, y);
    brush.globalCompositeOperation = "source-in";
    box(brush, ground, 0, 0, SIZE + 2, SIZE + 2);
    brush.globalCompositeOperation = "source-over";
    brush.drawImage(inner, 1, 1);
  });
}
