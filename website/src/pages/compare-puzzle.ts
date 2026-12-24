/** The Compare page with one puzzle selected: every try of every chosen model. */
import { movesInWords } from "../datasets/compare.ts";
import { endingOf, isOpen, shortestSolution, winsOn, type Ending, type Row } from "../datasets/index.ts";
import type { Benchmark } from "../data/schema.ts";
import { loadSolutions } from "../data/store.ts";
import { ENDINGS } from "../figures/parts.ts";
import { familyColor } from "../theme/color.ts";
import { character } from "../ui/character.ts";
import { button } from "../ui/controls.ts";
import { h, spoken } from "../ui/dom.ts";
import { money, plural, tokens } from "../ui/format.ts";

export interface PuzzleView {
  el: HTMLElement;
  show(puzzle: number, chosen: Row[], back: string): void;
}

/** `everyone` is every model at its highest effort, for the counts in the heading. */
export function puzzleView(data: Benchmark, everyone: Row[], go: (puzzle: number) => void, goBack: () => void): PuzzleView {
  let puzzle = 0;
  /** Which try's moves are on show, by run. */
  const open = new Map<string, number>();
  /** Where the tries are below each other, the moves open right under theirs, else below all three. Turning a phone changes that. */
  const narrow = matchMedia("(max-width: 760px)");
  let places: (() => void)[] = [];
  narrow.addEventListener("change", () => places.forEach((place) => place()));
  const last = data.puzzles.length - 1;

  // These buttons stay in place while the rest is redrawn, so they keep the focus.
  const step = (by: number) => () => {
    const to = puzzle + by;
    if (to >= 0 && to <= last) go(to);
  };
  const previous = button("Previous puzzle", step(-1));
  const next = button("Next puzzle", step(1));
  const back = button("", goBack, { class: "button quiet" });
  const body = h("div");
  const el = h("section", { class: "figure", id: "one-puzzle", "aria-labelledby": "one-puzzle-title" }, h("div", { class: "puzzle-nav" }, previous, next, back), body);

  function heading(): Node {
    const solvers = everyone.filter((r) => winsOn(data, r.run, puzzle) > 0);
    const n = solvers.length;
    const models = n === everyone.length ? `All ${n} models solve` : n ? `${n} of ${everyone.length} models ${plural(n, "solves", "solve")}` : `None of the ${everyone.length} models solves`;
    const split = (wanted: boolean) => `${solvers.filter((r) => isOpen(r.model) === wanted).length} of ${everyone.filter((r) => isOpen(r.model) === wanted).length}`;
    const shortest = shortestSolution(data, puzzle);
    return h(
      "header",
      { class: "figure-head" },
      h("h2", { id: "one-puzzle-title" }, `${models} “${data.puzzles[puzzle]!.name}”`),
      h(
        "p",
        { class: "lead" },
        `Number ${puzzle + 1} of ${last + 1} in order of difficulty. At their highest effort, ${split(false)} closed models and ${split(true)} open ones solve it. `,
        shortest === null ? "No model has solved it so far." : `The shortest solution we got is ${shortest} moves long.`,
      ),
    );
  }

  function modelTries(row: Row): HTMLElement {
    const { run, model } = row;
    const wins = winsOn(data, run, puzzle);
    const shortest = shortestSolution(data, puzzle);
    const panel = h("div", { class: "moves", hidden: true });
    const buttons = new Map<number, HTMLButtonElement>();
    const showMoves = (attempt: number | null) => {
      if (attempt === null) open.delete(run.slug);
      else open.set(run.slug, attempt);
      buttons.forEach((b, t) => {
        b.setAttribute("aria-expanded", String(t === attempt));
        b.firstChild!.textContent = t === attempt ? "Hide moves" : "Show moves";
      });
      panel.hidden = attempt === null;
      if (attempt === null) return;
      place();
      const stillWanted = () => panel.isConnected && open.get(run.slug) === attempt;
      panel.replaceChildren(h("p", { role: "status" }, "Loading the moves."));
      loadSolutions(data.puzzles[puzzle]!.id).then(
        (all) => stillWanted() && panel.replaceChildren(...solution(all[run.slug]?.[attempt] ?? null, attempt)),
        () => {
          if (!stillWanted()) return;
          showMoves(null);
          panel.hidden = false;
          panel.replaceChildren(h("p", { role: "alert" }, "Couldn't load the moves. Check your connection and try again."));
        },
      );
    };
    const tries = Array.from({ length: data.tries }, (_, t) => {
      const i = puzzle * data.tries + t;
      const ending = endingOf(run, i);
      const spent = [run.tokens[i] == null ? "" : `${tokens(run.tokens[i])} tokens`, run.costs[i] == null ? "" : money(run.costs[i])].filter(Boolean).join(", ");
      const toggle = ending === "won" ? button("Show moves", () => showMoves(open.get(run.slug) === t ? null : t), { class: "button quiet", "aria-expanded": "false" }) : null;
      toggle?.append(spoken(`, ${model.name}, try ${t + 1}`));
      if (toggle) buttons.set(t, toggle);
      return h("li", { class: ending === "won" ? "try won" : "try" }, h("span", { class: "try-name" }, `Try ${t + 1}`), h("span", { class: "try-end" }, ending === "won" ? `${run.moves[i]} moves` : ENDINGS[ending].name, ending === "won" && run.moves[i] === shortest && h("small", {}, " shortest here")), h("small", {}, spent), toggle);
    });
    const el = h(
      "section",
      { class: "model-tries", style: { "--c": familyColor(model) } },
      h("div", { class: "model-tries-head" }, h("h3", { class: "with-cast" }, character(model), model.name), h("p", {}, `${run.effort} effort, won ${wins} of ${data.tries}`)),
      h("ol", {}, tries),
      panel,
    );
    const place = () => {
      const attempt = open.get(run.slug);
      if (attempt !== undefined) (narrow.matches ? tries[attempt]! : el).append(panel);
    };
    places.push(place);
    const shown = open.get(run.slug);
    if (shown !== undefined) queueMicrotask(() => showMoves(shown));
    return el;
  }

  /** What the failures on show mean. */
  function failures(chosen: Row[]): HTMLElement | null {
    const seen = new Set(chosen.flatMap((r) => Array.from({ length: data.tries }, (_, t) => endingOf(r.run, puzzle * data.tries + t))));
    const terms = (Object.keys(ENDINGS) as Ending[]).filter((e) => e !== "won" && seen.has(e));
    return terms.length ? h("div", { class: "notes" }, terms.map((f) => h("p", {}, `${ENDINGS[f].name}: ${ENDINGS[f].meaning}.`))) : null;
  }

  return {
    el,
    show(p, chosen, backLabel) {
      if (p !== puzzle) open.clear();
      puzzle = p;
      previous.setAttribute("aria-disabled", String(p === 0));
      next.setAttribute("aria-disabled", String(p === last));
      back.textContent = backLabel;
      places = [];
      const notes = failures(chosen);
      body.replaceChildren(heading(), h("div", { class: "figure-body" }, chosen.map(modelTries)), ...(notes ? [notes] : []));
    },
  };
}

/** One solution as readable steps, with the raw letters to copy. */
function solution(raw: string | null, attempt: number): Node[] {
  if (!raw) return [h("p", {}, "We don't have the moves of this try.")];
  const status = h("span", { role: "status" });
  const letters = h("code", { class: "letters", hidden: true, tabindex: 0 }, raw);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(raw);
      status.textContent = "Copied.";
    } catch {
      status.textContent = "Your browser doesn't allow copying from here, but you can select the letters below.";
      letters.hidden = false;
      getSelection()?.selectAllChildren(letters);
    }
  };
  return [
    h("h4", {}, `Moves of try ${attempt + 1}`),
    h("p", { class: "steps" }, movesInWords(raw)),
    h("div", { class: "copy" }, button("Copy as letters", copy), status),
    letters,
    h("p", { class: "hint" }, "One letter per move: U\u00a0up, D\u00a0down, L\u00a0left, R\u00a0right, W\u00a0wait."),
  ];
}
