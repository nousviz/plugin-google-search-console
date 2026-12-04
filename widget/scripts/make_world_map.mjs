#!/usr/bin/env node
/**
 * make_world_map.mjs — writes widget/world_map.ts, the country outlines the
 * Overview's map draws ("Where your clicks come from", v0.15.0).
 *
 * Run it only when the outlines or the names need to change:
 *
 *     cd widget && npm install && node scripts/make_world_map.mjs
 *
 * and commit the regenerated world_map.ts with the rebuilt widget/dist.
 *
 * Where the shapes come from: Natural Earth (public domain), as packaged by
 * `world-atlas` (ISC). The 1:110m countries are projected (Natural Earth
 * projection, Antarctica left out), rounded to a 1000-unit-wide grid and
 * written as SVG paths, so the widget draws them with no geometry library
 * and fetches nothing at run time.
 *
 * Countries the 1:110m set leaves out because they are too small to see
 * (Malta, Singapore, Hong Kong and so on) are taken from the 1:50m set, or the
 * 1:10m set when even that leaves them out (Gibraltar), and
 * written as one point each, which the widget draws as a dot.
 *
 * Keys are ISO 3166-1 alpha-3, upper case: Search Console reports countries
 * by the same code (lower case; the server upper-cases it).
 */

import { readFileSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import { geoNaturalEarth1, geoPath } from "d3-geo";
import { feature } from "topojson-client";

const require = createRequire(import.meta.url);
const iso = require("i18n-iso-countries");

const HERE = dirname(fileURLToPath(import.meta.url));
const WIDTH = 1000;
// A ring smaller than this (in square grid units) is an island nobody can
// see at this size; it is dropped unless it is all a country has.
const SMALLEST_RING = 1.5;

// The names shown, where the ISO list's own wording is not what people say.
const NAME_OVERRIDES = {
  BOL: "Bolivia", BRN: "Brunei", COD: "DR Congo", COG: "Congo", CPV: "Cape Verde", FLK: "Falkland Islands",
  FSM: "Micronesia", GBR: "United Kingdom", IRN: "Iran", KOR: "South Korea", LAO: "Laos", MDA: "Moldova",
  PRK: "North Korea", PSE: "Palestine", RUS: "Russia", SYR: "Syria", TUR: "Türkiye", TWN: "Taiwan",
  TZA: "Tanzania", USA: "United States", VAT: "Vatican City", VEN: "Venezuela", VGB: "British Virgin Islands",
  VIR: "US Virgin Islands", VNM: "Vietnam", XKK: "Kosovo",
};

// Natural Earth gives these no ISO number. Kosovo has a code Search Console
// uses; the other two are drawn as land without one.
const BY_NAME = { Kosovo: "XKK" };

function load(file) {
  const topo = JSON.parse(readFileSync(require.resolve(`world-atlas/${file}`), "utf8"));
  return feature(topo, topo.objects.countries).features;
}

function codeOf(f) {
  if (f.id !== undefined && f.id !== null) {
    const code = iso.numericToAlpha3(String(f.id).padStart(3, "0"));
    if (code) return code;
  }
  return BY_NAME[f.properties?.name] ?? null;
}

/** d3's absolute path ("M1,2L3,4Z…") as rounded, relative, shorter SVG. */
function compact(d) {
  const rings = [];
  for (const part of d.split("M").filter(Boolean)) {
    const points = [];
    for (const pair of part.replace(/Z/g, "").split("L")) {
      const [x, y] = pair.split(",").map(Number);
      const p = [Math.round(x), Math.round(y)];
      const last = points[points.length - 1];
      if (!last || last[0] !== p[0] || last[1] !== p[1]) points.push(p);
    }
    if (points.length > 1) {
      const [a, b] = [points[0], points[points.length - 1]];
      if (a[0] === b[0] && a[1] === b[1]) points.pop();
    }
    if (points.length < 3) continue;
    let area = 0;
    points.forEach((p, i) => {
      const q = points[(i + 1) % points.length];
      area += p[0] * q[1] - q[0] * p[1];
    });
    rings.push({ points, area: Math.abs(area) / 2 });
  }
  if (!rings.length) return "";
  const biggest = Math.max(...rings.map((r) => r.area));
  return rings
    .filter((r) => r.area >= SMALLEST_RING || r.area === biggest)
    .map(({ points }) => {
      let out = `M${points[0][0]},${points[0][1]}l`;
      const steps = [];
      for (let i = 1; i < points.length; i++) {
        steps.push(`${points[i][0] - points[i - 1][0]},${points[i][1] - points[i - 1][1]}`);
      }
      return `${out}${steps.join(" ")}z`;
    })
    .join("");
}

const coarse = load("countries-110m.json").filter((f) => codeOf(f) !== "ATA");
const fine = [...load("countries-50m.json"), ...load("countries-10m.json")];

const projection = geoNaturalEarth1().fitWidth(WIDTH, { type: "FeatureCollection", features: coarse });
const path = geoPath(projection);
const [[, top], [, bottom]] = path.bounds({ type: "FeatureCollection", features: coarse });
projection.translate([projection.translate()[0], projection.translate()[1] - top]);
const HEIGHT = Math.ceil(bottom - top);

const shapes = {};
const land = [];
for (const f of coarse) {
  const d = compact(path(f) ?? "");
  if (!d) continue;
  const code = codeOf(f);
  if (!code) land.push(d);
  else shapes[code] = (shapes[code] ?? "") + d;
}

const dots = {};
for (const f of fine) {
  const code = codeOf(f);
  if (!code || code === "ATA" || shapes[code] || dots[code]) continue;
  const [x, y] = path.centroid(f);
  if (Number.isFinite(x) && Number.isFinite(y) && y >= 0 && y <= HEIGHT) dots[code] = [Math.round(x), Math.round(y)];
}

const names = {};
const aliases = iso.getNames("en", { select: "alias" });
for (const [alpha2, name] of Object.entries(aliases)) {
  const code = iso.alpha2ToAlpha3(alpha2);
  if (code) names[code] = name;
}
Object.assign(names, NAME_OVERRIDES);

const sorted = (o) => Object.fromEntries(Object.keys(o).sort().map((k) => [k, o[k]]));
const lines = [
  "// Generated by scripts/make_world_map.mjs. Do not edit by hand: change the",
  "// script and run it again. Outlines: Natural Earth 1:110m (public domain) via",
  "// world-atlas, Natural Earth projection, Antarctica left out. Keys are ISO",
  "// 3166-1 alpha-3, upper case.",
  "",
  `export const MAP_W = ${WIDTH};`,
  `export const MAP_H = ${HEIGHT};`,
  "",
  "/** One SVG path per country large enough to draw. */",
  `export const SHAPES: Record<string, string> = ${JSON.stringify(sorted(shapes))};`,
  "",
  "/** Countries too small to draw at this size, as one point each. */",
  `export const DOTS: Record<string, [number, number]> = ${JSON.stringify(sorted(dots))};`,
  "",
  "/** Land with no ISO code of its own, drawn but never shaded. */",
  `export const LAND = ${JSON.stringify(land.join(""))};`,
  "",
  "/** English names by code. */",
  `export const NAMES: Record<string, string> = ${JSON.stringify(sorted(names))};`,
  "",
];
const target = join(HERE, "..", "world_map.ts");
writeFileSync(target, lines.join("\n"));
console.log(
  `world_map.ts: ${Object.keys(shapes).length} shapes, ${Object.keys(dots).length} dots, ` +
  `${Object.keys(names).length} names, ${WIDTH}x${HEIGHT}, ${(lines.join("\n").length / 1024).toFixed(1)} KB`,
);
