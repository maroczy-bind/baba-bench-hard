/** A list of models to tick, grouped by lab. It shows a choice and reports clicks; the page keeps the choice itself. */
import { button } from "./controls.ts";
import { h } from "./dom.ts";

export interface PickItem {
  id: string;
  name: string;
  /** Small print after the name. */
  sub?: string;
  lab: string;
  color: string;
  /** Puzzles solved, printed at the end of the line. */
  solved: number;
  /** A picture in front of the name. */
  picture?: Node | null;
  onHover?: (on: boolean) => void;
}
export interface Picker {
  el: HTMLElement;
  /** Offer only the `listed` items, with a tick on each that is not in `hidden`. The `locked` ones cannot change right now. */
  sync(listed: ReadonlySet<string>, hidden: ReadonlySet<string>, locked?: ReadonlySet<string>): void;
}

/** Labs in the order of their best model. Labs with a single item share the last group. */
function byLab(items: PickItem[]): [string, PickItem[]][] {
  const labs = [...Map.groupBy([...items].sort((a, b) => b.solved - a.solved), (i) => i.lab)];
  return [...labs.filter(([, list]) => list.length > 1), ["Other labs", labs.filter(([, list]) => list.length === 1).flatMap(([, list]) => list)]];
}

export function picker(label: string, items: PickItem[], on: { solved: string; pick(id: string, shown: boolean): void; all?(shown: boolean): void }): Picker {
  const groups = byLab(items).map(([name, list]) => {
    const lines = list.map((item) => {
      const box = h("input", { type: "checkbox", onchange: () => on.pick(item.id, box.checked) });
      const el = h(
        "label",
        { class: "pick", onpointerenter: () => item.onHover?.(true), onpointerleave: () => item.onHover?.(false) },
        box,
        h("i", { style: { "--c": item.color } }),
        item.picture,
        h("span", {}, item.name, item.sub && [" ", h("small", {}, item.sub)]),
        h("b", {}, String(item.solved)),
      );
      return { id: item.id, box, el };
    });
    return { lines, el: h("div", {}, h("h3", {}, name), lines.map((l) => l.el)) };
  });
  const el = h(
    "div",
    { class: "picker", role: "group", "aria-label": label },
    h(
      "div",
      { class: "picker-all" },
      ...(on.all ? [button("Show all", () => on.all!(true), { class: "button quiet" }), button("Hide all", () => on.all!(false), { class: "button quiet" })] : []),
      h("span", { title: on.solved }, "Solved"),
    ),
    h("div", { class: "picker-groups" }, groups.map((g) => g.el)),
  );
  return {
    el,
    sync(listed, hidden, locked) {
      for (const group of groups) {
        for (const line of group.lines) {
          line.box.checked = !hidden.has(line.id);
          line.box.disabled = !!locked?.has(line.id);
          line.el.hidden = !listed.has(line.id);
        }
        group.el.hidden = group.lines.every((l) => l.el.hidden);
      }
    },
  };
}
