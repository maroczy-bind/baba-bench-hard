import type { Model } from "../data/schema.ts";

const slug = (name: string) => name.toLowerCase().replace(/[^a-z0-9]+/g, "-");
/** A family's color: its own shade if the theme has one, else its lab's color, else neutral. Defined in tokens.css. */
export const familyColor = (m: Pick<Model, "family" | "lab">) => `var(--family-${m.family}, var(--lab-${slug(m.lab)}, var(--neutral)))`;
