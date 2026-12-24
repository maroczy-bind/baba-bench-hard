/** Words of the game in the text of a page. */
import type { Word } from "../game/engine.ts";
import { inlineSize, paintInline, paintRule, ruleSize } from "../art/words.ts";
import { alive, inEveryTheme, theme } from "./alive.ts";
import { canvas, h, spoken } from "./dom.ts";

/** A rule the way it lies in a level: "wall is stop" is three words. A broken one has lost its force, with the last word out of line. */
export function rule(text: string, look: "whole" | "broken" = "whole"): HTMLElement {
  const words = text.split(" ") as Word[];
  const [width, height] = ruleSize(words.length, look === "broken");
  const picture = canvas(width, height);
  const brush = picture.getContext("2d")!;
  const el = h("span", { class: "rule", style: { "--across": width } }, spoken(text), picture);
  alive(el, (_, tick) => {
    brush.clearRect(0, 0, width, height);
    paintRule(brush, words, look === "broken", tick % 3, theme());
    return false;
  });
  return el;
}

/** A word that fits into a line. The letters stay in the page for screen readers, for search and for copying. */
function inLine(text: string): HTMLElement {
  const word = text.toLowerCase() as Word;
  const [width, height] = inlineSize(word);
  const picture = canvas(width, height);
  const brush = picture.getContext("2d")!;
  inEveryTheme(() => {
    brush.clearRect(0, 0, width, height);
    paintInline(brush, word, theme());
  });
  return h("b", { class: "word", style: { "--across": width } }, picture, text);
}
const phrase = (words: string) => h("span", { class: "words" }, words.split(" ").flatMap((w, i) => [i ? " " : null, inLine(w)]));

const MARKS = /^[.,:;!?)]+/;
/** A sentence in which everything in [brackets] is shown as in the game: "Push [Is] under [Baba]." A comma or a full stop stays with the word before it. */
export const withBlocks = (text: string): (Node | string)[] => {
  const parts = text.split(/\[(.*?)\]/);
  return parts.map((part, i) => {
    if (i % 2 === 0) return i ? part.replace(MARKS, "") : part;
    const words = phrase(part);
    words.append(MARKS.exec(parts[i + 1]!)?.[0] ?? "");
    return words;
  });
};
