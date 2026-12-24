import type { Model } from "../data/schema.ts";
import { castRow } from "../theme/cast.ts";
import { familyColor } from "../theme/color.ts";
import { h } from "./dom.ts";

export type Who = Pick<Model, "family" | "lab">;

/** The character of a model's family, or a square in its color. "small" stands in a line of text and keeps still. */
export function character(who: Who, size: "small" | "large" = "small"): HTMLElement {
  const row = castRow(who.family);
  const kind = size === "small" ? "cast small" : "cast";
  return row === null ? h("i", { class: `${kind} none`, style: { "--c": familyColor(who) } }) : h("i", { class: kind, style: { "--row": row } });
}
