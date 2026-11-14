/**
 * WCAG 2.1 contrast over the design tokens (ADR-0031): the tokens' values are read from
 * `globals.css`, where each colour token is `light-dark(<light>, <dark>)`, a hex value, or
 * `var(--other)`. A translucent token (a glow's stop, a floating ground; ADR-0032) writes its
 * sides in the rgb notation with an alpha: three channels, a slash, the opacity.
 */

export type Rgb = readonly [number, number, number];
export type Scheme = "light" | "dark";
export type TokenValues = Record<string, string>;

export function parseHex(hex: string): Rgb {
  const digits = hex.replace(/^#/, "");
  const full =
    digits.length === 3
      ? [...digits].map((digit) => digit + digit).join("")
      : digits;
  if (!/^[0-9a-f]{6}$/i.test(full)) throw new Error(`Not a hex colour: ${hex}`);
  return [0, 2, 4].map((i) =>
    parseInt(full.slice(i, i + 2), 16),
  ) as unknown as Rgb;
}

function luminance([r, g, b]: Rgb): number {
  const [lr, lg, lb] = [r, g, b].map((channel) => {
    const c = channel / 255;
    return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * lr + 0.7152 * lg + 0.0722 * lb;
}

export function contrast(a: Rgb, b: Rgb): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}

/** `top` at `alpha` over `base`, as Tailwind's `bg-x/10` paints it on an opaque ground. */
export function over(top: Rgb, alpha: number, base: Rgb): Rgb {
  return top.map((channel, i) =>
    Math.round(channel * alpha + base[i] * (1 - alpha)),
  ) as unknown as Rgb;
}

/**
 * The custom properties declared in the CSS block whose selector list starts with `selector`
 * (`:root`), in source order.
 */
export function declarations(css: string, selector: string): TokenValues {
  const escaped = selector.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const start = new RegExp(`(^|\\n)${escaped}[\\s,][^{]*\\{`).exec(css);
  if (!start) throw new Error(`No block for ${selector}`);
  const open = start.index + start[0].length;
  const body = css.slice(open, css.indexOf("}", open));
  const values: TokenValues = {};
  for (const match of body.matchAll(/(--[\w-]+)\s*:\s*([^;]+);/g))
    values[match[1]] = match[2].replace(/\s+/g, " ").trim();
  return values;
}

/** A token's colour in `scheme`, following `var()` references and picking `light-dark()`'s side. */
export function resolve(
  tokens: TokenValues,
  name: string,
  scheme: Scheme,
): Rgb {
  const value = tokens[name];
  if (value === undefined) throw new Error(`No token ${name}`);
  const reference = /^var\((--[\w-]+)\)$/.exec(value);
  if (reference) return resolve(tokens, reference[1], scheme);
  const pair = /^light-dark\(\s*([^,]+?)\s*,\s*([^)]+?)\s*\)$/.exec(value);
  if (pair) {
    const side = pair[scheme === "light" ? 1 : 2];
    const inner = /^var\((--[\w-]+)\)$/.exec(side);
    return inner ? resolve(tokens, inner[1], scheme) : parseHex(side);
  }
  return parseHex(value);
}

export type Translucent = { colour: Rgb; alpha: number };

/** A translucent token's colour and opacity in `scheme`: both sides in rgb with an alpha. */
export function resolveTranslucent(
  tokens: TokenValues,
  name: string,
  scheme: Scheme,
): Translucent {
  const value = tokens[name];
  if (value === undefined) throw new Error(`No token ${name}`);
  const sides = [
    ...value.matchAll(/rgb\(\s*(\d+) (\d+) (\d+) \/ ([\d.]+)\s*\)/g),
  ];
  if (!/^light-dark\(/.test(value) || sides.length !== 2)
    throw new Error(`Not a translucent token: ${name}`);
  const [, r, g, b, alpha] = sides[scheme === "light" ? 0 : 1];
  return { colour: [Number(r), Number(g), Number(b)], alpha: Number(alpha) };
}
