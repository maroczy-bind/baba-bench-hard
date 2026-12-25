import meta from "../pages/meta.json";
import { GAME } from "../data/outside.ts";
import { benchmark } from "../data/store.ts";
import { gameLink } from "../figures/parts.ts";
import { AUTHOR, REPOSITORY } from "../site.ts";
import { h, s } from "./dom.ts";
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

/** The logos of GitHub and X, on a square of 24. */
const GITHUB =
  "M12 .297c-6.63 0-12 5.373-12 12 0 5.303 3.438 9.8 8.205 11.385.6.113.82-.258.82-.577 0-.285-.01-1.04-.015-2.04-3.338.724-4.042-1.61-4.042-1.61C4.422 18.07 3.633 17.7 3.633 17.7c-1.087-.744.084-.729.084-.729 1.205.084 1.838 1.236 1.838 1.236 1.07 1.835 2.809 1.305 3.495.998.108-.776.417-1.305.76-1.605-2.665-.3-5.466-1.332-5.466-5.93 0-1.31.465-2.38 1.235-3.22-.135-.303-.54-1.523.105-3.176 0 0 1.005-.322 3.3 1.23.96-.267 1.98-.399 3-.405 1.02.006 2.04.138 3 .405 2.28-1.552 3.285-1.23 3.285-1.23.645 1.653.24 2.873.12 3.176.765.84 1.23 1.91 1.23 3.22 0 4.61-2.805 5.625-5.475 5.92.42.36.81 1.096.81 2.22 0 1.606-.015 2.896-.015 3.286 0 .315.21.69.825.57C20.565 22.092 24 17.592 24 12.297c0-6.627-5.373-12-12-12";
const X = "M18.901 1.153h3.68l-8.04 9.19L24 22.846h-7.406l-5.8-7.584-6.638 7.584H.474l8.6-9.83L0 1.154h7.594l5.243 6.932ZM17.61 20.644h2.039L6.486 3.24H4.298Z";
const logoLink = (href: string, name: string, logo: string) =>
  h("a", { class: "logo-link", href, rel: "noopener", title: name, "aria-label": name }, s("svg", { viewBox: "0 0 24 24", "aria-hidden": "true" }, s("path", { d: logo })));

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
    h("header", { class: "site-head" }, h("a", { class: "wordmark", href: "index.html" }, "Baba Bench ", h("b", {}, "Hard")), h("nav", { "aria-label": "Pages" }, meta.map(link)), h("div", { class: "site-tools" }, REPOSITORY && logoLink(REPOSITORY, "The code on GitHub", GITHUB), logoLink(AUTHOR.href, `${AUTHOR.name} on X`, X), themeSwitch())),
    main,
    h(
      "footer",
      { class: "site-foot" },
      h("p", {}, `Results as of ${day(benchmark().asOf)}. `, h("a", { href: "method.html" }, "How the benchmark works")),
      h("p", {}, REPOSITORY && ["The code and results are on ", h("a", { href: REPOSITORY, rel: "noopener" }, "GitHub"), ". "], "Made\u00a0by\u00a0", h("a", { href: AUTHOR.href, rel: "noopener" }, `@${AUTHOR.name}`), "."),
      h("p", {}, gameLink(), ` is a game by ${GAME.author}. This is an independent project that isn't affiliated with it.`),
    ),
  );
}
