import { benchmark } from "../data/store.ts";
import { unbroken } from "../ui/format.ts";

let names: RegExp | undefined;

/** Stop a sentence from breaking inside a model's or family's name. For any text a page writes itself. */
export function keepNames(text: string): string {
  // The longest names first, so "GPT-6.2 Sol" wins over a shorter name inside it.
  names ??= new RegExp(
    [...new Set(benchmark().models.flatMap((m) => [m.name, m.short, m.familyName]))]
      .sort((a, b) => b.length - a.length)
      .map((name) => name.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"))
      .join("|"),
    "g",
  );
  return text.replace(names, unbroken);
}
