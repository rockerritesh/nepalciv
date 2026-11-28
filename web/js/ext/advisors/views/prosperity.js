// Prosperity & Housing advisor: household comforts (gas, flush toilets), firewood, renting and unemployment.
// (The US original showed income vs home values, poverty and rents: Nepal's census has none of those by area.)
import { esc, fin, colorScale, RAMPS } from "../core/util.js";
import { money, pct, int, count3, compact, fmtShort } from "../core/fmt.js";
import { barList, histogram, rampLegend } from "../core/charts.js";
import { createTable } from "../core/table.js";
import { createScatter } from "../core/scatter.js";
import { section, tiles, segmented, lensButton, sourcesHtml, topBy, frameBtn } from "../core/view.js";
import { rowsHighlight } from "../core/data.js";

const METRO_MIN = 50000;
const BIG_METRO = 100000;

export function mount(ctx) {
  const { app, data, el, link } = ctx;
  const n = data.nat;
  const { states, metros, counties } = data.levels;
  // Nepal's census publishes no household income, rent or home value by area, so this advisor reads living
  // standards from the household questions instead: cooking fuel, toilets, tenure (and unemployment).
  const gas = (r) => r.v.lpg, toilet = (r) => r.v.flush_toilet, rent = (r) => r.v.renting;

  el.insertAdjacentHTML("beforeend", tiles([
    { label: "Cook with gas", value: pct(n.lpg, 0), sub: "of households (LPG)" },
    { label: "Flush toilet", value: pct(n.flush_toilet, 0), sub: "of households" },
    { label: "Unemployment", value: pct(n.unemployment), sub: data.vintage },
  ]));

  // --- gas vs flush toilet --------------------------------------------------------------------------------------
  const aBody = section(el, { title: "Kitchen and toilet", note: "Share of households that cook mainly with gas (LPG) against the share with a flush toilet; colour = share renting. Places low on both are the ones being left behind. Drag a rectangle to select places; hover the map to find one here." });
  const aCtl = document.createElement("div");
  aCtl.className = "adv-row";
  aBody.appendChild(aCtl);
  let level = counties ? "counties" : "metros";
  segmented(aCtl, { label: "Places", value: level, options: [...(counties ? [{ value: "counties", label: "Local levels" }] : []), { value: "metros", label: "Cities" }], onChange: (v) => { level = v; drawAfford(); } });
  for (const [id, label] of [["lpg", "Gas lens"], ["flush_toilet", "Flush-toilet lens"]]) {
    const b = lensButton(app, id, label);
    if (b) aCtl.appendChild(b);
  }
  const lv = () => data.levels[level];
  const rentVals = [...(counties?.rows || []), ...metros.rows].map(rent).filter(fin).sort((a, b) => a - b);
  const ratioDomain = [0, Math.max(0.2, rentVals.length ? rentVals[Math.floor(rentVals.length * 0.98)] : 0.5)];
  const ratioColor = colorScale({ type: "seq", domain: ratioDomain, ramp: RAMPS.seq });
  const ratioOf = (r) => rent(r);
  const scatter = createScatter(aBody, {
    height: 310, points: [],
    x: { label: "Cook with gas (LPG)", fmt: (v) => fmtShort("pct", v) },
    y: { label: "Flush toilet", fmt: (v) => fmtShort("pct", v) },
    size: { label: "Population", fmt: count3, max: 14, min: 1.4 },
    refX: fin(n.lpg) ? [{ v: n.lpg, label: `Nepal ${pct(n.lpg, 0)}` }] : [],
    refY: fin(n.flush_toilet) ? [{ v: n.flush_toilet, label: `Nepal ${pct(n.flush_toilet, 0)}` }] : [],
    color: (c) => ratioColor(c), colorLabel: "Renting", colorFmt: (v) => pct(v, 0),
    onHover: (p) => { link.hover(p ? rowsHighlight(lv(), [p.row]) : null); affTable.setHot(p ? p.key : null, false); },
    onClick: (p) => lv().focus(p.row),
    onBrush: (set) => {
      const sel = set ? lv().rows.filter((r) => set.has(r.key)) : [];
      link.base(sel.length ? rowsHighlight(lv(), sel, { dim: true }) : null, { frame: sel.length > 1 });
      affTable.setSelected(set);
      selInfo.innerHTML = sel.length ? `<b>${int(sel.length)}</b> ${esc(lv().label.toLowerCase())} selected · ${count3(sel.reduce((a, r) => a + (r.v.population || 0), 0))} people ${frameBtn()}<button type="button" class="adv-mini" data-clear>Clear</button>` : "";
    },
  });
  aBody.insertAdjacentHTML("beforeend", rampLegend({ ramp: RAMPS.seq, domain: ratioDomain, fmt: (v) => fmtShort("pct", v), label: "Households renting" }));
  const selInfo = document.createElement("div");
  selInfo.className = "adv-brushinfo";
  aBody.appendChild(selInfo);
  const clearSel = () => { scatter.setSelected(null); affTable.setSelected(null); link.base(null); selInfo.innerHTML = ""; };
  selInfo.addEventListener("click", (e) => { if (e.target.closest("[data-clear]")) clearSel(); });
  aBody.insertAdjacentHTML("beforeend", `<h4 class="adv-h4">Household comforts, fewest first</h4>`);
  const affTable = createTable(aBody, {
    caption: "Gas, flush toilets and renting", rank: true, maxHeight: 260, rows: [], search: "Search places",
    columns: [
      { key: "name", label: "Place", align: "l", value: (r) => r.name, html: (r) => `${esc(r.name)} <span class="sub">${esc(r.sub)}</span>` },
      { key: "inc", label: "Gas", value: gas, text: (r) => pct(gas(r), 0), title: "Households cooking mainly with LPG" },
      { key: "home", label: "Toilet", value: toilet, text: (r) => pct(toilet(r), 0), title: "Households with a flush toilet" },
      { key: "ratio", label: "Renting", value: (r) => ratioOf(r), html: (r) => fin(ratioOf(r)) ? `<span class="dot" style="background:${ratioColor(ratioOf(r))}"></span>${pct(ratioOf(r), 0)}` : "–" },
    ],
    sort: { key: "inc", dir: "asc" },
    onHover: (r) => { link.hover(r ? rowsHighlight(lv(), [r]) : null); scatter.setHot(r ? r.key : null); },
    onClick: (r) => lv().focus(r),
  });
  function drawAfford() {
    clearSel();
    const rows = lv().rows.filter((r) => fin(gas(r)) && fin(toilet(r)));
    scatter.update({
      points: rows.map((r) => ({ key: r.key, x: gas(r), y: toilet(r), s: r.v.population, c: ratioOf(r), label: r.name, sub: r.sub, row: r })),
      labels: topBy(rows, (r) => r.v.population, { n: 6 }).map((x) => x.r.key),
    });
    affTable.setRows(rows);
  }
  drawAfford();

  // --- firewood -------------------------------------------------------------------------------------------------
  let povHist = null;
  if (counties) {
    const pBody = section(el, { title: "Cooking with firewood", note: "Local levels by the share of households that cook mainly with firewood: a telling sign of how far gas and the grid reach. Hover a bar to outline those local levels; the table lists them all." });
    const pCtl = document.createElement("div");
    pCtl.className = "adv-row";
    pBody.appendChild(pCtl);
    const lb = lensButton(app, "firewood", "Firewood lens");
    if (lb) pCtl.appendChild(lb);
    const pHost = document.createElement("div");
    pBody.appendChild(pHost);
    const usPov = fin(n.firewood) ? n.firewood : null;
    povHist = histogram(pHost, {
      values: counties.rows.map((r) => ({ key: r.key, v: r.v.firewood, w: r.v.population })), bins: 30, domain: [0, 1], height: 120,
      fmt: (v) => fmtShort("pct", v), unitLabel: "local levels", label: "Histogram of the share of households cooking with firewood",
      colorOf: (_, t) => colorScale({ type: "seq", domain: [0, 1], ramp: RAMPS.heat })(t),
      markers: fin(usPov) ? [{ v: usPov, label: `Nepal ${pct(usPov, 0)}` }] : [],
      onHover: (bin) => link.hover(bin ? rowsHighlight(counties, bin.keys.map((k) => counties.byKey.get(k)), { dim: true }) : null),
    });
    const povTable = createTable(pBody, {
      caption: "Local levels by firewood use", rank: true, maxHeight: 240, rows: counties.rows.filter((r) => fin(r.v.firewood)), search: "Search local levels",
      columns: [
        { key: "name", label: "Local level", align: "l", value: (r) => r.name, html: (r) => `${esc(r.name)} <span class="sub">${esc(r.sub)}</span>` },
        { key: "population", label: "People", value: (r) => r.v.population, text: (r) => count3(r.v.population) },
        { key: "poverty", label: "Firewood", value: (r) => r.v.firewood, text: (r) => pct(r.v.firewood, 0), bar: { max: 1, color: "rgba(232,119,74,.4)" } },
        { key: "income", label: "GDP/person ≈", short: "GDP per person ≈", value: (r) => r.v.gdp_pc, text: (r) => money(r.v.gdp_pc), title: "GDP per person, an estimate (≈)" },
      ],
      sort: { key: "poverty", dir: "desc" },
      onHover: (r) => link.hover(r ? rowsHighlight(counties, [r]) : null),
      onClick: (r) => counties.focus(r),
    });
    ctx.cleanup(() => povTable.destroy());
  }

  // --- renting --------------------------------------------------------------------------------------------------
  const rBody = section(el, { title: "Renting by city", note: `Share of households living in a rented house, for cities of ${compact(METRO_MIN)}+ people. Renting runs high where people move in for work and study.` });
  const rentRows = (list) => list.map((x) => ({ key: x.r.key, label: x.r.name, sub: fin(x.r.v.home_owned) ? `${pct(x.r.v.home_owned, 0)} own` : "", value: x.v, text: pct(x.v, x.v < 0.1 ? 1 : 0), row: x.r }));
  const rOpts = { onHover: (r) => link.hover(r ? rowsHighlight(metros, [r.row]) : null), onClick: (r) => metros.focus(r.row) };
  const hi = topBy(metros.rows, rent, { n: 10, min: METRO_MIN });
  const lo = topBy(metros.rows, rent, { n: 5, min: METRO_MIN, asc: true });
  const rmax = Math.max(...hi.map((x) => x.v));
  rBody.insertAdjacentHTML("beforeend", `<h4 class="adv-h4">Most renters</h4>`);
  barList(rBody, { ...rOpts, rows: rentRows(hi), max: rmax, ariaLabel: "Cities with the most renters" });
  rBody.insertAdjacentHTML("beforeend", `<h4 class="adv-h4">Fewest renters</h4>`);
  barList(rBody, { ...rOpts, rows: rentRows(lo), max: rmax, ariaLabel: "Cities with the fewest renters" });

  // --- unemployment ---------------------------------------------------------------------------------------------
  const uBody = section(el, { title: "Unemployment", note: `Unemployed ÷ economically active population aged 10+ (${esc(data.vintage)}). Cities of ${compact(BIG_METRO)}+ people.` });
  const uHost = document.createElement("div");
  let uLevel = "states";
  segmented(uBody, { label: "Areas", value: uLevel, options: [{ value: "states", label: "Provinces" }, { value: "metros", label: "Large cities" }], onChange: (v) => { uLevel = v; drawU(); } });
  uBody.appendChild(uHost);
  function drawU() {
    uHost.innerHTML = "";
    const lvU = uLevel === "states" ? states : metros;
    const min = uLevel === "states" ? 0 : BIG_METRO;
    // Seven provinces: split them into a higher and a lower half instead of listing all seven twice.
    const cnt = lvU.rows.filter((r) => fin(r.v.unemployment) && (!min || (r.v.population ?? 0) >= min)).length;
    const nHi = cnt <= 10 ? Math.ceil(cnt / 2) : 8, nLo = cnt <= 10 ? cnt - nHi : 8;
    const high = topBy(lvU.rows, (r) => r.v.unemployment, { n: nHi, min });
    const low = topBy(lvU.rows, (r) => r.v.unemployment, { n: nLo, min, asc: true });
    const max = Math.max(...high.map((x) => x.v));
    const mk = (list) => list.map((x) => ({ key: x.r.key, label: x.r.name, sub: uLevel === "metros" ? x.r.sub : "", value: x.v, text: pct(x.v), tone: x.v > n.unemployment * 1.03 ? "bad" : x.v < n.unemployment * 0.97 ? "good" : null, row: x.r }));
    const o = { max, onHover: (r) => link.hover(r ? rowsHighlight(lvU, [r.row]) : null), onClick: (r) => lvU.focus(r.row) };
    uHost.insertAdjacentHTML("beforeend", `<h4 class="adv-h4">Highest</h4>`);
    barList(uHost, { ...o, rows: mk(high) });
    uHost.insertAdjacentHTML("beforeend", `<h4 class="adv-h4">Lowest</h4>`);
    barList(uHost, { ...o, rows: mk(low) });
  }
  drawU();

  el.insertAdjacentHTML("beforeend", sourcesHtml(data, ["np_census2021", "np_gdp"], [
    "Nepal's census publishes no household income, rent or home value by area, so this advisor reads living standards from the household questions: cooking fuel, toilets and tenure.",
    "Cooking fuel, toilets and tenure are shares of households, not of people; a household reports its main fuel only.",
    "A city's figures are its own urban local level's; the local-level charts cover all 753 palikas, rural and urban.",
    "GDP per person below the province is an estimate (≈): provincial GDP by industry, split by each area's share of the province's workers.",
    ...(data.countiesOffMap ? [`${int(data.countiesOffMap)} of the smallest local levels are smaller than one hex, so selecting them outlines nothing on the map.`] : []),
  ]));

  return {
    onMapHover(h) {
      const l = lv();
      const r = h.cell >= 0 ? l.rowAtCell(h.cell) : null;
      scatter.setHot(r ? r.key : null);
      affTable.setHot(r ? r.key : null);
      if (povHist && counties) {
        const c = h.cell >= 0 ? counties.rowAtCell(h.cell) : null;
        povHist.setHot(c ? povHist.binOf(c.v.firewood)?.i ?? null : null);
      }
    },
    onEscape() {
      if (scatter.selected) { clearSel(); return true; }
      return false;
    },
  };
}
