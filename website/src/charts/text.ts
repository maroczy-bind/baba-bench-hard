let ruler: CanvasRenderingContext2D | null | undefined;

/** Width of a text in pixels. `font` is a CSS font, such as a computed style's. */
export function textWidth(text: string, font: string): number {
  ruler ??= document.createElement("canvas").getContext("2d");
  if (!ruler) return text.length * 7;
  ruler.font = font;
  return ruler.measureText(text).width;
}
