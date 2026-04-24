// esbuild runner for chimera-browser-ext.
//
// Usage:
//   node build.mjs           # one-shot build into dist/
//   node build.mjs --watch   # rebuild on change
//
// Output layout (dist/):
//   manifest.json
//   background.js
//   content.js
//   icons/ (copied from src/icons)
//
// To load the unpacked extension: chrome://extensions → "Load unpacked"
// → select the dist/ directory.

import { build, context } from "esbuild";
import { copyFile, cp, mkdir } from "node:fs/promises";
import { existsSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, resolve } from "node:path";

const __dirname = dirname(fileURLToPath(import.meta.url));
const srcDir = resolve(__dirname, "src");
const distDir = resolve(__dirname, "dist");

const watchMode = process.argv.includes("--watch");

const entryPoints = [
  { in: resolve(srcDir, "background.ts"), out: "background" },
  { in: resolve(srcDir, "content.ts"), out: "content" },
];

const baseConfig = {
  entryPoints,
  bundle: true,
  outdir: distDir,
  target: ["chrome120"],
  format: "esm",
  sourcemap: "linked",
  minify: false,
};

async function copyStatic() {
  await mkdir(distDir, { recursive: true });
  await copyFile(resolve(srcDir, "manifest.json"), resolve(distDir, "manifest.json"));
  const iconsSrc = resolve(srcDir, "..", "icons");
  if (existsSync(iconsSrc)) {
    await cp(iconsSrc, resolve(distDir, "icons"), { recursive: true });
  }
}

await copyStatic();

if (watchMode) {
  const ctx = await context(baseConfig);
  await ctx.watch();
  console.log("chimera-browser-ext: watch mode. dist/ at", distDir);
} else {
  await build(baseConfig);
  console.log("chimera-browser-ext: built into", distDir);
}
