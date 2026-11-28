// The advisors' data model: three "levels" (states, metros, counties) of rows with typed fields, plus the links
// between rows and the hex map (row → highlight, cell → row). Built once from app.data (counties.json optional).
//
//   level = {id, label, noun, rows: [row], fields: [field], field(key), value(row, key),
//            highlight(rows, opts) → app.state.highlight, rowAtCell(cell) → row | null, focus(row), byKey: Map}
//   row   = {key, name, sub, level, ref, v: {fieldKey: value}}
//   field = {key, label, format, unit, higher_is, source, description, lens?, group, derived?}
import { fin, ratio } from "./util.js";
import { frameBox } from "./frame.js";

const COUNTY_LENS = {
  density: "density", income: "income", home_value: "home", poverty: "poverty", median_age: "age", foreign_born: "foreign_born",
  bachelors: "bachelors", broadband: "broadband", commute: "commute", homeownership: "homeownership", uninsured: "uninsured",
  forest: "forest", developed: "developed",
  // county lenses: Religion Census, CDC PLACES wellbeing (id amenities), FEMA disasters, ACS veterans
  faith: "faith", faith_tradition: "faith_tradition", amenities: "amenities", disasters: "disasters", veterans_pct: "veterans",
  // Nepal's census columns (counties.json = local levels) and their lenses in lenses.json
  growth: "growth", sex_ratio: "sex_ratio", abroad: "abroad", abroad_gulf: "abroad_gulf", absent_study: "abroad_study", born_elsewhere: "born_elsewhere",
  gdp_pc: "gdp_pc", motorcycle: "motorcycle", fridge: "fridge", renting: "renting", literacy: "literacy", internet: "broadband",
  computer: "computer", lpg: "lpg", firewood: "firewood", electricity: "electricity", piped_water: "piped_water", flush_toilet: "flush_toilet",
  crop: "farmland",
};
// Nepal's own census profile of each city and province (cities.json / states.json), as fields of those levels:
// [field key, source key in the file, label, format, unit, group, higher_is, description]. Keys follow the
// local-level columns where the measure is the same (bachelors = degrees, abroad = absentee_rate), so the three
// levels line up in the Explorer; the area's own figure wins over a roll-up of its local levels.
const PROFILE = [
  ["median_age", "median_age", "Median age", "years", "years", "People", "neutral", "Median age of residents (interpolated within five-year age groups)."],
  ["sex_ratio", "sex_ratio", "Men per 100 women", "float", "men per 100 women", "People", "neutral", "Resident males per 100 females."],
  ["households", "households", "Households", "int", "households", "People", "neutral", "Households counted on census day."],
  ["household_size", "household_size", "Household size", "float", "people per household", "People", "neutral", "Residents ÷ households."],
  ["abroad", "absentee_rate", "People abroad", "pct", "absentees per resident", "Migration", "neutral", "Household members living abroad on census day ÷ residents."],
  ["absentees", "absentees", "Absentees", "int", "people", "Migration", "neutral", "Household members living abroad on census day."],
  ["absent_households", "absent_households", "Households with someone abroad", "pct", "share of households", "Migration", "neutral", "Households with at least one member living abroad."],
  ["abroad_gulf", "absent_gulf", "Abroad in the Gulf", "pct", "share of absentees", "Migration", "neutral", "Share of absentees in the Gulf countries and the rest of the Middle East."],
  ["absent_india", "absent_india", "Abroad in India", "pct", "share of absentees", "Migration", "neutral", "Share of absentees in India."],
  ["absent_study", "absent_study", "Abroad to study", "pct", "share of absentees", "Migration", "neutral", "Share of absentees who went abroad to study."],
  ["born_elsewhere", "born_elsewhere", "Born in another district", "pct", "share of residents", "Migration", "neutral", "Residents born in another district of Nepal."],
  ["foreign_born", "foreign_born", "Born abroad", "pct", "share of residents", "Migration", "neutral", "Residents born in another country."],
  ["literacy", "literacy", "Literacy", "pct", "share of people 5+", "Knowledge", "good", "Can read and write, people aged 5 and over."],
  ["bachelors", "degrees", "Degrees", "pct", "share of adults 25+", "Knowledge", "good", "Bachelor's degree or higher, adults 25 and over."],
  ["internet", "internet", "Internet", "pct", "share of households", "Knowledge", "good", "Households with an internet connection."],
  ["computer", "computer", "Computer", "pct", "share of households", "Knowledge", "good", "Households with a computer or laptop."],
  ["lpg", "lpg", "Cooks with gas", "pct", "share of households", "Daily life", "good", "Main cooking fuel LPG."],
  ["firewood", "firewood", "Cooks with firewood", "pct", "share of households", "Daily life", "neutral", "Main cooking fuel firewood."],
  ["electricity", "electricity", "Electric light", "pct", "share of households", "Daily life", "good", "Main source of light: grid electricity."],
  ["piped_water", "piped_water", "Piped water", "pct", "share of households", "Daily life", "good", "Tap or piped drinking water."],
  ["flush_toilet", "flush_toilet", "Flush toilet", "pct", "share of households", "Daily life", "good", "Households with a flush toilet."],
  ["no_toilet", "no_toilet", "No toilet", "pct", "share of households", "Daily life", "bad", "Households without a toilet."],
  ["motorcycle", "motorcycle", "Motorcycle", "pct", "share of households", "Prosperity", "good", "Households with a motorcycle or scooter."],
  ["car", "car", "Car", "pct", "share of households", "Prosperity", "good", "Households with a car, jeep or van."],
  ["fridge", "fridge", "Refrigerator", "pct", "share of households", "Prosperity", "good", "Households with a refrigerator."],
  ["home_owned", "home_owned", "Owns their home", "pct", "share of households", "Prosperity", "neutral", "Households living in a house they own."],
  ["renting", "renting", "Renting", "pct", "share of households", "Prosperity", "neutral", "Households living in a rented house."],
];
// County measures we can roll up to states and metros as population-weighted means.
const ROLLUP = ["density", "poverty", "median_age", "foreign_born", "bachelors", "broadband", "commute", "homeownership", "uninsured", "faith", "amenities"];
// Rolled-up means that only approximate the area's true value (a median, a mean of rates or of an index).
const APPROX = new Set(["median_age", "commute", "faith", "amenities"]);
// County counts summed to states and metros, with their share recomputed from the implied denominators
// (count ÷ share = the county's base population), so the area's share is exact, not a mean of county shares.
const SUMS = [["veterans", "veterans_pct"], ["armed_forces", "armed_forces_pct"]];
const LAND_KEYS = ["forest", "crop", "pasture", "grass", "shrub", "wetland", "developed"];
export const LAND_LABEL = {
  forest: "Forest", crop: "Cropland", pasture: "Pasture", grass: "Grassland & meadow", shrub: "Shrubland", wetland: "Wetland", developed: "Built-up",
};
export const LAND_COLOR = {
  forest: "#3f7a3a", crop: "#d2c457", pasture: "#93b852", grass: "#b9b06a", shrub: "#c9a874", wetland: "#4f9a86", developed: "#9a8f9e",
};
export { LAND_KEYS };

export function buildData(app) {
  const { cities = [], states = [], nation = {}, counties, resources, sources = [] } = app.data;
  const w = app.w;
  const grid = w.grid;
  const owner = w.raw.owner;
  const countyOf = w.raw.county || [];
  const n = grid.size;

  // --- cell indexes ---------------------------------------------------------------------------------------------
  const stateCells = new Map();
  const countyCells = new Map();
  for (let i = 0; i < n; i++) {
    const o = owner[i];
    if (!(o >= 0)) continue;
    if (!stateCells.has(o)) stateCells.set(o, []);
    stateCells.get(o).push(i);
    const c = countyOf[i];
    if (c >= 0) {
      if (!countyCells.has(c)) countyCells.set(c, []);
      countyCells.get(c).push(i);
    }
  }
  // cell → metro: footprints, smaller metros first so a bigger metro's majority wins; then every city's own cell.
  const cellMetro = new Map();
  for (let k = cities.length - 1; k >= 0; k--) for (const cell of cities[k].footprint || []) cellMetro.set(cell, cities[k]);
  for (const c of cities) if (c.cell != null) cellMetro.set(c.cell, c);

  const srcTitle = new Map(sources.map((s) => [s.id, s]));
  const nat = nation.nation || {};
  const vintage = nation.vintage || "Census 2021";
  const countyVintage = counties?.vintage || "Census 2021";
  const yrs = (nat.growth_years || []).join("–");

  // --- fields ---------------------------------------------------------------------------------------------------
  const F = (key, label, format, o = {}) => ({ key, label, format, unit: o.unit || null, higher_is: o.higher_is || "neutral", source: o.source || "", description: o.description || "", lens: o.lens || null, group: o.group || "Economy", derived: !!o.derived });
  const gdpEst = "Nepal publishes GDP only for the nation and its 7 provinces; below that it is an estimate (≈): each province's GDP in each industry, split by the area's share of the province's workers in that industry (Census 2021).";
  const econFields = (src, est = false) => [
    F("population", "Population", "int", { unit: "people", source: src, group: "People", description: `Residents on census day (${vintage}).`, lens: "density" }),
    F("growth", "Growth", "signed", { unit: "population change", higher_is: "neutral", source: "np_census2011", group: "People", lens: "growth", description: `Population change ${yrs} between the censuses of 2011 and 2021 (2011 re-tabulated on today's local levels).` }),
    F("gdp", est ? "GDP ≈" : "GDP", "money", { unit: est ? "Rs per year (estimate)" : "Rs per year", source: "np_gdp", description: `${nation.gdp_vintage || "NSO provincial accounts"}: GDP in current rupees.${est ? ` ${gdpEst}` : ""}` }),
    F("gdp_pc", est ? "GDP per person ≈" : "GDP per person", "usd", { unit: est ? "Rs per resident (estimate)" : "Rs per resident", higher_is: "good", source: "np_gdp", lens: est ? "gdp_pc" : null, description: `GDP ÷ residents (GDP of ${nat.gdp_year || "the latest year"} ÷ the ${nation.year || 2021} census population).${est ? ` ${gdpEst}` : ""}` }),
    F("median_income", "Income", "usd", { unit: "median household income", higher_is: "good", source: src, group: "Prosperity", description: `Median household income (${vintage}).`, lens: "income" }),
    F("median_rent", "Rent", "usd", { unit: "median gross rent / month", source: src, group: "Prosperity", description: `Median gross rent per month (${vintage}).` }),
    F("home_value", "Home value", "usd", { unit: "median home value", source: src, group: "Prosperity", description: `Median value of owner-occupied homes (${vintage}).`, lens: "home" }),
    F("affordability", "Home value ÷ income", "ratio", { unit: "years of income", higher_is: "bad", group: "Prosperity", description: "Median home value ÷ median household income: how many years of income a typical home costs.", derived: true }),
    F("rent_burden", "Rent ÷ income", "pct", { unit: "median rent × 12 ÷ median income", higher_is: "bad", source: src, group: "Prosperity", description: "Median rent × 12 ÷ median household income (a ratio of medians, not the share of renters who are burdened)." }),
    F("unemployment", "Unemployment", "pct", { unit: "unemployed ÷ economically active", higher_is: "bad", source: src, group: "Prosperity", description: `Unemployed ÷ economically active population aged 10+ (${vintage}).` }),
    F("employed", "Employed", "int", { unit: "employed residents", source: src, description: `Employed residents, where they live (${vintage}).` }),
    ...(nation.yields || []).filter((y) => y.unit !== "usd").map((y) => F(`y_${y.key}`, `${y.label} workers`, "int", { unit: "workers", source: src, group: "Yields", description: y.description })),
  ];
  // The census profile fields a level's own rows carry (cities.json / states.json); empty columns are left out.
  const profileFields = (list) => PROFILE.filter(([, from]) => list.some((o) => o?.[from] != null))
    .map(([key, , label, format, unit, group, higher_is, description]) => F(key, label, format, { unit, group, higher_is, source: "np_census2021", lens: COUNTY_LENS[key] || null, description: `${description.replace(/\.$/, "")} (${vintage}).` }));
  const profileValues = (o) => {
    const out = {};
    for (const [key, from] of PROFILE) if (o?.[from] != null) out[key] = o[from];
    return out;
  };
  // exclude: keys the level already has from its own rows (their own figure beats a roll-up).
  const rollupFields = (exclude = new Set()) => counties ? [...ROLLUP.map((k) => {
    const f = counties.fields.find((x) => x.key === k);
    if (!f || exclude.has(k)) return null;
    const approx = APPROX.has(k);
    return F(k, f.label + (approx ? " ≈" : ""), f.format, {
      unit: f.unit, higher_is: f.higher_is, source: f.source || "acs_5yr", group: groupOf(k), lens: COUNTY_LENS[k],
      description: k === "density" ? `Residents ÷ land area, summed over its local levels (${countyVintage}).`
        : `${f.description} Rolled up from local levels as a population-weighted mean${approx ? " (an approximation: not the area's own figure)" : ""} (${countyVintage}).`,
      derived: true,
    });
  }), ...SUMS.flatMap(([n, p]) => {
    const fn = counties.fields.find((x) => x.key === n), fp = counties.fields.find((x) => x.key === p);
    if (!fn || !fp) return [];
    return [
      F(n, fn.label, fn.format, { unit: fn.unit, source: fn.source, group: groupOf(n), description: `${fn.description} Summed over its local levels (${countyVintage}).`, derived: true }),
      F(p, fp.label, fp.format, { unit: fp.unit, source: fp.source, group: groupOf(p), lens: COUNTY_LENS[p], description: `${fp.description} Summed counts over its local levels ÷ their summed base populations (${countyVintage}).`, derived: true }),
    ];
  })].filter(Boolean) : [];

  // --- roll-ups from counties -------------------------------------------------------------------------------------
  const roll = { states: new Map(), metros: new Map() };
  const cRows = [];
  if (counties) {
    const col = Object.fromEntries(counties.columns.map((k, j) => [k, j]));
    counties.rows.forEach((r, i) => cRows.push({ r, i }));
    const add = (map, key, r) => {
      if (key == null) return;
      let a = map.get(key);
      if (!a) map.set(key, (a = { pop: 0, land: 0, s: {}, wt: {}, n: {}, d: {}, dn: {}, dp: {}, zp: {} }));
      const pop = r[col.population];
      if (fin(pop)) a.pop += pop;
      if (fin(r[col.land_km2])) a.land += r[col.land_km2];
      for (const k of ROLLUP) {
        if (k === "density") continue;
        const v = r[col[k]];
        if (fin(v) && fin(pop) && pop > 0) {
          a.s[k] = (a.s[k] || 0) + v * pop;
          a.wt[k] = (a.wt[k] || 0) + pop;
        }
      }
      for (const [n, p] of SUMS) {
        if (col[n] == null) continue;
        const c = r[col[n]], s = col[p] != null ? r[col[p]] : null;
        if (!fin(c)) continue;
        a.n[n] = (a.n[n] || 0) + c;
        // A county with a zero count (share 0) has no implied base: it is estimated from its population at the
        // base-to-population ratio of the other counties (if every county is zero the share stays null, not 0).
        if (fin(s) && s > 0) {
          a.d[n] = (a.d[n] || 0) + c / s;
          a.dn[n] = (a.dn[n] || 0) + c;
          if (fin(pop)) a.dp[n] = (a.dp[n] || 0) + pop;
        } else if (c === 0 && fin(pop)) a.zp[n] = (a.zp[n] || 0) + pop;
      }
    };
    for (const { r } of cRows) {
      add(roll.states, r[col.state], r);
      add(roll.metros, r[col.cbsa], r);
    }
  }
  const rolled = (map, key) => {
    const a = map.get(key);
    const out = {};
    if (!a) return out;
    out.density = a.land > 0 ? a.pop / a.land : null;
    out.land_km2 = a.land || null;
    for (const k of ROLLUP) if (k !== "density") out[k] = a.wt[k] ? a.s[k] / a.wt[k] : null;
    for (const [n, p] of SUMS) {
      out[n] = a.n[n] ?? null;
      const zeroBase = a.zp[n] && a.dp[n] ? (a.zp[n] * a.d[n]) / a.dp[n] : 0;
      out[p] = a.d[n] > 0 ? a.dn[n] / (a.d[n] + zeroBase) : null;
    }
    return out;
  };

  const econValues = (o) => ({
    population: o.population ?? null,
    growth: o.growth ?? null,
    gdp: o.gdp ?? o.yields?.gold ?? null,
    gdp_pc: ratio(o.gdp ?? o.yields?.gold, o.population),
    median_income: o.median_income ?? null,
    median_rent: o.median_rent ?? null,
    home_value: o.home_value ?? null,
    affordability: ratio(o.home_value, o.median_income),
    rent_burden: o.rent_burden ?? null,
    unemployment: o.unemployment ?? null,
    employed: o.employed ?? null,
    ...Object.fromEntries((nation.yields || []).filter((y) => y.unit !== "usd").map((y) => [`y_${y.key}`, o.yields?.[y.key] ?? null])),
  });

  // --- resources by place ---------------------------------------------------------------------------------------
  const items = resources?.items || [];
  const typeById = new Map((resources?.types || []).map((t) => [t.id, t]));
  const mwByMetro = new Map();
  items.forEach((it) => {
    if (typeById.get(it.type)?.unit !== "MW" || !fin(it.value) || !it.cbsa) return;
    mwByMetro.set(it.cbsa, (mwByMetro.get(it.cbsa) || 0) + it.value);
  });

  // --- states ---------------------------------------------------------------------------------------------------
  const stateRows = (Array.isArray(states) ? states : []).map((s, idx) => ({
    key: s.abbr, name: s.name, sub: s.abbr, level: "states", ref: idx,
    v: {
      name: s.name, abbr: s.abbr, ...econValues(s), ...rolled(roll.states, s.abbr), ...profileValues(s),
      ...Object.fromEntries(LAND_KEYS.map((k) => [`land_${k}`, s.land?.[k] ?? null])),
      energy_mw: s.energy ? s.energy.total : null,
    },
  }));
  const landFields = LAND_KEYS.map((k) => F(`land_${k}`, LAND_LABEL[k], "pct", { unit: "share of land", source: "worldcover", group: "Land", description: `Share of the land in ${LAND_LABEL[k].toLowerCase()} (ESA WorldCover 2021, mean over the area's hexes).`, lens: k === "forest" ? "forest" : k === "developed" ? "developed" : k === "crop" ? "farmland" : null }));
  const energyField = F("energy_mw", "Mapped power", "mw", { unit: "MW of mapped sites", source: resources?.types?.find((t) => t.unit === "MW")?.source || "", group: "Energy", description: "Capacity of the power sites mapped as resources (each type above its size threshold): not the total generating capacity." });
  const stateProfile = profileFields(Array.isArray(states) ? states : []);
  const states_ = makeLevel({
    id: "states", label: "Provinces", noun: "province",
    rows: stateRows,
    fields: [F("name", "Province", "text", { group: "Name" }), ...econFields("np_census2021"), ...stateProfile, ...rollupFields(new Set(stateProfile.map((f) => f.key))), F("land_km2", "Land area", "km2", { unit: "km²", source: "np_boundaries", group: "Land", derived: true, description: "Sum of its local levels' boundary areas." }), ...landFields, energyField],
    highlight: (rows) => ({ states: new Set(rows.map((r) => r.ref)) }),
    rowAtCell: (cell, byKey) => (owner[cell] >= 0 ? stateRows[owner[cell]] || null : null),
    focus: (row) => app.selectState(row.ref, { fly: true }),
    cellsOf: (row) => stateCells.get(row.ref) || [],
  });

  // --- metros ---------------------------------------------------------------------------------------------------
  const metroRows = cities.map((c) => ({
    key: c.id, name: c.name, sub: c.district || (c.states || []).join("–"), level: "metros", ref: c,
    v: {
      name: c.name, states: (c.states || []).join("–"), district: c.district ?? null, kind: c.kind_label || (c.metro === false ? "Micro" : "Metro"),
      ...econValues(c), ...rolled(roll.metros, c.id), ...profileValues(c), energy_mw: resources ? mwByMetro.get(c.id) ?? 0 : null,
    },
  }));
  const metroByCity = new Map(metroRows.map((r) => [r.ref, r]));
  const metroProfile = profileFields(cities);
  const metros = makeLevel({
    id: "metros", label: "Cities", noun: "city",
    rows: metroRows,
    fields: [F("name", "City", "text", { group: "Name" }), F("states", "Province", "text", { group: "Name" }), F("district", "District", "text", { group: "Name" }), F("kind", "Type", "text", { group: "Name", description: "Metropolitan city, sub-metropolitan city or municipality: Nepal's 293 urban local levels." }), ...econFields("np_census2021", true), ...metroProfile, ...rollupFields(new Set(metroProfile.map((f) => f.key))), F("land_km2", "Land area", "km2", { unit: "km²", source: "np_boundaries", group: "Land", derived: true, description: "Area of the city's local-level boundary." }), energyField],
    highlight: (rows, o = {}) => {
      const cells = new Set();
      for (const r of rows) for (const c of r.ref.footprint || [r.ref.cell]) cells.add(c);
      return { cells, cities: rows.length <= (o.ringMax ?? 30) ? new Set(rows.map((r) => r.key)) : undefined };
    },
    rowAtCell: (cell) => { const c = cellMetro.get(cell); return c ? metroByCity.get(c) : null; },
    focus: (row) => app.selectCity(row.ref, { fly: true }),
    cellsOf: (row) => row.ref.footprint || [row.ref.cell],
  });

  // --- counties ---------------------------------------------------------------------------------------------------
  let counties_ = null;
  if (counties) {
    const cols = counties.columns;
    const cityName = new Map(cities.map((c) => [c.id, c.name]));
    // counties.json carries the faith_tradition category id; tables and filters read better with its name.
    const tradName = new Map((app.lensById?.get("faith_tradition")?.categories || []).map((c) => [c.id, c.name]));
    const countyRows = cRows.map(({ r, i }) => {
      const v = {};
      cols.forEach((k, j) => (v[k] = r[j]));
      v.metro = v.cbsa ? cityName.get(v.cbsa) || null : null;
      if (v.faith_tradition != null) v.faith_tradition = tradName.get(v.faith_tradition) || v.faith_tradition;
      return { key: v.geoid, name: shortCounty(v.name), full: v.name, sub: v.district || v.state, level: "counties", ref: i, v };
    });
    // counties.json rows follow world.json counties; map by geoid anyway in case they ever diverge.
    const worldIdx = new Map((w.raw.counties || []).map((c, k) => [c.geoid, k]));
    for (const row of countyRows) row.ref = worldIdx.get(row.key) ?? row.ref;
    const rowByWorld = new Map(countyRows.map((r) => [r.ref, r]));
    // Counties smaller than a hex own no cell: counties.json `cell` (the hex nearest the county's centre) stands in.
    const cellsOfRow = (r) => countyCells.get(r.ref) || (Number.isInteger(r.v.cell) ? [r.v.cell] : []);
    const fields = counties.fields.filter((f) => f.key !== "cbsa" && f.key !== "geoid" && f.key !== "cell").map((f) => ({
      ...F(f.key, f.key === "name" ? "Local level" : f.label, f.format, { unit: f.unit, higher_is: f.higher_is, source: f.source, description: f.description, lens: COUNTY_LENS[f.key], group: groupOf(f.key) }),
    }));
    fields.splice(2, 0, F("metro", "City", "text", { group: "Name", description: "The city on the map that this local level is (urban local levels only)." }));
    counties_ = makeLevel({
      id: "counties", label: "Local levels", noun: "local level",
      rows: countyRows, fields,
      highlight: (rows) => {
        const cells = new Set();
        for (const r of rows) for (const c of cellsOfRow(r)) cells.add(c);
        return { cells };
      },
      rowAtCell: (cell) => (countyOf[cell] >= 0 ? rowByWorld.get(countyOf[cell]) || null : null),
      focus: (row) => {
        let cells = cellsOfRow(row);
        // A local level smaller than a hex owns no cell: frame its city instead, or open its province.
        if (!cells.length && row.v.cbsa) cells = cities.find((c) => c.id === row.v.cbsa)?.footprint || [];
        if (!cells.length) return app.selectState(row.v.state, { fly: true });
        let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
        for (const c of cells) {
          const x = grid.cx(c), y = grid.cy(c);
          x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y);
        }
        const R = grid.R * 6;
        frameBox(app, { x0: x0 - R, y0: y0 - R, x1: x1 + R, y1: y1 + R }, { pad: 24, maxScale: 2.4 });
      },
      cellsOf: (row) => cellsOfRow(row),
    });
  }

  const countiesOffMap = counties_ ? counties_.rows.filter((r) => !counties_.cellsOf(r).length).length : 0; // no hex, not even a stand-in
  return {
    app, nation, nat, vintage, countyVintage, countiesOffMap,
    levels: { states: states_, metros, counties: counties_ },
    stateCells, countyCells, cellMetro, metroByCity,
    items, typeById,
    source: (id) => srcTitle.get(id) || null,
  };
}

/** "Los Angeles County" → "Los Angeles Co.", "Orleans Parish" → "Orleans Par." (tables and chart labels). */
export function shortCounty(name) {
  return String(name || "").replace(/ County$/, " Co.").replace(/ Parish$/, " Par.");
}

function groupOf(k) {
  if (["population", "density", "median_age", "growth", "households", "sex_ratio"].includes(k)) return "People";
  if (["foreign_born", "abroad", "absentees", "abroad_gulf", "absent_study", "born_elsewhere"].includes(k)) return "Migration";
  if (["income", "home_value", "poverty", "homeownership", "uninsured", "gdp_pc", "motorcycle", "fridge", "renting"].includes(k)) return "Prosperity";
  if (["bachelors", "broadband", "literacy", "internet", "computer"].includes(k)) return "Knowledge";
  if (["commute", "lpg", "firewood", "electricity", "piped_water", "flush_toilet"].includes(k)) return "Daily life";
  if (["forest", "crop", "pasture", "developed", "land_km2"].includes(k)) return "Land";
  if (["name", "state", "metro", "district", "kind"].includes(k)) return "Name";
  if (["faith", "faith_tradition"].includes(k)) return "Faith";
  if (["amenities", "mhlth", "loneliness"].includes(k)) return "Wellbeing";
  if (["disasters"].includes(k)) return "Hazards";
  if (["veterans", "veterans_pct", "armed_forces", "armed_forces_pct"].includes(k)) return "Military";
  return "Other";
}

function makeLevel(def) {
  // A column with no value in any row (US-only measures such as median income, rent or home value, which Nepal's
  // census does not publish) is left out rather than shown as a column of dashes.
  def.fields = def.fields.filter((f) => f.key === "name" || def.rows.some((r) => r.v[f.key] != null && r.v[f.key] !== ""));
  const fieldByKey = new Map(def.fields.map((f) => [f.key, f]));
  const byKey = new Map(def.rows.map((r) => [r.key, r]));
  return {
    ...def,
    byKey,
    field: (k) => fieldByKey.get(k) || null,
    value: (row, k) => row.v[k] ?? null,
    numericFields: () => def.fields.filter((f) => f.format !== "text"),
    /** Add fields after the fact (optional files that load on demand); a key already present is skipped. */
    addFields(list) {
      for (const f of list) {
        if (fieldByKey.has(f.key)) continue;
        def.fields.push(f);
        fieldByKey.set(f.key, f);
      }
    },
  };
}

// --- fields from files that load on demand ------------------------------------------------------------------------
// extendData(data, names) loads the named files (military, districts, citizens) through app.loadData and adds their
// columns to the levels once per data model. Missing files (null) add nothing. Returns the loaded files by name.
const F4 = (key, label, format, o = {}) => ({ key, label, format, unit: o.unit || null, higher_is: o.higher_is || "neutral", source: o.source || "", description: o.description || "", lens: o.lens || null, group: o.group || "Other", derived: !!o.derived });

export async function extendData(data, names) {
  const app = data.app;
  const files = Object.fromEntries(await Promise.all(names.map(async (n) => [n, await app.loadData(n).catch(() => null)])));
  data.extended ??= new Set();
  for (const n of names) {
    if (data.extended.has(n) || !files[n]) continue;
    data.extended.add(n);
    try {
      if (n === "military") extendMilitary(data, files[n]);
      if (n === "districts") extendDistricts(data, files[n]);
      if (n === "citizens") extendCitizens(data, files[n]);
    } catch (err) {
      console.error(`advisors: could not add the ${n} columns`, err);
    }
  }
  return files;
}

function extendMilitary(data, mil) {
  const { states, metros } = data.levels;
  const v = mil.vintage || {};
  const instBy = (k) => {
    const m = new Map();
    for (const it of mil.installations || []) if (it[k]) m.set(it[k], (m.get(it[k]) || 0) + 1);
    return m;
  };
  const byState = instBy("state"), byMetro = instBy("cbsa");
  const src = { personnel: "dmdc_personnel", spending: "oldcc_spending" };
  states.addFields([
    F4("mil_active", "Active-duty troops", "int", { unit: "people, by duty state", source: src.personnel, group: "Military", description: `Active-duty personnel of all services incl. Coast Guard, by duty state (${v.personnel || "DMDC"}). Excludes most deployed and temporary-duty personnel.` }),
    F4("mil_guard_reserve", "Guard & Reserve", "int", { unit: "people", source: src.personnel, group: "Military", description: `National Guard and Reserve members by state (${v.personnel || "DMDC"}).` }),
    F4("mil_civilian", "DoD civilians", "int", { unit: "people", source: src.personnel, group: "Military", description: `Civilian Defense Department employees by duty state (${v.personnel || "DMDC"}).` }),
    F4("def_spending", "Defense spending", "money", { unit: "$ per year", source: src.spending, group: "Military", description: `Defense contracts, grants and payroll in the state (${v.spending || "OLDCC"}). Contracts follow the place of performance, not where bases are.` }),
    F4("def_per_resident", "Defense $ per resident", "usd", { unit: "$ per resident", source: src.spending, group: "Military", description: `Defense spending ÷ residents, as published by OLDCC (${v.spending || "OLDCC"}).` }),
    F4("def_pct_gdp", "Defense share of GDP", "pct", { unit: "of state GDP", source: src.spending, group: "Military", description: `Defense spending ÷ state GDP, as published by OLDCC (${v.spending || "OLDCC"}).` }),
    F4("installations", "Installations", "int", { unit: "MIRTA sites", source: "mirta", group: "Military", description: `Active, semi-active and caretaker DoD installations in the state (${v.installations || "MIRTA"}), by the state MIRTA files them under. Sizes are not comparable: a site can be an office or a training range.` }),
  ]);
  for (const r of states.rows) {
    const s = mil.states?.[r.key];
    const p = s?.personnel, sp = s?.spending;
    Object.assign(r.v, {
      mil_active: p?.active?.total ?? null, mil_guard_reserve: p?.guard_reserve?.total ?? null, mil_civilian: p?.civilian?.total ?? null,
      def_spending: sp?.total ?? null, def_per_resident: sp?.per_resident ?? null, def_pct_gdp: sp?.pct_gdp ?? null,
      installations: s ? byState.get(r.key) || 0 : null,
    });
  }
  metros.addFields([
    F4("encampment", "Garrison", "text", { source: "mirta", group: "Military", description: `Fortress or garrison when the metro passes the Encampment rule; blank otherwise. ${mil.rules?.encampment || mil.rule || ""}` }),
    F4("installations", "Installations", "int", { unit: "MIRTA sites", source: "mirta", group: "Military", description: `DoD installations (MIRTA) whose point lies in the metro's member counties (${v.installations || "MIRTA"}). Sizes are not comparable.` }),
  ]);
  for (const r of metros.rows) {
    const c = mil.cities?.[r.key];
    r.v.encampment = c ? (c.tier === "fortress" ? "Fortress" : "Garrison") + (c.naval ? " (naval)" : "") : null;
    r.v.installations = byMetro.get(r.key) || 0;
  }
}

function extendDistricts(data, d) {
  const { metros, counties } = data.levels;
  const cat = new Map((d.catalog || []).map((c) => [c.id, c]));
  const vint = d.vintage || "BLS QCEW";
  const lb = (x) => (x?.lower_bound ? " (at least)" : "");
  metros.addFields([
    F4("city_type", "City type", "text", { source: "bls_qcew", group: "Districts", description: `The city's badge: named after its strongest district, by its speciality when one is at least 3× the national share of jobs (${vint}). Blank: no district passes (a diversified economy).` }),
    F4("districts", "Districts", "text", { source: "bls_qcew", group: "Districts", description: `Industry districts the metro qualifies for, strongest first. ${d.rule?.text || ""}` }),
    F4("n_districts", "Number of districts", "int", { source: "bls_qcew", group: "Districts", description: "How many districts pass the rule (up to 5)." }),
    F4("qcew_jobs", "Jobs (QCEW)", "int", { unit: "covered jobs, where the employer is", source: "bls_qcew", group: "Districts", description: `Annual average covered jobs, all ownerships, summed over member counties (${vint}). Counted where the employer is, unlike the ACS figures (where people live).` }),
    F4("qcew_pay", "Average pay (QCEW)", "usd", { unit: "$ per job per year", source: "bls_qcew", group: "Districts", description: `Average annual pay per covered job (${vint}).` }),
    F4("top_industry", "Most specialised industry", "text", { source: "bls_qcew", group: "Districts", description: "The detailed industry (of those this project fetches) with the highest location quotient and at least 1,000 jobs." }),
    F4("top_lq", "Its location quotient", "lq", { unit: "× the national share of jobs", source: "bls_qcew", group: "Districts", description: "Location quotient of the most specialised industry: its share of the metro's jobs ÷ its share of US jobs. A lower bound where BLS withheld some counties." }),
  ]);
  for (const r of metros.rows) {
    const c = d.cities?.[r.key];
    const top = c?.top?.[0];
    Object.assign(r.v, {
      city_type: c?.badge?.label ?? null,
      districts: c ? (c.districts || []).map((x) => cat.get(x.id)?.name || x.id).join(", ") || null : null,
      n_districts: c ? (c.districts || []).length : null,
      qcew_jobs: c?.emp ?? null, qcew_pay: c?.avg_pay ?? null,
      top_industry: top ? `${d.industries?.[top.naics]?.title || top.naics}${lb(top)}` : null,
      top_lq: top?.lq ?? null,
    });
  }
  if (counties && d.counties) {
    counties.addFields([
      F4("districts", "Districts", "text", { source: "bls_qcew", group: "Districts", description: `Industry districts the county qualifies for, strongest first (${vint}). ${d.rule?.county_note || ""}` }),
      F4("qcew_jobs", "Jobs (QCEW)", "int", { unit: "covered jobs, where the employer is", source: "bls_qcew", group: "Districts", description: `Annual average covered jobs, all ownerships (${vint}).` }),
    ]);
    for (const r of counties.rows) {
      const c = d.counties[r.key];
      r.v.districts = c ? (c.districts || []).map((x) => cat.get(x[0])?.name || x[0]).join(", ") || null : null;
      r.v.qcew_jobs = c?.emp ?? null;
    }
  }
}

// Citizens: a few telling shares of each citizens.json row (the City View draws the whole mix as person icons). The
// keys are usaciv's; the labels come from the file's groups (Nepal: ISCO occupation groups, census age bands,
// SEE / +2 schooling, birthplace by district). Categories the file marks unused, and rows it leaves empty (commute:
// not in Nepal's census), add no column.
const CZ = [
  ["workforce", "executive"], ["workforce", "engineer"], ["workforce", "healer"],
  ["workforce", "service"], ["workforce", "farmer"], ["workforce", "builder"],
  ["workforce", "maker"],
  ["age", "child"], ["age", "young"], ["age", "elder"],
  ["commute", "drove_alone"], ["commute", "transit"], ["commute", "walk"], ["commute", "home"],
  ["education", "graduate"],
  ["nativity", "born_in_state"], ["nativity", "foreign_born"],
];
const CZ_UNIT = { workforce: "share of workers", age: "share of residents", commute: "share of workers", education: "share of adults 25+", nativity: "share of residents" };
function extendCitizens(data, cz) {
  const { metros } = data.levels;
  const vint = cz.vintage || "Census 2021";
  const label = new Map(Object.entries(cz.groups || {}).flatMap(([row, list]) => (list || []).map((g) => [`${row}.${g.key}`, g.label])));
  const rowDesc = cz.rows || {};
  const grp = { workforce: "Citizens: work", age: "Citizens: age", commute: "Citizens: commute", education: "Citizens: education", nativity: "Citizens: origin" };
  const cities = Object.values(cz.cities || {});
  const used = ([row, key]) => {
    const l = label.get(`${row}.${key}`);
    return !!l && !/^\(not used/i.test(l) && cities.some((c) => c?.[row]?.shares?.[key] > 0);
  };
  const colLabel = (row, key) => {
    const l = label.get(`${row}.${key}`);
    return row === "nativity" ? `Born in ${l.charAt(0).toLowerCase()}${l.slice(1)}` : l;
  };
  const cols = CZ.filter(used);
  const hasMedian = cities.some((c) => c?.age?.median != null);
  const hasDegree = cities.some((c) => c?.education?.bachelors_plus != null);
  metros.addFields([
    ...cols.map(([row, key]) => F4(`cz_${key}`, colLabel(row, key), "pct", {
      unit: CZ_UNIT[row], source: (cz.sources || [])[0] || "np_census2021", group: grp[row],
      description: `${label.get(`${row}.${key}`)}: share of ${(rowDesc[row] || row).toLowerCase()}, ${vint}.`,
    })),
    // The city's own median age and degree share are already columns (from cities.json); add these only otherwise.
    ...(hasMedian && !metros.field("median_age") ? [F4("cz_median_age", "Median age (citizens)", "years", { unit: "years", source: "np_census2021", group: grp.age, description: `Median age of residents (${vint}).` })] : []),
    ...(hasDegree && !metros.field("bachelors") ? [F4("cz_degree", "Bachelor's or more", "pct", { unit: "of adults 25+", source: "np_census2021", group: grp.education, description: `Adults 25+ with a bachelor's degree or higher (${vint}).` })] : []),
    F4("cz_specialist", "Most over-represented citizen", "text", { source: "np_census2021", group: "Citizens", description: `The category most over-represented against Nepal's share (at least 1.5×). ${cz.rule?.text || ""}` }),
  ]);
  for (const r of metros.rows) {
    const c = cz.cities?.[r.key];
    for (const [row, key] of cols) r.v[`cz_${key}`] = c?.[row]?.shares?.[key] ?? null;
    r.v.cz_median_age = c?.age?.median ?? null;
    r.v.cz_degree = c?.education?.bachelors_plus ?? null;
    const sp = (c?.specialists || []).find((s) => s.ratio >= 1);
    r.v.cz_specialist = sp ? `${label.get(`${sp.row}.${sp.key}`) || sp.key} ×${sp.ratio.toFixed(1)}${c.reliable === false ? " (rough)" : ""}` : null;
  }
}

/** The highlight for a set of rows of one level, with defaults (gold outline, other land dimmed when asked). */
export function rowsHighlight(level, rows, opts = {}) {
  if (!level || !rows || !rows.length) return null;
  const one = rows.length === 1 ? rows[0] : null;
  const label = opts.label ?? (one ? (one.level === "states" ? one.name : `${one.full || one.name}${one.sub ? `, ${one.sub}` : ""}`) : "");
  return { ...level.highlight(rows, opts), dimOthers: !!opts.dim, color: opts.color, label };
}
