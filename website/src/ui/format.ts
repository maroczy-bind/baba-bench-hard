const WORDS = ["No", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten", "Eleven", "Twelve"];
/** "Three" for small counts at the start of a sentence, digits beyond twelve. */
export const word = (n: number) => WORDS[n] ?? String(n);
/** The same inside a sentence: "three". */
export const count = (n: number) => word(n).toLowerCase();
export const capital = (text: string) => text.charAt(0).toUpperCase() + text.slice(1);
/** "Sunken Temple", the way the game writes the names of its levels. */
export const titled = (name: string) => name.replace(/(^|\s)\S/g, (c) => c.toUpperCase());
export const plural = (n: number, one: string, many = `${one}s`) => (n === 1 ? one : many);
/** "5 times", "1.4 times" */
export const times = (ratio: number) => `${ratio >= 10 ? Math.round(ratio) : ratio.toFixed(1).replace(/\.0$/, "")} times`;
export const percent = (v: number | null) => (v === null ? "–" : `${Math.round(v * 100)}%`);
const grouped = new Intl.NumberFormat("en-US");
/** "7,350" */
export const whole = (n: number) => grouped.format(n);
export function money(v: number | null): string {
  if (v === null) return "–";
  if (v >= 100) return `$${Math.round(v)}`;
  if (v >= 0.1) return `$${v.toFixed(2)}`;
  if (v >= 0.01) return `$${v.toFixed(3).replace(/0$/, "")}`;
  return `$${v.toFixed(4).replace(/0+$/, "")}`;
}
export function tokens(v: number): string {
  if (v >= 99_500) return `${Math.round(v / 1000)}k`;
  if (v >= 1000) return `${(v / 1000).toFixed(v >= 10_000 ? 0 : 1).replace(/\.0$/, "")}k`;
  return String(Math.round(v));
}
export const params = (b: number) => (b >= 1000 ? `${(b / 1000).toFixed(2).replace(/0$/, "")}T` : `${Number.isInteger(b) ? b : b.toFixed(1).replace(/\.0$/, "")}B`);
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
/** "Oct 23, 2026", which never breaks onto a second line. */
export const day = (iso: string) => {
  const [y, m, d] = iso.split("-").map(Number) as [number, number, number];
  return `${MONTHS[m - 1]}\u00a0${d},\u00a0${y}`;
};
export const toTime = (iso: string) => Date.parse(`${iso}T00:00:00Z`);
export const monthName = (t: number) => MONTHS[new Date(t).getUTCMonth()]!;
/** "a, b and c" */
export const list = (items: string[]) => (items.length < 2 ? items.join("") : `${items.slice(0, -1).join(", ")} and ${items.at(-1)}`);
/** Keep "GPT-6.2" on one line, but let the name break at its spaces. For the narrow heads of table columns. */
export const firmHyphens = (name: string) => name.replaceAll("-", "-\u2060");
/** Keep words like "GPT-6.2 Sol" on one line inside running text. The added characters look like the ones they replace, or like nothing. */
export const unbroken = (words: string) => words.replaceAll(" ", "\u00a0").replaceAll("-", "-\u2060");
