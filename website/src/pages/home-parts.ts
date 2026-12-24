/** What the home page says besides the scores: the game, the test, how reliable a win is, the case studies in short, and why we made it. */
import { countAxis } from "../charts/axes.ts";
import { GAME } from "../data/outside.ts";
import { MAX_MOVES, type Benchmark } from "../data/schema.ts";
import { rows, winningLengths, type Row } from "../datasets/index.ts";
import { cases, type Case } from "../figures/cases.ts";
import { figure } from "../figures/figure.ts";
import { keepNames } from "../figures/names.ts";
import { columnsFor, gameLink, runTip } from "../figures/parts.ts";
import { REPOSITORY } from "../site.ts";
import { familyColor } from "../theme/color.ts";
import { h } from "../ui/dom.ts";
import { percent, whole } from "../ui/format.ts";
import { rule } from "../ui/words.ts";

export function about(data: Benchmark): HTMLElement {
  const { median, longest } = winningLengths(data);
  return h(
    "section",
    { class: "about", id: "about" },
    h(
      "div",
      {},
      h("h2", {}, "What is Baba Is You?"),
      h("p", {}, gameLink(), ` is a Sokoban-style game by ${GAME.author}. Three words in a line make a rule, and it only works while they stay in line. For example:`),
      h(
        "ul",
        { class: "rules" },
        h("li", {}, rule("wall is stop"), h("span", {}, "You can't walk through walls.")),
        h("li", {}, rule("wall is stop", "broken"), h("span", {}, "Push a word away and the rule stops working, so now you can.")),
        h("li", {}, rule("wall is win"), h("span", {}, "Now you win the level by walking into a wall.")),
      ),
      h("p", {}, h("a", { href: "baba-is-you.html" }, "How the game works, with levels you can play")),
    ),
    h(
      "div",
      {},
      h("h2", {}, "What we test"),
      h("p", {}, `Previous benchmarks based on the game mostly used simpler puzzles or let the model play interactively. We wanted to check long-term planning and problem solving on their own, so we took the ${data.puzzles.length} levels we judged to be the hardest and removed the tools and the feedback.`),
      h(
        "ol",
        { class: "steps-list" },
        h("li", {}, "The model gets the level as text, with an explanation of how the blocks and rules in it behave, so it doesn't need to know the game."),
        h("li", {}, `It answers with a full list of moves, up to ${whole(MAX_MOVES)} of them, without being able to try anything out first.`),
        h("li", {}, "We replay the moves in the real game and check if the level was won."),
      ),
      h("p", {}, `Solving the harder levels can take hundreds of moves and hundreds of thousands of thinking tokens. The median winning answer is ${median} moves long, and the longest is ${longest}. `, h("a", { href: "method.html" }, "More about the method")),
    ),
  );
}

/** Reliability against the number of puzzles solved. */
export function reliability(data: Benchmark): HTMLElement {
  const total = data.puzzles.length;
  const columns = columnsFor(data);
  const some = rows(data).filter((r) => r.metrics.reliability !== null);
  const rate = (r: Row) => r.metrics.reliability!;
  // Two models with about the same score and the most different reliability.
  const pairs = some.flatMap((a) => some.filter((b) => b.metrics.solved >= 10 && a.metrics.solved >= 10 && Math.abs(a.metrics.solved - b.metrics.solved) <= 1).map((b) => ({ a, b, gap: rate(a) - rate(b) })));
  const { a, b, gap } = pairs.reduce((x, y) => (y.gap > x.gap ? y : x));
  return figure({
    id: "home-reliability",
    title: "Reliability",
    lead: `We believe that testing models at pass@1 gives noisy results, so everything here is at pass@${data.tries}. This also lets us estimate how reliable a model is, meaning how often it wins the puzzles it's capable of solving.${gap > 0.1 ? ` For example, ${a.model.name} and ${b.model.name} solve about the same number of puzzles (${a.metrics.solved} and ${b.metrics.solved}), but ${a.model.short} wins them ${percent(rate(a))} of the time and ${b.model.short} only ${percent(rate(b))}.` : ""}`,
    data: () => ({
      x: countAxis(total, 10, `Puzzles solved, of ${total}`),
      y: countAxis(1, 0.25, "Reliability", percent),
      series: some.map((r) => ({ id: r.model.id, name: r.model.name, color: familyColor(r.model), join: "none", points: [{ id: r.run.slug, x: r.metrics.solved, y: rate(r), label: r.model.short, tip: runTip(r), hollow: r.model.weights === "pending", priority: r === a || r === b ? 2 * total : r.metrics.solved + rate(r) }] })),
    }),
    table: () => ({ caption: "Solved and reliability", unit: "models", rows: some, columns: [columns.run, columns.solved, columns.reliability, { label: "All tries won", align: "right", cell: (r) => percent(r.metrics.wins / r.metrics.attempts), sort: (r) => r.metrics.wins }] }),
  }).el;
}

function inShort(c: Case): HTMLElement {
  return h(
    "article",
    { class: "case", "aria-labelledby": `case-${c.id}` },
    h("div", { class: "case-text" }, h("h3", { id: `case-${c.id}` }, keepNames(c.title)), c.text.map((t) => h("p", {}, keepNames(t))), h("a", { href: `case-studies.html#${c.id}` }, "See the full data")),
    h("div", {}, c.board(), c.caution && h("div", { class: "notes" }, h("p", {}, keepNames(c.caution)))),
  );
}

export function caseStudies(data: Benchmark): HTMLElement {
  return h("section", { class: "cases", id: "case-studies" }, h("h2", {}, "Interesting findings"), cases(data).map(inShort));
}

export function why(): HTMLElement {
  return h(
    "section",
    { class: "about", id: "why" },
    h(
      "div",
      {},
      h("h2", {}, "Why we made this"),
      h("p", {}, "We've long had the problem of models that perform amazingly on public benchmarks but are very hard to actually do research with. We think there are two possible reasons for this. Public benchmarks aren't really representative of our work, and some of them may leak into training, either by mistake or because training is evaluated on benchmark progress."),
      h("p", {}, "That's why we've been building our own benchmarks for the kind of tasks we work on, and this is one of them. It was private until now, so no one could benchmaxx it. Sadly the last wave of models has saturated it, so we're releasing it."),
    ),
    h(
      "div",
      {},
      h("h2", {}, "Credits"),
      h("p", {}, "All credit for ", gameLink(), ` goes to the amazing ${GAME.author}. It's a really fun game to play, and it turns out to be a great LLM benchmark too.`),
      h("p", {}, "They also have a new ", h("s", {}, "benchmark"), " board game on the way, so check out ", h("a", { href: GAME.boardGame, rel: "noopener" }, "their Kickstarter"), "!"),
      h("p", {}, ...(REPOSITORY ? [h("a", { href: REPOSITORY, rel: "noopener" }, "Our repository"), " has everything needed to run the benchmark except for the levels themselves. For those you'll"] : ["To run the benchmark you'll"]), " need your own copy of the game, which we encourage everyone to buy."),
    ),
  );
}
