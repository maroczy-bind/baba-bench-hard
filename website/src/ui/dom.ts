type Child = Node | string | number | null | undefined | false;
type Value = string | number | boolean | null | undefined;

type Handlers = { [K in keyof GlobalEventHandlersEventMap as `on${K}`]?: (event: GlobalEventHandlersEventMap[K]) => void };
type Shared = Handlers & { [K in `aria-${string}` | `data-${string}`]?: Value } & {
  class?: Value;
  id?: string;
  role?: string;
  style?: Record<string, string | number>;
  tabindex?: number;
};
/** What h() accepts. A misspelled name is a type error. */
export type HtmlAttrs = Shared & { [K in "allow" | "checked" | "colspan" | "for" | "hidden" | "href" | "label" | "loading" | "max" | "min" | "name" | "referrerpolicy" | "rel" | "scope" | "src" | "step" | "title" | "type" | "value"]?: Value };
type SvgAttrs = Shared & { [K in "d" | "height" | "href" | "viewBox" | "width" | "x" | "x1" | "x2" | "y" | "y1" | "y2"]?: Value };

function apply(el: HTMLElement | SVGElement, attrs: HtmlAttrs | SvgAttrs, children: (Child | Child[])[]) {
  for (const [key, value] of Object.entries(attrs)) {
    if (value === undefined || value === null || value === false) continue;
    if (typeof value === "function") el.addEventListener(key.slice(2), value as EventListener);
    else if (typeof value === "object") for (const [k, v] of Object.entries(value)) el.style.setProperty(k, String(v));
    else el.setAttribute(key, value === true ? "" : String(value));
  }
  for (const c of children.flat()) if (c !== null && c !== undefined && c !== false) el.append(typeof c === "object" ? c : String(c));
}

/** Create an HTML element. Strings become text nodes, never markup. */
export function h<K extends keyof HTMLElementTagNameMap>(tag: K, attrs: HtmlAttrs = {}, ...children: (Child | Child[])[]): HTMLElementTagNameMap[K] {
  const el = document.createElement(tag);
  apply(el, attrs, children);
  return el;
}

/** Create an SVG element. */
export function s<K extends keyof SVGElementTagNameMap>(tag: K, attrs: SvgAttrs = {}, ...children: (Child | Child[])[]): SVGElementTagNameMap[K] {
  const el = document.createElementNS("http://www.w3.org/2000/svg", tag);
  apply(el, attrs, children);
  return el;
}

/** A canvas of so many pixels. What it shows has to be in the page as text too. */
export const canvas = (width: number, height: number): HTMLCanvasElement => Object.assign(h("canvas", { "aria-hidden": "true" }), { width, height });

/** Text for screen readers only. */
export const spoken = (text: string) => h("span", { class: "visually-hidden" }, text);

export const reducedMotion = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
