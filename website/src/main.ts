import "./theme/tokens.css";
import "./theme/base.css";
import "./theme/art.css";
import "./theme/figures.css";
import "./theme/board.css";
import "./theme/content.css";
import "./theme/page-open.css";
import "./theme/page-compare.css";
import "./theme/page-method.css";
import "./theme/page-game.css";
import { shell } from "./ui/shell.ts";
import * as cases from "./pages/cases.ts";
import * as compare from "./pages/compare.ts";
import * as effort from "./pages/effort.ts";
import * as game from "./pages/game.ts";
import * as leaderboard from "./pages/leaderboard.ts";
import * as method from "./pages/method.ts";
import * as open from "./pages/open.ts";

/** Each page returns its content; the shell adds header and footer. */
const pages: Record<string, { render(): Node[] }> = { leaderboard, game, cases, open, effort, compare, method };

const id = document.body.dataset.page ?? "leaderboard";
const page = pages[id];
if (!page) throw new Error(`No page called ${id}`);
shell(id, ...page.render());
