import { h, type HtmlAttrs } from "./dom.ts";

export interface Option<V extends string> {
  value: V;
  label: string;
}
export interface Control<V extends string> {
  el: HTMLElement;
  /** Reflect a value that changed elsewhere, for example through the address bar. */
  sync(value: V): void;
}

let count = 0;
/** One choice out of a few, shown side by side. Built on radio inputs, so the keyboard works as expected. */
export function choice<V extends string>(label: string, options: readonly Option<V>[], value: V, onChange: (v: V) => void): Control<V> {
  const name = `choice-${++count}`;
  const inputs = options.map((o) => h("input", { type: "radio", name, value: o.value, checked: o.value === value, onchange: () => onChange(o.value) }));
  // Not a fieldset: browsers don't agree on how to lay those out.
  const el = h(
    "div",
    { class: label.length > 8 ? "choice stacked" : "choice", role: "radiogroup", "aria-label": label },
    h("span", { class: "choice-label", "aria-hidden": "true" }, label),
    h("div", { class: "choice-options" }, options.map((o, i) => h("label", {}, inputs[i]!, h("span", {}, o.label)))),
  );
  return { el, sync: (v) => inputs.forEach((i) => (i.checked = i.value === v)) };
}

/** Room below the button that a panel needs, in pixels, for a finger and for a mouse. With less, the button moves to the top of the window first. */
const ROOM = { finger: 420, mouse: 240 };
/**
 * A button that opens a panel below itself, on top of the page. Escape or a click elsewhere closes it, and on phones a
 * button in it. What stands in `foot` stays in view while the rest of the panel scrolls.
 */
export function dropdown(label: string, content: Node[], foot: Node | null = null): HTMLElement {
  const finger = matchMedia("(pointer: coarse)");
  const done = button("Done", () => {
    panel.hidePopover();
    // The focus returns to the opener, which some phones mark as if a keyboard had put it there.
    if (finger.matches) opener.blur();
  });
  const panel: HTMLElement = h("div", { class: "dropdown-panel", tabindex: -1 }, content, h("div", { class: "dropdown-foot" }, foot, done));
  const opener = h("button", { type: "button", class: "dropdown" }, label);
  panel.popover = "auto";
  opener.popoverTargetElement = panel;
  const place = () => {
    const { left, bottom } = opener.getBoundingClientRect();
    panel.style.setProperty("--x", `${left + scrollX}px`);
    panel.style.setProperty("--y", `${bottom + scrollY}px`);
    panel.style.setProperty("--room", `${innerHeight - bottom}px`);
  };
  panel.addEventListener("beforetoggle", (e) => {
    const { top, bottom } = opener.getBoundingClientRect();
    if ((e as ToggleEvent).newState === "open" && innerHeight - bottom < ROOM[finger.matches ? "finger" : "mouse"]) scrollBy({ top: top - 12, behavior: "instant" });
    place();
  });
  addEventListener("resize", () => panel.matches(":popover-open") && place());
  return h("div", {}, opener, panel);
}

/** One thing that is on or off. The second part of a label in two parts is left out on phones. */
export function toggle(label: string | [string, string], on: boolean, onChange: (on: boolean) => void): { el: HTMLElement; sync(on: boolean): void } {
  const [main, rest] = typeof label === "string" ? [label] : label;
  const input = h("input", { type: "checkbox", role: "switch", checked: on, onchange: () => onChange(input.checked) });
  return { el: h("label", { class: "toggle" }, h("span", {}, main, rest && h("span", { class: "wide-only" }, rest)), input, h("i")), sync: (v) => void (input.checked = v) };
}

export function button(label: string, onClick: () => void, attrs: HtmlAttrs = {}): HTMLButtonElement {
  return h("button", { type: "button", class: "button", onclick: onClick, ...attrs }, label);
}
