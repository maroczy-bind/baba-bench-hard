import { countAxis } from "../charts/axes.ts";
import type { GridShape, RowsShape } from "../charts/shapes.ts";
import { MAX_MODELS, describeRange, everyModel, indicesOf, overlap, overlapSentences, parseRange, parseRuns, rangePhrase, runNames, sizeOf, solvedSentence, steadySentence, type Range } from "../datasets/compare.ts";
import { metricsOf, rows, solutionLengths, solversPerPuzzle, winsOn, type Row } from "../datasets/index.ts";
import type { Benchmark, Run } from "../data/schema.ts";
import { benchmark, modelOf } from "../data/store.ts";
import { figure } from "../figures/figure.ts";
import { keepNames } from "../figures/names.ts";
import { TRIES_WON, columnsFor, stoppedNote } from "../figures/parts.ts";
import { wordsFor } from "../figures/presentation.ts";
import { familyColor } from "../theme/color.ts";
import { character } from "../ui/character.ts";
import { button, choice, dropdown, toggle } from "../ui/controls.ts";
import { h } from "../ui/dom.ts";
import { capital, count, firmHyphens, list, money, percent, plural, word } from "../ui/format.ts";
import { picker } from "../ui/picker.ts";
import { rangeStrip } from "../ui/range-strip.ts";
import { createState } from "../ui/state.ts";
import { table, type Column } from "../ui/table.ts";
import { puzzleView } from "./compare-puzzle.ts";

const FIRST_SHOWN = "claude-opus-5-6-max,gpt-6.3-astra-max,kimi-k3.1-pro-max";
/** Size of the "easiest" and "hardest" shortcuts. */
const FEW = 15;

export function render(): Node[] {
  const data = benchmark();
  const total = data.puzzles.length;
  const columns = columnsFor(data);
  const everyone = rows(data);
  const solvers = solversPerPuzzle(data, everyone);
  const slugs = (runs: Run[]) => runs.map((r) => r.slug).join(",");
  const known = parseRuns(FIRST_SHOWN, data.runs);
  const firstRuns = known.length ? known : [everyone[0]!.run];
  const state = createState({ models: slugs(firstRuns), from: "1", to: String(total) }, {});

  /** The range under the reader's finger while they are still dragging. */
  let dragged: Range | null = null;
  const settled = () => parseRange(state.value.from, state.value.to, total);
  const range = () => dragged ?? settled();
  const runs = () => {
    const found = parseRuns(state.value.models, data.runs);
    return found.length ? found : firstRuns;
  };
  const chosen = (): Row[] => runs().map((run) => ({ run, model: modelOf(run), metrics: metricsOf(data, run, indicesOf(range())) }));
  const pickRange = (from: number, to: number) => {
    dragged = null;
    // One puzzle has a view of its own, so the browser's Back button should lead out of it.
    const otherView = (from === to) !== (sizeOf(settled()) === 1);
    state.set({ from: String(from + 1), to: String(to + 1) }, otherView ? "visit" : "replace");
  };
  const pickPuzzle = (p: number) => pickRange(p, p);

  // Models
  const models = modelPicker(data, (next) => state.set({ models: slugs(next) }));

  // Puzzles
  const shortcuts: Record<"all" | "easiest" | "hardest", Range> = { all: { from: 0, to: total - 1 }, easiest: { from: 0, to: FEW - 1 }, hardest: { from: total - FEW, to: total - 1 } };
  type Shortcut = keyof typeof shortcuts | "";
  const shortcutOf = (r: Range): Shortcut => (Object.keys(shortcuts) as (keyof typeof shortcuts)[]).find((k) => shortcuts[k].from === r.from && shortcuts[k].to === r.to) ?? "";
  const quick = choice<Shortcut>(
    "Puzzles",
    [{ value: "all", label: `All ${total}` }, { value: "easiest", label: `Easiest ${FEW}` }, { value: "hardest", label: `Hardest ${FEW}` }],
    shortcutOf(range()),
    (v) => v && pickRange(shortcuts[v].from, shortcuts[v].to),
  );
  const byName = puzzlePicker(data, solvers, (p) => {
    pickPuzzle(p);
    showResults();
  });
  const inWords = h("p", { class: "selected", role: "status" });
  const solvedBy = (p: number) => `${solvers[p]} of ${everyone.length} models`;
  const puzzleTitle = (p: number) => `${p + 1}. ${data.puzzles[p]!.name}`;
  const strip = rangeStrip(
    data.puzzles.map((puzzle, p) => ({ height: solvers[p]! / everyone.length, text: `${p + 1}, ${puzzle.name}, solved by ${solvedBy(p)}`, tip: { title: puzzleTitle(p), rows: [["Solved by", solvedBy(p)]] } })),
    { from: "First puzzle", to: "Last puzzle" },
    (from, to) => {
      dragged = { from, to };
      drawControls();
      // A drag starts on one puzzle; the one-puzzle view waits until the reader lets go there.
      if (from !== to) drawResults();
    },
    pickRange,
  );

  // Results for several puzzles
  const phrase = () => rangePhrase(range(), total);
  const size = () => sizeOf(range());
  const solvedShape = (): RowsShape => {
    const n = size();
    return {
      axis: countAxis(n, n > 25 ? 10 : n > 8 ? 5 : 1, "Puzzles"),
      legend: TRIES_WON.map(({ name, fill, color }) => ({ name, fill, ...(color ? { color } : {}) })),
      rows: chosen().map((r) => ({
        id: r.run.slug,
        who: r.model,
        label: r.model.name,
        sub: `${r.run.effort} effort`,
        color: familyColor(r.model),
        segments: TRIES_WON.map(({ wins, name, fill, color }) => ({ name, fill, value: r.metrics.byWins[wins], ...(color ? { color } : {}) })),
        value: `${r.metrics.solved} of ${n}`,
        tip: { title: r.model.name, who: r.model, rows: [...TRIES_WON.map(({ wins, name }): [string, string] => [name, String(r.metrics.byWins[wins])]), ["Reliability", percent(r.metrics.reliability)]] },
      })),
    };
  };
  const solved = figure({
    id: "compare-solved",
    title: "Puzzles solved",
    lead: () => {
      const list = chosen();
      return `${solvedSentence(runNames(list), list.map((r) => r.metrics.solved), phrase(), size())} The colors show how many of the ${count(data.tries)} tries were won.`;
    },
    data: solvedShape,
    table: () => ({
      caption: "Puzzles by number of tries won",
      rows: chosen(),
      columns: [columns.run, ...TRIES_WON.map(({ wins, name }): Column<Row> => ({ label: name, align: "right", cell: (r) => String(r.metrics.byWins[wins]), sort: (r) => r.metrics.byWins[wins] }))],
    }),
  });

  type Compared = Row & { average: number | null };
  const summaryRows = (): { shared: number; list: Compared[] } => {
    const list = chosen();
    const { shared, average } = solutionLengths(data, list, indicesOf(range()));
    return { shared, list: list.map((r, i) => ({ ...r, average: average[i]! })) };
  };
  const summaryLead = h("p", { class: "lead" });
  const summaryNotes = h("div", { class: "notes" });
  const summaryTable = table({
    stack: 767,
    caption: "Cost, reliability and tokens on the selected puzzles",
    rows: summaryRows().list,
    columns: [
      columns.run,
      { label: "Solved", align: "right", cell: (r) => `${r.metrics.solved} of ${r.metrics.puzzles}`, sort: (r) => r.metrics.solved },
      columns.costPerSolve,
      columns.reliability,
      columns.cost,
      columns.tokens,
      { label: "Average shortest solution", align: "right", cell: (r) => (r.average === null ? "–" : `${Math.round(r.average)} moves`), sort: (r) => r.average },
    ] satisfies Column<Compared>[],
  });
  const summary = h(
    "section",
    { class: "figure", id: "compare-summary", "aria-labelledby": "compare-summary-title" },
    h("header", { class: "figure-head" }, h("h2", { id: "compare-summary-title" }, "Cost, tokens and reliability"), summaryLead),
    summaryTable.el,
    summaryNotes,
  );
  function drawSummary() {
    const { shared, list } = summaryRows();
    const who = list.length === 1 ? "it" : everyModel(list.length);
    summaryLead.textContent = keepNames(`${costSentence(list)} Reliability is how often a model wins the puzzles it solved, and the tokens and cost per attempt are averages.`);
    summaryTable.update({ rows: list });
    const { from, to } = range();
    const lengths = shared
      ? `The average shortest solution only counts the ${shared === 1 ? "one puzzle" : `${shared} puzzles`} that ${who} solved.`
      : `${list.length === 1 ? "It solved no puzzle here" : `No puzzle here was solved by ${who}`}, so there is no solution length to show.`;
    const stopped = stoppedNote(list, { cost: true, codes: (r) => r.run.outcomes.slice(from * data.tries, (to + 1) * data.tries) });
    summaryNotes.replaceChildren(...[lengths, stopped].flatMap((text) => (text ? [h("p", {}, keepNames(text))] : [])));
  }

  /** What the chosen models solve together. */
  const gridFinding = () => {
    const picked = chosen();
    const names = runNames(picked);
    const puzzles = indicesOf(range());
    if (picked.length === 1) return `${names[0]} wins all ${count(data.tries)} tries on ${picked[0]!.metrics.byWins[3] || "none"} of ${phrase().some}.`;
    const together = overlap(data, picked, puzzles);
    if (together.all.length === puzzles.length) return steadySentence(puzzles.filter((p) => picked.every((r) => winsOn(data, r.run, p) === data.tries)).length, names, phrase(), size());
    const { title, rest } = overlapSentences(together, names, phrase(), size());
    return `${title} ${rest}`.trim();
  };
  const grid = figure({
    id: "compare-grid",
    title: "Puzzle by puzzle",
    lead: () => `${gridFinding()} Each column is a puzzle, from easy to hard, and ${wordsFor("compare-grid").count} are the tries won. Choose a column to see every try.`,
    data: (): GridShape => {
      const picked = chosen();
      const names = runNames(picked);
      const puzzles = indicesOf(range());
      return {
        max: data.tries,
        legend: TRIES_WON.map(({ wins, name }) => ({ value: wins, name })),
        columns: puzzles.map((p) => ({
          id: String(p),
          tick: tickAt(p, range()),
          tip: { title: puzzleTitle(p), rows: [...picked.map((r, i): [string, string] => [names[i]!, `won ${winsOn(data, r.run, p)} of ${data.tries}`]), ["All models", `${solvers[p]} of ${everyone.length} solve it`]], text: matchMedia("(hover: none)").matches ? "Tap again to see every try." : "Click to see every try." },
        })),
        rows: picked.map((r, i) => ({
          id: r.run.slug,
          who: r.model,
          label: r.model.name,
          sub: `${r.run.effort} effort`,
          color: familyColor(r.model),
          cells: puzzles.map((p) => ({ value: winsOn(data, r.run, p), label: `${puzzleTitle(p)}, ${names[i]}: won ${winsOn(data, r.run, p)} of ${data.tries}` })),
        })),
        onPick: (p) => {
          pickPuzzle(Number(p));
          showResults();
        },
      };
    },
    tableLabel: "Show as a table, with puzzle names",
    table: () => {
      const picked = chosen();
      const names = runNames(picked);
      return {
        caption: "Tries won on each puzzle",
        unit: "puzzles",
        rows: indicesOf(range()),
        columns: [
          {
            label: "Puzzle",
            key: `The numbers are the tries won, of ${data.tries}.`,
            cell: (p: number) => h("span", {}, `${p + 1}. `, button(data.puzzles[p]!.name, () => { pickPuzzle(p); showResults(); }, { class: "button quiet" })),
            sort: (p: number) => p,
          },
          ...picked.map((r, i): Column<number> => ({ label: firmHyphens(names[i]!), align: "right", cell: (p) => String(winsOn(data, r.run, p)), sort: (p) => winsOn(data, r.run, p) })),
          { label: "Models that solve it", align: "right", cell: (p: number) => `${solvers[p]} of ${everyone.length}`, sort: (p: number) => solvers[p]! },
        ],
      };
    },
  });

  // Results for one puzzle
  let lastRange: Range = shortcuts.all;
  const onePuzzle = puzzleView(data, everyone, pickPuzzle, () => {
    pickRange(lastRange.from, lastRange.to);
    showResults();
  });

  const results = h("div", { class: "results", tabindex: -1 });
  /** Bring the results to the reader when the control they used has gone. */
  function showResults() {
    results.scrollIntoView();
    results.focus({ preventScroll: true });
  }
  function drawControls() {
    const r = range();
    const one = sizeOf(r) === 1;
    models.sync(runs());
    quick.sync(shortcutOf(r));
    byName.sync(one ? r.from : null);
    inWords.textContent = describeRange(r, data.puzzles);
    strip.sync(r.from, r.to);
  }
  function drawResults() {
    const r = range();
    const one = sizeOf(r) === 1;
    const view = one ? [onePuzzle.el] : [solved.el, summary, grid.el];
    if (view[0]!.parentNode !== results) results.replaceChildren(...view);
    if (one) {
      onePuzzle.show(r.from, chosen(), `Back to ${describeRange(lastRange, data.puzzles).replace(/^[AP]/, (c) => c.toLowerCase())}`);
      return;
    }
    // Not the ones a finger only passes on its way.
    if (!dragged) lastRange = r;
    solved.refresh();
    drawSummary();
    grid.refresh();
  }
  state.onChange(() => {
    drawControls();
    drawResults();
  });
  drawControls();
  drawResults();

  return [
    h("header", { class: "head" }, h("h1", {}, "Compare models"), h("div", {}, h("p", {}, `Pick up to ${count(MAX_MODELS)} models and the puzzles you want to compare them on. If you pick a single puzzle, you can see every try and the winning moves.`))),
    h(
      "div",
      { class: "compare-controls" },
      models.el,
      h("div", { class: "controls" }, quick.el, byName.el),
      inWords,
      strip.el,
      h("div", { class: "strip-ends" }, h("span", {}, "Easiest"), h("span", {}, "Hardest")),
      h("p", { class: "hint" }, "Each column is a puzzle, and the taller it is, the more models solve it.", h("span", { class: "wide-only" }, " You can drag across the columns, click on one, or move the handles.")),
    ),
    results,
  ];
}

const ALL_ATTEMPTS = "That includes the failed attempts.";
/** The lowest cost per solve among the chosen models. */
function costSentence(picked: Row[]): string {
  const names = runNames(picked);
  const costs = picked.map((r) => r.metrics.costPerSolve);
  const paid = costs.filter((c) => c !== null);
  if (!paid.length) return `${picked.length === 1 ? `${names[0]} wins no attempt here` : picked.length === 2 ? "Neither model wins an attempt here" : "None of these models wins an attempt here"}, so there is no cost per solve.`;
  const lowest = money(Math.min(...paid));
  if (picked.length === 1) return `One solve costs ${names[0]} ${lowest}. ${ALL_ATTEMPTS}`;
  if (paid.length === 1) return `Only ${names[costs.findIndex((c) => c !== null)]} wins any attempt here. One solve costs ${lowest}. ${ALL_ATTEMPTS}`;
  const cheapest = names.filter((_, i) => costs[i] !== null && money(costs[i]!) === lowest);
  return `${list(cheapest)} ${plural(cheapest.length, "has", "have")} the lowest cost per solve: ${lowest}. ${ALL_ATTEMPTS}`;
}

/** Number some of the columns: all when there are few, else every fifth or tenth, and both ends if they have room. */
function tickAt(p: number, r: Range): string {
  const at = p + 1;
  const every = sizeOf(r) > 25 ? 10 : sizeOf(r) > FEW ? 5 : 1;
  if (at % every === 0) return String(at);
  const toNext = every - (at % every);
  return (p === r.from && toNext > every / 4) || (p === r.to && at % every > every / 4) ? String(at) : "";
}

/** The chosen models as removable tags, and a list to tick more in. */
function modelPicker(data: Benchmark, onPick: (runs: Run[]) => void): { el: HTMLElement; sync(runs: Run[]): void } {
  let current: Run[] = [];
  let every = false;
  const nameOf = (run: Run) => `${modelOf(run).name}, ${run.effort}`;
  const tags = h("ul", { class: "tags", role: "list" });
  const hint = h("p", { class: "hint", role: "status" });
  const list = picker(
    "Models to compare",
    rows(data, "all", "all").map(({ run, model, metrics }) => ({ id: run.slug, name: model.name, ...(run.highestEffort ? {} : { sub: run.effort }), lab: model.lab, color: "var(--ink)", solved: metrics.solved, picture: character(model) })),
    { solved: "Puzzles solved", pick: (slug, shown) => onPick(shown ? [...current, data.runs.find((r) => r.slug === slug)!] : current.filter((r) => r.slug !== slug)) },
  );
  const levels = toggle("Every effort level", false, (on) => {
    every = on;
    sync(current);
  });
  // Before the tags, so that it stays in place while they come and go.
  const limit = h("p", { class: "limit" });
  const add = dropdown("Choose models", [levels.el, list.el], limit);

  function remove(index: number) {
    onPick(current.filter((_, i) => i !== index));
    const buttons = tags.querySelectorAll("button");
    (buttons[Math.min(index, buttons.length - 1)] ?? add.querySelector("button")!).focus();
  }
  function sync(next: Run[]) {
    current = next;
    const chosen = new Set(next.map((r) => r.slug));
    const others = data.runs.filter((r) => !chosen.has(r.slug)).map((r) => r.slug);
    const full = next.length >= MAX_MODELS;
    tags.replaceChildren(
      ...next.map((run, i) =>
        h("li", { class: "tag" }, character(modelOf(run)), h("span", {}, modelOf(run).name, " ", h("small", {}, run.effort)), next.length > 1 && h("button", { type: "button", "aria-label": `Remove ${nameOf(run)}`, onclick: () => remove(i) }, "×")),
      ),
    );
    list.sync(new Set(data.runs.filter((r) => every || r.highestEffort || chosen.has(r.slug)).map((r) => r.slug)), new Set(others), new Set(full ? others : next.length === 1 ? chosen : []));
    hint.textContent = full ? `${capital(word(MAX_MODELS))} models is the limit. Remove one to add another.` : next.length === 1 ? "Add a second model to compare. The last one cannot be removed." : "";
    // Also in the panel, which covers the other one.
    limit.textContent = full ? hint.textContent : "";
  }
  return { el: h("div", { class: "compare-models", role: "group", "aria-label": "Models to compare" }, h("div", {}, add, tags, hint)), sync };
}

/** Every puzzle by name, with how many models solve it. */
function puzzlePicker(data: Benchmark, solvers: number[], onPick: (puzzle: number) => void): { el: HTMLElement; sync(puzzle: number | null): void } {
  const items = data.puzzles.map((p, i) =>
    h(
      "button",
      {
        type: "button",
        class: "puzzle-pick",
        onclick: () => {
          items[i]!.closest<HTMLElement>("[popover]")?.hidePopover();
          onPick(i);
        },
      },
      h("small", {}, String(i + 1)),
      h("span", {}, p.name),
      h("b", { title: "Models that solve it" }, String(solvers[i])),
    ),
  );
  return {
    el: dropdown("Choose one puzzle", [h("p", { class: "picker-all" }, h("span", {}, "Models that solve it")), h("div", { class: "puzzle-picks" }, items)]),
    sync: (puzzle) => items.forEach((b, i) => (i === puzzle ? b.setAttribute("aria-current", "true") : b.removeAttribute("aria-current"))),
  };
}
