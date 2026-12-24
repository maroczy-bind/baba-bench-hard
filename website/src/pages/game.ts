/** What Baba Is You is: two videos, a short version with levels to play, a level from the benchmark, and why we think the game says something about research. */
import { countAxis } from "../charts/axes.ts";
import { GAME, READING, SAID, VIDEOS } from "../data/outside.ts";
import { benchmark, loadSolutions, modelOf } from "../data/store.ts";
import type { Benchmark } from "../data/schema.ts";
import { isOpen, rows, shortestSolution, solversPerPuzzle } from "../datasets/index.ts";
import { figure, parts } from "../figures/figure.ts";
import { keepNames } from "../figures/names.ts";
import { gameLink } from "../figures/parts.ts";
import { picture } from "../game/field.ts";
import levels from "../game/levels.json";
import { playInView, stage, type Stage } from "../game/stage.ts";
import { ID, START } from "../game/sunken-temple.ts";
import { arrow } from "../ui/arrow.ts";
import { h } from "../ui/dom.ts";
import { count, plural, titled } from "../ui/format.ts";
import { video } from "../ui/video.ts";
import { rule, withBlocks } from "../ui/words.ts";

const p = (text: string, attrs: { class?: string } = {}) => h("p", attrs, withBlocks(keepNames(text)));
export function render(): Node[] {
  const data = benchmark();
  const first = stage({ map: levels.break.map, moves: levels.break.answer, label: "A sheep on the left, a flag on the right and a wall between them. The words Wall is stop lie in the open." });
  const others = OTHERS.map(({ id, label }) => stage({ map: levels[id].map, moves: levels[id].answer, label }));
  playInView([first, ...others]);
  return [
    h(
      "header",
      { class: "head" },
      h("h1", {}, "How Baba Is You works, and why we test models on it"),
      h("div", {}, h("p", {}, gameLink(), ` is a puzzle game by ${GAME.author} that came out in ${GAME.year}. You move around on a grid and push blocks, a bit like in Sokoban. What makes it special is that the rules of the game are blocks in the level as well, so you can push them around and change how the game works.`)),
    ),
    ...parts(() => watch(), () => short(first, others), () => exercise(data), () => lengths(data), () => oneAnswer(data), () => research(), () => asTest(data), () => reading()),
  ];
}

function watch(): Node {
  const one = (id: string, title: string, about: string) => h("article", {}, video(id, title), h("h3", {}, title), p(about));
  return h(
    "section",
    { id: "watch" },
    h("h2", {}, "Watch these first"),
    p("The proper way to understand this game is to see it being played, or even better, to play it yourself. We can't explain how complex it gets in just a few words, so we strongly recommend that you watch these two videos before you read on.", { class: "lead" }),
    h(
      "div",
      { class: "videos" },
      one(VIDEOS.trailer, "The release trailer", "It only takes a minute, and it shows a lot of rules being changed."),
      one(VIDEOS.puzzles, "How Baba Is You Makes Brain Busting Puzzles", "In 16 minutes, Game Maker's Toolkit explains really well how the puzzles are made and why they're so good. It gives away the solutions to some of the levels, in case you want to solve all of them yourself."),
    ),
  );
}

/** The basic idea, in levels the reader can play. */
function short(first: Stage, others: Stage[]): Node {
  return h(
    "section",
    { id: "short" },
    h("h2", {}, "TL;DR"),
    p("This is the basic idea. It's a good start, but it's not enough to understand how complex the game gets.", { class: "lead" }),
    rulesAreWords(first),
    h("div", { class: "trio" }, OTHERS.map(({ title, text }, i) => h("article", {}, others[i]!.el, h("h3", {}, title), p(text)))),
    p("This is about as simple as the game gets. It has more than 200 levels and a lot more words, and almost every word can be explained in one sentence. The game is hard because you have to figure out combinations of these simple rules that aren't obvious, and they can lead to very interesting and new effects. You won't see that in four small levels, so please do watch the videos or play the game if you want to know what the models have to deal with.", { class: "after" }),
    h("p", { class: "after" }, "Other people have taken the rules a lot further. Players have built Conway's Game of Life and a Turing machine inside the game, and ", h("a", { href: SAID.universal, rel: "noopener" }, "two researchers proved"), " that levels of only 8 by 17 squares could run any computation if the game didn't limit the number of objects in them. In a version without that limit, it's impossible to write a program that can look at any level and tell you if it can be solved."),
  );
}

function rulesAreWords(board: Stage): Node {
  return h(
    "div",
    { class: "beside" },
    h(
      "div",
      {},
      h("h3", {}, "The rules are words in the level"),
      p("The simplest rules are three words in a line, read from left to right or from top to bottom. This level has three of them:"),
      h(
        "ul",
        { class: "rules" },
        h("li", {}, rule("baba is you"), h("span", {}, "You control Baba, the sheep.")),
        h("li", {}, rule("wall is stop"), h("span", {}, "You can't walk through walls.")),
        h("li", {}, rule("flag is win"), h("span", {}, "You win when you get to the same square as the flag.")),
      ),
      p("The flag is behind a wall and there's no way around it. But nothing stops you from pushing [Wall] out of its line. Then the rule is gone, and you can walk right through."),
      p("Words light up while they're part of a rule. You can push them without any rule, even several things in a row, as long as there's no wall or edge of the level behind them. Walls, rocks and flags do nothing until a rule says so, and you can just walk over them."),
      h("p", { class: "hint keys" }, "You can play this level and the three below. Click on one and use the arrow keys. Z takes back a move, and R starts over."),
      h("p", { class: "hint pads" }, "You can play this level and the three below with the arrow buttons."),
    ),
    board.el,
  );
}

const OTHERS = [
  { id: "make", title: "You can make a rule", text: "The flag does nothing here, because no rule says what it's for. If you push [Win] to the end of [Flag is], you win by getting to the flag.", label: "A sheep, a flag, the words Flag is, and the word Win somewhere else." },
  { id: "become", title: "You can be something else", text: "There's no way past this wall, because its rule is stuck in the corner. But if you push [Rock] into the place of [Baba], you're the rock, and the rock is already on the other side.", label: "A sheep on the left of a wall, a rock and a flag on the right. The word Rock lies under the word Baba of the rule Baba is you." },
  { id: "turn", title: "You can turn one thing into another", text: "There's no flag in this level at the start. [Rock is flag] turns the rock into one, and it stays a flag even if you break the rule afterwards.", label: "A sheep and a rock, the words Rock is, the word Flag below them, and the rule Flag is win." },
] as const;

/** A level from the benchmark, for the reader to think about. */
function exercise(data: Benchmark): Node {
  const index = data.puzzles.findIndex((x) => x.id === ID);
  const models = rows(data);
  return h(
    "section",
    { id: "sunken-temple" },
    h("div", {}, h("h2", {}, "Now try a real one: Sunken Temple"), p(`This picture shows how one of the ${data.puzzles.length} levels in the benchmark starts. We leave solving it as an exercise for the reader.`)),
    h(
      "figure",
      {},
      picture(START, "The starting position of Sunken Temple. Baba is on the left, above the rule Baba is you. A rock lies in the only opening to the rooms on the right, with a jellyfish right behind it. In the top right corner lie the words Crab and Flag side by side, the rules Flag is defeat and Jelly is push from top to bottom, and between these two the words Is and Win. Rock is push lies in the room below. The flag is in a small room at the bottom, with a crab in its entrance. Wall is stop lies in the bottom left corner."),
      h("figcaption", {}, `The level is by ${GAME.author}. The drawings and the small levels above are our own.`),
    ),
    h(
      "div",
      {},
      h(
        "ul",
        { class: "rules" },
        h("li", {}, rule("rock is push"), h("span", {}, "You can push the rock.")),
        h("li", {}, rule("jelly is push"), h("span", {}, "You can push the jellyfish.")),
        h("li", {}, rule("flag is defeat"), h("span", {}, "You're destroyed if you touch the flag.")),
      ),
      p("You already know the other two rules. None of the rules says anything about the crab, or about how to win."),
      p(`A model gets a level as text and has to answer with the complete list of moves, without trying any of them. ${solversPerPuzzle(data, models)[index]} of our ${models.length} models solved this one in at least one of their ${count(data.tries)} attempts, and the shortest solution that any model found is ${shortestSolution(data, index)} moves long.`),
      p("If you want to check your own solution, it's the second extra level of The Lake in the game."),
    ),
  );
}

/** The shortest winning answer to each puzzle, shortest first. */
const shortest = (data: Benchmark) => data.puzzles.map(({ name, id }, i) => ({ name, id, index: i, moves: shortestSolution(data, i)! })).sort((a, b) => a.moves - b.moves);

function lengths(data: Benchmark): Node {
  const list = shortest(data);
  const models = rows(data);
  const solvers = solversPerPuzzle(data, models);
  const small = Object.values(levels).map((x) => x.answer.length);
  const own = "var(--stuck)";
  return figure({
    id: "game-lengths",
    title: "Length of the solutions",
    lead: `The solutions to the small levels above are ${Math.min(...small)} to ${Math.max(...small)} moves long. The benchmark uses the ${data.puzzles.length} levels of the game that we judged to be the hardest, and the shortest solutions that any model found for them are between ${list[0]!.moves} and ${list.at(-1)!.moves} moves long.`,
    data: () => ({
      label: `The ${data.puzzles.length} levels of the benchmark`,
      axis: countAxis(300, 50, "Moves in the shortest known solution"),
      legend: [
        { name: "Sunken Temple", fill: "solid", color: own },
        { name: "The other levels", fill: "solid", color: "var(--accent)" },
      ],
      columns: list.map((x) => {
        const color = x.id === ID ? own : "var(--accent)";
        return {
          id: x.id,
          color,
          segments: [{ name: "Moves", value: x.moves, fill: "solid" as const, color }],
          tip: { title: titled(x.name), rows: [["Shortest solution", `${x.moves} moves`], ["Solved by", `${solvers[x.index]} of ${models.length} models`]] as [string, string][] },
        };
      }),
    }),
    table: () => ({
      caption: "Shortest known solutions",
      unit: "puzzles",
      rows: list,
      columns: [
        { label: "Puzzle", cell: (x) => titled(x.name), sort: (x) => x.name },
        { label: "Moves", align: "right", cell: (x) => String(x.moves), sort: (x) => x.moves },
        { label: `Solved by, of ${models.length} models`, align: "right", cell: (x) => String(solvers[x.index]), sort: (x) => solvers[x.index]! },
      ],
    }),
  }).el;
}

/** The longest of the shortest answers, move by move. */
function oneAnswer(data: Benchmark): Node {
  const { name, id, index, moves } = shortest(data).at(-1)!;
  const slots = Array.from({ length: data.tries }, (_, t) => index * data.tries + t);
  const run = data.runs.find((r) => slots.some((i) => r.moves[i] === moves))!;
  const attempt = slots.findIndex((i) => run.moves[i] === moves);
  const wall = h("div", { class: "arrows", role: "img", "aria-label": `${moves} moves, drawn as arrows.` });
  // Empty places keep the room for the arrows until they are there.
  wall.append(...Array.from({ length: moves }, () => h("i", { class: "place" })));
  const el = h("figure", { class: "one-answer" }, h("figcaption", {}, keepNames(`This is the whole answer of ${modelOf(run).name} to one of these levels, called “${titled(name)}”. It has ${moves} moves, and no model has solved the level in fewer.`)), h("div", { class: "board" }, wall));
  whenNear(el, () =>
    loadSolutions(id).then(
      (all) => wall.replaceChildren(...[...(all[run.slug]?.[attempt] ?? "")].map(arrow)),
      () => (el.hidden = true),
    ),
  );
  return el;
}

function research(): Node {
  return h(
    "section",
    { id: "research" },
    h("h2", {}, "Why we think it's similar to doing research"),
    h(
      "div",
      { class: "two-texts" },
      h(
        "div",
        {},
        p("When you find an interesting effect in a level, you still have to make something out of it. You can perhaps use it to gain a capability, like getting to a word that you couldn't reach before, and then you can use that word to gain the next one. Solving a level means developing one or several capabilities like this, each one building on the last, until you get to the final goal."),
        p("Doing research is very similar in a way. You come up with a new hypothesis, and then you have to make it work. If it works, you can do something that you couldn't do before. Usually you need to chain several of these and develop them further before you get what you wanted in the first place."),
      ),
      h(
        "div",
        {},
        p("In both cases it's hard to know which new capabilities are interesting and which one to pursue, and you have to plan far enough ahead to use them. In the game you can push a word into a corner and only find out a hundred moves later that you still needed it. In research you also often find out late that an early decision was wrong."),
        p("Obviously this is abstract, but empirically it has been a very good proxy for us. Anecdotally, a lot of very skilled researchers in this field like the game because they say it's similar to what they do, though of course that's only about how it feels to humans."),
      ),
    ),
  );
}

function asTest(data: Benchmark): Node {
  const total = data.puzzles.length;
  const list = rows(data);
  const perfect = list.filter((r) => r.metrics.solved === total).length;
  const open = list.find((r) => isOpen(r.model))!;
  return h(
    "section",
    { id: "as-a-test" },
    h("h2", {}, "Why it's a good test for models"),
    h(
      "div",
      { class: "two-texts" },
      h("p", {}, `The model gets the whole level and an explanation of how every word in it works, so it doesn't need to know the game. It answers with a list of moves, and we replay them in the real game to see if the level was won, so nobody has to judge how good an answer is. ${GAME.author} `, h("a", { href: SAID.newIdea, rel: "noopener" }, "tried to give every level"), " some new interaction or feature, so you can't count on the trick from one level to help with the next."),
      h("p", {}, "The model also can't try anything out. It has to keep track of all the blocks and rules through the whole solution, and one wrong move early on can ruin the rest. Real research is different here, since you can run experiments and learn from them while you work. We left that out because we wanted to test the planning separately. ", h("a", { href: "method.html" }, "How we run the benchmark")),
    ),
    h("p", { class: "after" }, keepNames(`The results are also very far apart. By now ${count(perfect)} ${plural(perfect, "model solves", "models solve")} all ${total} levels, while the best open-weights model, ${open.model.name}, solves ${open.metrics.solved}. `), h("a", { href: "index.html" }, "See all the results")),
  );
}

function reading(): Node {
  return h(
    "section",
    { id: "more" },
    h("h2", {}, "More about the game"),
    h("div", { class: "reading" }, READING.map(({ title, links }) => h("div", {}, h("h3", {}, title), h("ul", {}, links.map((l) => h("li", {}, h("a", { href: l.url, rel: "noopener" }, l.name), h("span", {}, l.about))))))),
  );
}

/** Run something once, shortly before an element comes into view. */
function whenNear(el: Element, act: () => void): void {
  const seen = new IntersectionObserver(
    (entries) => {
      if (!entries.some((e) => e.isIntersecting)) return;
      seen.disconnect();
      act();
    },
    { rootMargin: "400px" },
  );
  seen.observe(el);
}
