import { benchmark } from "../data/store.ts";
import { EFFORTS, MAX_MOVES, type Benchmark, type Model, type Run } from "../data/schema.ts";
import { endings, rows, type Ending } from "../datasets/index.ts";
import { keepNames } from "../figures/names.ts";
import { ENDINGS, gameLink, modelCell, priceNotes, sizeOf, stoppedNote, weightsLabel } from "../figures/parts.ts";
import { REPOSITORY } from "../site.ts";
import { h } from "../ui/dom.ts";
import { capital, count, day, list, params, plural, whole, word } from "../ui/format.ts";
import { folding, table, type Column } from "../ui/table.ts";

/**
 * Facts the results do not hold, taken from README.md, KNOWN_ISSUES.md and the notes in data/models.json.
 * Checked on 2026-12-22. Check them again when one of those files changes.
 */
const BY_HAND = {
  game: "Linux version 481d",
  memorized: "Some solutions are online. They're a very small part of the pretraining data, but we cannot rule out that a model has seen one before.",
  rules: "A few very rare rules and rule combinations were not described clearly enough, which might have caused some models to fail some levels. We do not expect this to change the overall results of the benchmark, and a clearer version is in preparation. All of the results in this benchmark use the same prompts to describe each level.",
  providerPrices: ["Mistral", "Inkling", "Intellect-4", "Qwen"],
  claudeCode: "Claude Code also tells the model its own name and the ID of the level.",
};
/** The programs in results/, in words. A new one shows up under its own name until it is added here. */
const PROGRAMS: Record<string, string> = { "claude-code-cli": "Claude Code", "codex-cli": "Codex CLI", "antigravity-cli": "Antigravity CLI", "opencode-cli": "OpenCode" };
const program = (run: Run) => PROGRAMS[run.harness] ?? run.harness;
const viaApi = (run: Run) => run.harness.endsWith("-api");

const dollars = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 4 });
const sum = (values: number[]) => values.reduce((a, b) => a + b, 0);

type Text = (string | Node)[];
const p = (...text: Text) => h("p", {}, text.map((t) => (typeof t === "string" ? keepNames(t) : t)));
const strong = (text: string) => h("strong", {}, text);
const point = (name: string, ...text: string[]) => h("li", {}, strong(`${name}. `), keepNames(text.filter(Boolean).join(" ")));

export function render(): Node[] {
  const data = benchmark();
  return [
    h(
      "header",
      { class: "head" },
      h("h1", {}, "How the benchmark works"),
      h("div", {}, p("How we picked the puzzles, how we run the models, and how we calculate the scores and costs.")),
    ),
    h("div", { class: "prose method" }, sections(data).map(([title, body]) => h("section", {}, h("h2", {}, title), h("div", {}, body)))),
    models(data),
  ];
}

/** Which program ran which models: "we ran GPT-6 Sol in Codex CLI and GLM 5.3 in OpenCode". */
function programs(data: Benchmark): string {
  const one = (m: Model) => data.runs.find((r) => r.model === m.id)!;
  const inProgram = data.models.filter((m) => !viaApi(one(m)));
  const names = [...Map.groupBy(inProgram, (m) => program(one(m)))].map(([name, ms]) => {
    // A lab is named as a whole when all of its models ran in the same program.
    const labs = [...Map.groupBy(ms, (m) => m.lab)].map(([lab, some]) => {
      const all = data.models.filter((m) => m.lab === lab).length;
      return some.length === all ? `the ${lab} models` : some.length > 1 ? `${count(some.length)} of the ${count(all)} ${lab} models` : some[0]!.name;
    });
    return `${list(labs)} in ${name}`;
  });
  return [
    `Due to cost concerns, we ran ${list(names)}, all with extensive modifications to make sure the setup is as similar as possible to the OpenRouter setup.`,
    "Each program adds a little text of its own around the prompt.",
    data.runs.some((r) => r.harness === "claude-code-cli") ? BY_HAND.claudeCode : "",
  ].filter(Boolean).join(" ");
}

function sections(data: Benchmark): [title: string, body: Node[]][] {
  const total = data.puzzles.length;
  const tries = count(data.tries);
  const highest = rows(data);
  const top = EFFORTS.at(-1)!;
  const below = highest.filter((r) => r.run.effort !== top);
  const cutShort = stoppedNote(rows(data, "all", "all"));
  const severalLevels = data.models.filter((m) => data.runs.filter((r) => r.model === m.id).length > 1).length;
  const uncounted = sum(data.runs.map((r) => r.tokens.filter((t) => t === null).length));
  const pending = data.models.filter((m) => m.weights === "pending").map((m) => m.name);
  const later = data.models.filter((m) => m.weightsReleased).length;
  const file = (path: string) => h("a", { href: `${REPOSITORY}/blob/HEAD/${path}` }, path);

  return [
    [
      "The task",
      [
        p(gameLink(), ` is a Sokoban-style puzzle game where the rules are blocks inside the level, and pushing those blocks around changes the rules. We convert each level into text and add context about the rules in it. For example, if there is a sink block, we explain exactly how it behaves. This lets the model reason about the level without having to know the game or figure it out by trial and error.`),
        p(`The model has to answer with a single list of moves (up, down, left, right or wait), with a limit of ${whole(MAX_MOVES)}. It has no tools and doesn't get any feedback, so it has to plan everything in one go. Every model gets the same prompts, and ${tries} separate tries at each puzzle.`),
      ],
    ],
    [
      `The ${total} puzzles`,
      [
        p(`These are the ${total} levels we judged to be the hardest in the main campaign, so a score here doesn't tell you how a model would do on the whole game. We don't publish the levels themselves, because they belong to the game. The only exception is `, h("a", { href: "baba-is-you.html#sunken-temple" }, "a picture of one of them"), "."),
        p("Wherever puzzles are sorted by difficulty, we go by how many models solve them."),
      ],
    ],
    [
      "How answers are checked",
      [
        p(`We replay every answer in the real game (${BY_HAND.game}), and it only counts as a win if the game says so. Everything else is a failure, for one of these reasons:`),
        h("ul", {}, (Object.keys(ENDINGS) as Ending[]).filter((e) => e !== "won" && data.runs.some((r) => endings(r)[e])).map((e) => point(ENDINGS[e].name, `${capital(ENDINGS[e].meaning)}.`))),
      ],
    ],
    [
      "Solved and reliability",
      [
        p(`We believe that testing models at pass@1 leads to noisy results, so the main score here is pass@${data.tries}. A puzzle counts as `, strong("solved"), ` if the model wins it at least once in ${tries} tries.`),
        p(strong("Reliability"), ` is the success rate of a model on the puzzles it's capable of solving. A model that wins every try on the puzzles it solved is at 100%, and one that only wins each of them once is at ${Math.round(100 / data.tries)}%.`),
        ...(REPOSITORY ? [p("In the results files, ", strong("pass@1"), " is the share of all attempts that were won.")] : []),
      ],
    ],
    [
      "Effort levels",
      [
        p(`Effort is a setting for how much a model thinks before it answers. The levels are ${list([...EFFORTS])}. Unless we say otherwise, the results are for the highest level we ran.`),
        p(`That's ${top} for every model${below.length ? ` except ${list(below.map((r) => `${r.model.name} (${r.run.effort})`))}` : ""}. We ran ${count(severalLevels)} ${plural(severalLevels, "model")} at more than one level.`),
      ],
    ],
    [
      "Tokens",
      [
        p("We count everything a model writes, including its thinking, and show the average per attempt."),
        p(
          "Some of the counts for GPT models had to be reconstructed. When a run was interrupted and resumed, Codex CLI only reported the last part, so we worked out the rest from the thinking that was sent back in. A small part can still be missing.",
          uncounted ? ` ${word(uncounted)} ${plural(uncounted, "attempt has", "attempts have")} no count at all, so ${plural(uncounted, "it's", "they're")} left out of the averages.` : "",
        ),
      ],
    ],
    [
      "Cost",
      [
        p("We calculate the cost of an attempt from token prices, for the prompt and everything the model writes, so it isn't necessarily what we paid. ", strong("Cost per solve"), " is what all the attempts cost together, including the failed ones, divided by the number of wins."),
        p("Some long answers were cut off and resumed, which sends the earlier thinking to the model again. We don't count that, since it comes from our setup and has nothing to do with the model. We also don't apply discounts for cached input, and some of the prompt lengths are estimated from a similar model."),
        p(`We use the lab's own prices where they're published. For ${list(BY_HAND.providerPrices)} we use the price of the provider that ran the model. There are more details about some of the prices in the notes under the table below.`),
      ],
    ],
    [
      "Open and closed weights",
      [
        p("Anyone can download a model with ", strong("open"), " weights, while a ", strong("closed"), " model can only be used through a service."),
        ...(pending.length ? [p(`${list(pending)} ${plural(pending.length, "is", "are")} marked as `, strong("pending"), `, which means that the weights were announced but there was no public download yet on ${day(data.asOf)}. We count ${plural(pending.length, "it as an open model", "them as open models")}.`)] : []),
        ...(later ? [p(`The graphs use the launch date of each model. For ${count(later)} of the open models the weights only came out later, and the table below has both dates.`)] : []),
      ],
    ],
    [
      "What to keep in mind",
      [
        h(
          "ul",
          {},
          point("Memorized solutions", BY_HAND.memorized),
          point("Different programs", programs(data)),
          point("Few tries", `${word(data.tries)} tries per puzzle is still a small sample, so a difference of one or two puzzles could just be luck.`),
          point("The rules text", BY_HAND.rules),
          cutShort && point("Unfinished attempts", cutShort),
        ),
      ],
    ],
    ...(REPOSITORY
      ? [
          [
            "Where to get the data",
            [
              p("All results are in ", h("a", { href: REPOSITORY }, "the repository"), ". ", file("results/leaderboard.csv"), " has one line for each run, ", file("results/matrix.csv"), " has the outcome of every attempt, and ", file("results/models"), " has every answer in full. ", file("results/SCHEMA.md"), " explains the fields. We don't include the models' thinking."),
              p("The problems we know about are listed in ", file("KNOWN_ISSUES.md"), ". If you own a Linux copy of the game, you can use the tools in the repository to create the same prompts."),
            ],
          ] as [string, Node[]],
        ]
      : []),
  ];
}

/** Links named by their site, or by the page where a model has several from one site. */
function sourceLinks(m: Model): Node {
  const urls = [...new Set(m.sources)].map((s) => new URL(s));
  const links = urls.map((u) => {
    const site = u.host.replace(/^www\./, "");
    const alone = urls.filter((x) => x.host === u.host).length === 1;
    const page = u.pathname.split("/").filter((part) => part && part !== "overview").at(-1)?.replace(/(?<=[a-z])-(?=[a-z])/g, " ") ?? site;
    return h("a", { href: u.href, rel: "noopener", "aria-label": alone ? undefined : `${page}, ${site}` }, alone ? site : page);
  });
  return h("span", { class: "sources" }, links.flatMap((a, i) => (i ? [", ", a] : [a])));
}

/** The table of models needs a window wider than this, in pixels. Below it, each model is a list. */
const LISTED_BELOW = 1220;

function models(data: Benchmark): Node {
  const size = (label: string, get: (m: Model) => number | null, title: string): Column<Model> => ({ label, align: "right", cell: (m) => (get(m) ? params(get(m)!) : "–"), sort: get, title });
  const price = (label: string, kind: "input" | "output"): Column<Model> => ({ label, align: "right", cell: (m) => dollars.format(m.price[kind]), sort: (m) => m.price[kind], title: `Price of ${kind} in US dollars per million tokens` });
  /** The service and, for one that passes prompts on, the host behind it: "OpenRouter (modal/fast)" has both. */
  const service = (m: Model): [name: string, host?: string] => {
    const run = data.runs.find((r) => r.model === m.id)!;
    if (run.provider === m.lab) return [viaApi(run) ? `${m.lab} API` : program(run)];
    const [, name, host] = /^(.*?)(?: \((.*)\))?$/.exec(run.provider)!;
    // A program comes first, like in the other rows: "Z.ai Coding Plan (OpenCode)" is OpenCode, on that plan.
    return viaApi(run) ? [name!, host] : [program(run), name];
  };
  const second = (text: string | null | undefined) => (text ? h("small", { class: "second" }, text) : null);
  const columns: Column<Model>[] = [
    { label: "Model", cell: (m) => h("span", {}, modelCell(m), m.fullName !== m.name && second(m.fullName)), sort: (m) => m.name },
    { label: "Lab", cell: (m) => m.lab, sort: (m) => m.lab },
    { label: "Released", cell: (m) => h("span", {}, day(m.released), m.weightsReleased && second(`weights ${day(m.weightsReleased).replace(`,\u00a0${m.released.slice(0, 4)}`, "")}`)), sort: (m) => m.released },
    { label: "Weights and license", cell: (m) => h("span", { class: "license" }, weightsLabel(m), second(m.license)), sort: weightsLabel },
    { label: "Run through", cell: (m) => h("span", { class: "service" }, service(m)[0], second(service(m)[1])), sort: (m) => service(m).join(" ") },
    { ...size("Parameters", (m) => m.paramsTotalB, "All parameters of the model"), cell: (m) => (m.paramsTotalB ? sizeOf(m) : "–") },
    size("Active", (m) => m.paramsActiveB, "Parameters used for each token"),
    price("Input", "input"),
    price("Output", "output"),
    { label: "Sources", cell: sourceLinks },
  ];
  const notes = [...[...Map.groupBy(data.models.filter((m) => m.paramsNote), (m) => m.paramsNote!)].map(([note, ms]) => ({ who: list(ms.map((m) => m.name)), note })), ...priceNotes(data.models)];
  const board = h("div", { class: "board" }, table({ caption: "Facts about each model", columns, rows: [...data.models].reverse(), stack: LISTED_BELOW }).el);
  folding(board, LISTED_BELOW).show(data.models.length, "models");
  return h(
    "section",
    { class: "model-facts", "aria-labelledby": "model-facts" },
    h("h2", { id: "model-facts" }, "The models"),
    p("Sorted by release date, newest first. “Run through” is the program or service we used, with the host or plan under it. Active parameters are the ones used for each token, and input and output are the prices in US dollars per million tokens. A dash means that the number isn't public."),
    board,
    notes.length
      ? h(
          "details",
          { class: "table-view" },
          h("summary", {}, "Notes on some of the models"),
          h("dl", {}, notes.flatMap(({ who, note }) => [h("dt", {}, who), h("dd", {}, note)])),
        )
      : null,
  );
}
