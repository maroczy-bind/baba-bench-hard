/**
 * The character that stands for a family: its row in cast.png, which is 12 frames of 24 by 24 pixels wide.
 * Frame i shows drawing i % 3 of walking step i % 4, so frames 0, 4 and 8 are the three drawings of standing still.
 */
const ROWS = ["fable", "opus", "sonnet", "astra", "sol", "terra", "gemini-carbon", "gemini-neon", "inkling", "intellect", "kimi", "minimax", "mistral", "qwen", "glm", "deepseek", "haiku", "luna", "kimi-flash"];

/** Null for a family without a character. A family without its own uses the lab's: "mistral" is there for "mistral-nano" too. */
export function castRow(family: string): number | null {
  const row = ROWS.includes(family) ? ROWS.indexOf(family) : ROWS.findIndex((name) => family.startsWith(`${name}-`));
  return row < 0 ? null : row;
}
