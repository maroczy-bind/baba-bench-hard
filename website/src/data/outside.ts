/** Facts on the site that are not in results/. Each names where it comes from. Checked on 2026-12-23. */

/** Baba Is You, by its author. */
export const GAME = { site: "https://hempuli.com/baba/", boardGame: "https://www.kickstarter.com/projects/bitewinggamesnick/baba-is-you-the-board-game", author: "Hempuli", year: 2019 };

/** Where to read or see more about the game. Every one was opened on 2026-12-24. */
export const READING: { title: string; links: { name: string; url: string; about: string }[] }[] = [
  {
    title: "Play it",
    links: [
      { name: "The official site", url: "https://hempuli.com/baba/", about: "Links to all the stores. You can get the game for computers, phones and the Nintendo Switch." },
      { name: "The first version", url: "https://hempuli.itch.io/baba-is-you", about: "It was made in a weekend for the Nordic Game Jam 2017. It's free, but it only runs on Windows." },
    ],
  },
  {
    title: "How the puzzles are made",
    links: [
      { name: "An interview with Hempuli", url: "https://www.gamedeveloper.com/design/designing-i-baba-is-you-i-s-delightfully-innovative-rule-writing-system", about: "On finding a surprising effect first, and then building a level that can only be solved with it. The last answer has spoilers." },
      { name: "Development of Baba Is You", url: "https://www.youtube.com/watch?v=cmYlCRt460U", about: "A talk by Hempuli from 2025 about how the game was made, and what didn't go as planned." },
    ],
  },
  {
    title: "The game and research",
    links: [
      { name: "Planmaking and surprise anticipation", url: "https://www.lesswrong.com/posts/jqb3prwGQjLriq7Lu/exercise-planmaking-surprise-anticipation-and-baba-is-you", about: "An exercise for people in which you write down your whole plan for a level before the first move. That's very close to what we ask of models." },
      { name: "A most profound video game", url: "https://thoughtforms.life/a-most-profound-video-game-a-good-cognitive-aid-for-research-at-the-frontier-of-life-and-mind/", about: "The biologist Michael Levin on how the game helps to think about life and mind, and why it's good preparation for joining the lab." },
      { name: "Baba Is Universal", url: "https://drops.dagstuhl.de/entities/document/10.4230/LIPIcs.FUN.2024.1", about: "The paper with the proof that we mentioned above." },
    ],
  },
];

/** The YouTube videos in the page. */
export const VIDEOS = {
  /** "Baba Is You - release date trailer", on Hempuli's own channel. */
  trailer: "U7MJljsoUSo",
  /** "How Baba Is You Makes Brain Busting Puzzles", by Game Maker's Toolkit. */
  puzzles: "7zLwa4bztWs",
};

/** What the page about the game says about other people's work. */
export const SAID = {
  /** Zachary Abel and Della Hendrickson, FUN 2024: levels of 8 by 17 in a version without the game's limits on the number of objects. The introduction names the Game of Life and the Turing machine. */
  universal: "https://drops.dagstuhl.de/entities/document/10.4230/LIPIcs.FUN.2024.1",
  /** "My aim when designing the levels was that every level would at least try to incorporate some new interaction or feature of the game system." */
  newIdea: "https://www.redbull.com/ca-en/baba-is-you-interview",
};

/**
 * Artificial Analysis Intelligence Index v4.3, each model at max effort, as published in September 2026.
 * The first article calls GPT-6 Sol level with GPT-5.6 Sol. The second puts GPT-6.1 Sol 4 points above GPT-6 Sol and
 * 5 above GPT-5.6 Sol, and its model page gives it 52. Later versions of the index use other tests and other numbers.
 */
export const INDEX = {
  name: "Artificial Analysis Intelligence Index",
  version: "4.3",
  scores: { "GPT-5.6 Sol": 47, "GPT-6 Sol": 48, "GPT-6.1 Sol": 52 } as Record<string, number>,
  /** Output tokens per task of the index, from the first article. */
  tokens: { "GPT-5.6 Sol": 29_000, "GPT-6 Sol": 31_000 } as Record<string, number>,
  sources: [
    { name: "GPT-6 Sol", url: "https://artificialanalysis.ai/articles/gpt-6-sol-and-luna-push-the-cost-efficiency-frontier" },
    { name: "GPT-6.1 Sol", url: "https://artificialanalysis.ai/articles/gpt-6-1-sol-replaces-gpt-6-sol-after-just-7-days-with-near-astra-intelligence" },
  ],
};

/** Second runs of our own that are not in results/, from the notes in data/models.json. */
export const RERUN = {
  /** Three tries per puzzle again. */
  sol: { solved: 8, sameAsBefore: 6 },
  /** One try per puzzle, on Z.ai's own service. */
  glm: { won: 3, attempts: 50 },
};
