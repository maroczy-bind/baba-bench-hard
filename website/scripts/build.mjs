/** Bundle the site into dist/: plain files that work on any host, or opened straight from a folder. */
import { build } from "esbuild";
import { cp, mkdir, readdir, readFile, rm, writeFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const at = (...p) => path.join(root, ...p);
const out = process.env.OUT_DIR ? path.resolve(process.env.OUT_DIR) : at("dist");
const pages = JSON.parse(await readFile(at("src/pages/meta.json"), "utf8"));

await rm(out, { recursive: true, force: true });
await mkdir(path.join(out, "assets/fonts"), { recursive: true });
await mkdir(path.join(out, "assets/solutions"), { recursive: true });

await build({
  entryPoints: { app: at("src/main.ts") },
  outdir: path.join(out, "assets"),
  bundle: true,
  minify: true,
  sourcemap: "linked",
  format: "iife",
  target: ["chrome117", "firefox119", "safari17.4"],
  external: ["fonts/*"],
  loader: { ".png": "dataurl" },
  logLevel: "warning",
});

for (const [from, file, name] of [
  ["@fontsource-variable/hanken-grotesk", "hanken-grotesk-latin-wght-normal", "hanken-grotesk"],
  ["@fontsource/londrina-solid", "londrina-solid-latin-900-normal", "londrina-solid"],
]) {
  await cp(at("node_modules", from, "files", `${file}.woff2`), path.join(out, `assets/fonts/${name}.woff2`));
  await cp(at("node_modules", from, "LICENSE"), path.join(out, `assets/fonts/${name}-LICENSE.txt`));
}

// Data ships as scripts, not fetched JSON, so pages also work when opened from disk.
const data = await readFile(at(".generated/benchmark.json"), "utf8");
await writeFile(path.join(out, "assets/data.js"), `globalThis.BENCHMARK=${data};\n`);
for (const file of await readdir(at(".generated/solutions"))) {
  const id = path.basename(file, ".json");
  const body = await readFile(at(".generated/solutions", file), "utf8");
  await writeFile(path.join(out, `assets/solutions/${id}.js`), `(globalThis.SOLUTIONS??={})[${JSON.stringify(id)}]=${body};\n`);
}

// The fonts are asked for before anything else, or the page would be laid out twice. Browsers refuse that for files on disk.
const text = (s) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/"/g, "&quot;");
for (const p of pages) {
  // Only some pages have large scores.
  const fonts = ["hanken-grotesk", ...(["leaderboard", "game", "cases"].includes(p.id) ? ["londrina-solid"] : [])];
  const title = p.id === "leaderboard" ? p.title : `${p.title} | Baba Bench Hard`;
  await writeFile(
    path.join(out, p.file),
    `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>${text(title)}</title>
<meta name="description" content="${text(p.description)}">
<meta property="og:title" content="${text(title)}">
<meta property="og:description" content="${text(p.description)}">
<meta name="theme-color" content="#e9e0c5">
<script>if(location.protocol!="file:")for(const f of ${JSON.stringify(fonts)})document.head.append(Object.assign(document.createElement("link"),{rel:"preload",as:"font",type:"font/woff2",crossOrigin:"",href:"assets/fonts/"+f+".woff2"}))</script>
<link rel="stylesheet" href="assets/app.css">
<script>{let t;try{t=localStorage.getItem("hard50-theme")}catch{}t||=matchMedia("(prefers-color-scheme: dark)").matches?"dark":"light";document.documentElement.dataset.theme=t;if(t=="dark")document.querySelector("[name=theme-color]").content="#12161d"}</script>
</head>
<body data-page="${p.id}">
<noscript><p>${text(p.description)} This site needs JavaScript.</p></noscript>
<script src="assets/data.js"></script>
<script src="assets/app.js"></script>
</body>
</html>
`,
  );
}
console.log(`built ${pages.length} pages into ${out}`);
