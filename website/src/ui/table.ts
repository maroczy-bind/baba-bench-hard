import { h, spoken } from "./dom.ts";

export interface Column<R> {
  label: string;
  /** What to show. */
  cell: (row: R) => Node | string;
  /** What to sort by. Leave out for columns that should not sort. Null sorts last. */
  sort?: (row: R) => number | string | null;
  align?: "left" | "right";
  /** Plain explanation shown on hover. */
  title?: string;
  /** How to read the pictures in this column, printed above the table. */
  key?: string;
  /** Shown in place of the label at the top of the column. The label is still read out. */
  head?: () => Node;
}
export interface TableSpec<R> {
  caption: string;
  columns: Column<R>[];
  rows: R[];
  /** What to say when there are no rows. */
  empty?: string;
  /** What the rows are, in the plural, for the button that shows all of them. */
  unit?: string;
  /** For many columns: in a window up to this wide, each row becomes a list of its own, so nothing has to scroll sideways. */
  stack?: number;
}
export interface Table<R> {
  el: HTMLElement;
  /** Show other rows or columns. The reader's sorting stays while its column does. */
  update(change: Partial<TableSpec<R>>): void;
}

/** Widest window, in pixels, that gets the layouts for phones. The same number is in board.css. */
const PHONE = 767;
/** Keep a class on an element while the window fits a media query. */
function whileFits(el: HTMLElement, name: string, query: string): void {
  const media = matchMedia(query);
  const set = () => el.classList.toggle(name, media.matches);
  media.addEventListener("change", set);
  set();
}

/** How many rows of a long table phones show at first. The rule in figures.css hides the ones after them. */
const FOLDED = 8;
/**
 * For an element with a long table in it. On phones a list that scrolls inside a page that scrolls is a trap for the
 * finger, so there it shows its first rows and a button for the others. `below` is the widest window that gets this.
 */
export function folding(el: HTMLElement, below = PHONE): { show(rows: number, what: string): void } {
  whileFits(el, "fold", `(max-width: ${below}px), (pointer: coarse) and (max-height: 520px)`);
  let text = "";
  const button = h("button", { type: "button", class: "button unfold", onclick: () => {
    const open = el.classList.toggle("unfolded");
    label();
    if (!open) el.scrollIntoView({ block: "start" });
  } });
  const label = () => {
    const open = el.classList.contains("unfolded");
    button.textContent = open ? "Show fewer" : `Show all ${text}`;
    button.setAttribute("aria-expanded", String(open));
  };
  el.append(button);
  return {
    show(rows, what) {
      text = `${rows} ${what}`;
      button.hidden = rows <= FOLDED;
      label();
    },
  };
}

/** A table whose columns sort on click. `sorted` names the column its rows arrive sorted by, highest first. */
export function table<R>(first: TableSpec<R>, options: { sorted?: string } = {}): Table<R> {
  let spec = first;
  /** Columns are remembered by name, because an update can add, drop or move them. */
  let by: { label: string; dir: 1 | -1 } | undefined = options.sorted === undefined ? undefined : { label: options.sorted, dir: -1 };
  const key = h("p", { class: "table-key" });
  const caption = h("caption", { class: "visually-hidden" });
  // The roles repeat what the elements mean, because a style that lays out rows in another way can take that from them.
  const head = h("tr", { role: "row" });
  const body = h("tbody", { role: "rowgroup" });
  const scroller = h("div", { class: "table-scroll", tabindex: 0, role: "region" }, h("table", { role: "table" }, caption, h("thead", { role: "rowgroup" }, head), body));

  function sortBy(c: Column<R>) {
    const first: 1 | -1 = spec.rows.some((r) => typeof c.sort!(r) === "number") ? -1 : 1;
    by = { label: c.label, dir: by?.label === c.label ? (-by.dir as 1 | -1) : first };
    drawRows();
  }
  function sorted(): R[] {
    const value = spec.columns.find((c) => c.label === by?.label)?.sort;
    if (!by || !value) return spec.rows;
    const { dir } = by;
    return [...spec.rows].sort((a, b) => {
      const x = value(a);
      const y = value(b);
      if (x === null || y === null) return x === y ? 0 : x === null ? 1 : -1;
      return (typeof x === "number" && typeof y === "number" ? x - y : String(x).localeCompare(String(y))) * dir;
    });
  }
  function drawRows() {
    spec.columns.forEach((c, i) => {
      const th = head.children[i]!;
      if (by?.label === c.label) th.setAttribute("aria-sort", by.dir === 1 ? "ascending" : "descending");
      else th.removeAttribute("aria-sort");
    });
    body.replaceChildren(
      ...sorted().map((r) => h("tr", { role: "row" }, spec.columns.map((c, i) => h(i === 0 ? "th" : "td", { role: i === 0 ? "rowheader" : "cell", scope: i === 0 ? "row" : undefined, class: c.align === "right" ? "num" : undefined, "data-label": first.stack && i ? c.label : undefined }, c.cell(r))))),
    );
    if (!spec.rows.length && spec.empty) body.append(h("tr", { role: "row" }, h("td", { role: "cell", class: "table-empty", colspan: spec.columns.length }, spec.empty)));
    scroller.scrollTop = 0;
  }
  function update(change: Partial<TableSpec<R>>) {
    spec = { ...spec, ...change };
    key.textContent = spec.columns.map((c) => c.key ?? "").join(" ").trim();
    key.hidden = !key.textContent;
    caption.textContent = spec.caption;
    scroller.setAttribute("aria-label", spec.caption);
    head.replaceChildren(
      ...spec.columns.map((c) =>
        h("th", { role: "columnheader", scope: "col", class: c.align === "right" ? "num" : undefined, title: c.title }, c.sort ? h("button", { type: "button", onclick: () => sortBy(c) }, c.label) : c.head ? [spoken(c.label), c.head()] : c.label),
      ),
    );
    drawRows();
    markMore();
  }

  /** Let the style fade the right or lower edge while there is more beyond it. */
  const markMore = () => {
    scroller.toggleAttribute("data-before", scroller.scrollLeft > 1);
    scroller.toggleAttribute("data-more", scroller.scrollLeft + scroller.clientWidth < scroller.scrollWidth - 1);
    scroller.toggleAttribute("data-below", scroller.scrollTop + scroller.clientHeight < scroller.scrollHeight - 1);
  };
  scroller.addEventListener("scroll", markMore, { passive: true });
  new ResizeObserver(markMore).observe(scroller);

  update(first);
  const el = h("div", { class: "table" }, key, scroller);
  if (first.stack) whileFits(el, "stack", `(max-width: ${first.stack}px)`);
  return { el, update };
}
