import meta from "../pages/meta.json";
import { GAME } from "../data/outside.ts";
import { benchmark } from "../data/store.ts";
import { gameLink } from "../figures/parts.ts";
import { h } from "./dom.ts";
import { day } from "./format.ts";

const THEME_KEY = "hard50-theme";

/** Light or dark: follows the system until the reader picks one. The page's head sets the theme before the first paint. */
function themeSwitch(): HTMLElement {
  const root = document.documentElement;
  const system = matchMedia("(prefers-color-scheme: dark)");
  let picked = false;
  try {
    picked = localStorage.getItem(THEME_KEY) !== null;
  } catch {
    // Storage can be unavailable; a choice then lasts for this page only.
  }
  const btn = h("button", { type: "button", class: "theme-switch" });
  const show = (dark: boolean) => {
    root.dataset.theme = dark ? "dark" : "light";
    // Phones color the edge of their own window with this.
    document.querySelector("[name=theme-color]")?.setAttribute("content", getComputedStyle(root).getPropertyValue("--surface").trim());
    btn.textContent = dark ? "Light mode" : "Dark mode";
  };
  btn.addEventListener("click", () => {
    show(root.dataset.theme !== "dark");
    picked = true;
    try {
      localStorage.setItem(THEME_KEY, root.dataset.theme!);
    } catch {
      // See above.
    }
  });
  system.addEventListener("change", () => picked || show(system.matches));
  show(root.dataset.theme === "dark");
  return btn;
}

/** Wrap a page in the site's header and footer. */
export function shell(pageId: string, ...content: Node[]): void {
  const link = (p: (typeof meta)[number]) => h("a", { href: p.file, "aria-current": p.id === pageId ? "page" : undefined }, p.nav);
  const main = h("main", { id: "main", tabindex: -1 }, content);
  // Moves the focus without touching the address, which holds the page's settings.
  const skip = (e: Event) => {
    e.preventDefault();
    main.focus();
  };
  document.body.replaceChildren(
    h("a", { class: "skip", href: "#main", onclick: skip }, "Skip to content"),
    h("header", { class: "site-head" }, h("a", { class: "wordmark", href: "index.html" }, "Baba Bench ", h("b", {}, "Hard")), h("nav", { "aria-label": "Pages" }, meta.map(link)), themeSwitch()),
    main,
    h(
      "footer",
      { class: "site-foot" },
      h("p", {}, `Results as of ${day(benchmark().asOf)}. `, h("a", { href: "method.html" }, "How the benchmark works")),
      h("p", {}, gameLink(), ` is a game by ${GAME.author}. This is an independent project that isn't affiliated with it.`),
    ),
  );
}
