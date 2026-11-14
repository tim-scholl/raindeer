// Builds the app icon and the PWA icons in public/icons/ from the logo's mark
// (docs/design/logo/rAIndeer-logo.svg; ADR-0031), on the dark theme's ground.
// Renders with the Chromium Playwright installs. Run from frontend/: node scripts/build-icons.mjs
import { readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "@playwright/test";

const frontend = join(dirname(fileURLToPath(import.meta.url)), "..");
const source = readFileSync(
  join(frontend, "../docs/design/logo/rAIndeer-logo.svg"),
  "utf8",
);
const out = join(frontend, "public/icons");

// The tokens' dark --background, --foreground and --brand (globals.css).
const GROUND = "#161826";
const STROKE = "#e9e9ed";
const BRAND = "#9284d9";

const paths = [...source.matchAll(/<path d="([^"]+)"/g)].map((m) => m[1]);
const tips = [
  ...source.matchAll(/<circle cx="([\d.]+)" cy="([\d.]+)" r="([\d.]+)"/g),
].map(([, cx, cy, r]) => ({ cx, cy, r }));
if (paths.length !== 7 || tips.length !== 4)
  throw new Error(
    `Unexpected mark: ${paths.length} paths, ${tips.length} dots`,
  );

/**
 * The mark centred on a square ground. `scale` is the mark's share of the side; `weight`
 * thickens the strokes and dots for small sizes, where the file's 4.2 falls under a pixel.
 */
function icon({ rounded, scale, weight = 1 }) {
  // The drawing spans x 24..76 and y 22..88 (dots and strokes included): centre 50, 55.
  const n = (value) => Number(value.toFixed(2));
  const size = n(68 / scale);
  const [x, y] = [n(50 - size / 2), n(55 - size / 2)];
  const box = `${x} ${y} ${size} ${size}`;
  const radius = rounded ? n(size * 0.22) : 0;
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="${box}">
  <title>rAIndeer</title>
  <rect x="${x}" y="${y}" width="${size}" height="${size}" rx="${radius}" fill="${GROUND}"/>
  <g fill="none" stroke="${STROKE}" stroke-width="${n(4.2 * weight)}" stroke-linecap="round" stroke-linejoin="round">
${paths.map((d) => `    <path d="${d}"/>`).join("\n")}
  </g>
  <g fill="${BRAND}">
${tips.map(({ cx, cy, r }) => `    <circle cx="${cx}" cy="${cy}" r="${n(Number(r) * weight)}"/>`).join("\n")}
  </g>
</svg>
`;
}

const files = [
  // The favicon and the app icon: also shown at 16 px, so the strokes are heavier.
  { name: "icon.svg", svg: icon({ rounded: true, scale: 0.78, weight: 1.35 }) },
  {
    name: "icon-192.png",
    size: 192,
    svg: icon({ rounded: true, scale: 0.72 }),
  },
  {
    name: "icon-512.png",
    size: 512,
    svg: icon({ rounded: true, scale: 0.72 }),
  },
  // Maskable: full bleed, the mark inside the 80 % safe circle.
  {
    name: "icon-maskable-512.png",
    size: 512,
    svg: icon({ rounded: false, scale: 0.56 }),
  },
];

const browser = await chromium.launch();
const page = await browser.newPage();
for (const { name, size, svg } of files) {
  if (!size) {
    writeFileSync(join(out, name), svg);
    continue;
  }
  await page.setViewportSize({ width: size, height: size });
  await page.setContent(
    `<style>html,body{margin:0;background:transparent}svg{display:block;width:${size}px;height:${size}px}</style>${svg}`,
  );
  await page.screenshot({ path: join(out, name), omitBackground: true });
}
await browser.close();
console.log(`Wrote ${files.map((f) => f.name).join(", ")} to public/icons/`);
