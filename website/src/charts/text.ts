let ruler: CanvasRenderingContext2D | null | undefined;

/** An element's font, for textWidth(). The short form `font` is empty where the digits have a fixed width. */
export function fontOf(el: Element): string {
  const { font, fontWeight, fontSize, fontFamily } = getComputedStyle(el);
  return font || `${fontWeight} ${fontSize} ${fontFamily}`;
}

/** Width of a text in pixels. `font` is a CSS font, such as a computed style's. */
export function textWidth(text: string, font: string): number {
  ruler ??= document.createElement("canvas").getContext("2d");
  if (!ruler) return text.length * 7;
  ruler.font = font;
  return ruler.measureText(text).width;
}
