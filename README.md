# nepalciv: Nepal as a strategy game, built from real data

**Live: [rockerritesh.github.io/nepalciv](https://rockerritesh.github.io/nepalciv/)** (also on [Hugging Face](https://huggingface.co/spaces/rockerritesh/nepalciv)) ·
Source: [github.com/rockerritesh/nepalciv](https://github.com/rockerritesh/nepalciv)

![Nepal drawn as a 4X strategy map: the snow-capped Himalaya, forested Middle Hills, Terai farmland, rivers, province names and city banners](docs/images/hero.jpg)

A visualizer (not a game) that draws the **real** Nepal like a turn-based strategy map: 3,556 hexes of 4 km, from the
Terai at 60 m to Sagarmatha at 8,849 m. Every number comes from public data and is cited in the in-app **Almanac**.

This is a fork of Andrej Karpathy's [usaciv](https://karpathy.ai/usaciv/) (MIT). The renderer, art, lenses, City View
and Advisors are his; this fork replaces the US data pipeline with a Nepal one and adapts the wording, scales and art
to Nepal (provinces and palikas, rupees, a Himalayan snow line, stupa and pagoda wonders).

<table>
  <tr>
    <td><img src="docs/images/ktm.jpg" alt="The Kathmandu Valley up close: city banners with yields, highways, hydropower plants, Durbar Square wonders and Langtang's snow peaks"></td>
    <td><img src="docs/images/himalaya.jpg" alt="The eastern Himalaya: snow peaks along the Tibet border, wonders for the eight-thousanders, hill towns and rivers"></td>
  </tr>
  <tr>
    <td><img src="docs/images/abroad.jpg" alt="The People abroad lens: the share of each place's household members living abroad"></td>
    <td><img src="docs/images/language.jpg" alt="The Mother tongue lens: Nepali in the hills, Maithili, Bhojpuri and Tharu in the Terai, Tamang around Kathmandu"></td>
  </tr>
</table>

## What's in it

- **The map.** Painted hex terrain from elevation and ESA WorldCover land cover: Terai paddy fields, sal forest, terraced
  Middle Hills, conifer forest, alpine meadows, rock and the snow-capped Himalaya. India and Tibet are drawn in fog.
  Rivers of the Koshi, Gandaki and Karnali systems. Province colours and names.
- **Cities.** The 293 urban local levels (6 metropolitan cities, 11 sub-metropolitan cities, 276 municipalities). Each
  banner stands on the local level's most built-up hex.
- **Yields.** Food, Production, Science and Culture count the usually economically active population (10+) by industry,
  where they live (Census 2021). Culture includes hotels and restaurants, so tourist towns stand out. **Gold is GDP**:
  official for Nepal and the 7 provinces (NSO provincial accounts, FY 2024/25); below the province it is an estimate
  (≈), each province's value added in each industry split by the area's share of the province's workers in it.
- **Lenses (31).** Population, growth 2011–21, median age, men per 100 women, people abroad (and how many are in the
  Gulf or abroad to study), internal migrants, GDP per person ≈, motorcycles, renting, literacy, degrees, internet,
  computers, cooking with gas or firewood, electric light, piped water, flush toilets, largest religion, mother tongue
  and caste/ethnic group, Hindu, Buddhist and Nepali-speaker shares, forest, farmland, built-up and elevation. Each is
  spread from the 753 local levels onto the hexes.
- **Wonders (26).** The eight 8,000 m peaks; Lumbini and the seven monument zones of the Kathmandu Valley (UNESCO); and
  the 10 parks and conservation areas with the most foreign visitors (Annapurna, Chitwan, Sagarmatha …).
- **Tile improvements.** National highways (NH01–NH80), the Janakpur railway, 50 airports, 89 hydropower plants of
  10 MW or more and 26 solar farms.
- **City View, Advisors and Explorer** from usaciv, reading Nepal's provinces, cities and 753 local levels.

## Quick start

You need [uv](https://docs.astral.sh/uv/). The built data (`web/data/`) is in the repo, so this is all it takes:

```bash
uv run python -m pipeline serve        # http://127.0.0.1:8765
```

To rebuild the data from the original publishers (about 200 MB of downloads, cached in `data/raw/`):

```bash
uv run python -m pipeline all          # fetch → process → build web/data/*.json → check
uv run python -m unittest discover -s tests
```

`web/` is a self-contained static site (plain ES modules and Canvas 2D, no build step). Every push to `main`
redeploys it to GitHub Pages (`.github/workflows/pages.yml`).

## How it works

The flow is **source → interim → builder → web/data**, as in usaciv (see its notes in `docs/DATA_CONTRACTS.md`; the
file shapes are unchanged). Nepal-specific choices:

- **Grid.** An Albers equal-area projection centred on Nepal. The renderer was tuned for 25-unit hexes, so one map unit
  is 160 m here and a hex is 4 km (`world.json` `unit_km`).
- **Names in the data files keep usaciv's keys:** a "state" is a province, a "county" is a local level (palika), and the
  "usd" money format holds Nepali rupees. Districts (77) are an extra per-hex layer.
- **Joins.** Census rows use NSO's district and sequence numbers; boundaries use OCHA P-codes. They are joined by
  district and name (all 753 match). The 2011 census is matched the same way (746 of 753; 7 renamed palikas stay blank).
- **Standard library only.** A small PNG decoder reads the elevation tiles, a small xlsx reader reads NSO's workbooks,
  and ESA WorldCover is read from its cloud-optimised GeoTIFFs' 1/32 overview through HTTP range requests.

## Data sources

| Source | Publisher | Used for |
|---|---|---|
| National Population and Housing Census 2021 (long-form tables) | National Statistics Office (NSO) | Population, households, workers by industry (yields), literacy, education, migration, amenities |
| Census 2021 religion, mother tongue, caste/ethnicity | NSO | Faith and language lenses |
| Census 2011 population by local level | CBS (via the Internet Archive) | Growth 2011–21 |
| Provincial gross value added and GDP | NSO | Gold (GDP) |
| Subnational administrative boundaries (COD-AB) | UN OCHA / Survey Department | Provinces, districts, local levels |
| Terrain Tiles (Terrarium) | Mapzen / AWS Open Data | Elevation, relief, snow |
| WorldCover 2021 | European Space Agency | Land cover |
| OpenStreetMap (HOT export, Overpass) | OpenStreetMap contributors | Rivers, national highways, railway |
| OurAirports | OurAirports | Airports |
| Operating power plants | Department of Electricity Development | Hydropower and solar |
| World Heritage List | UNESCO | Heritage wonders |
| Wikidata | Wikidata contributors | Peaks and protected areas |
| Nepal Tourism Statistics 2025 | Ministry of Culture, Tourism and Civil Aviation | Park visitors |

### Reading the map honestly

- **Yields are names given to real figures.** Gold is GDP; the others are worker counts by industry, where people live.
- **Below the province, GDP is an estimate** from where workers live, not a published figure. It is marked ≈.
- **Cities are whole local levels.** Pokhara's 513,504 people include its rural wards; Kathmandu Metropolitan City is
  the city proper (862,400), not the valley.
- **Positions are schematic.** A hex is about 42 km²; districts and hydropower plants are placed at representative
  points. Roads and rivers are line work snapped to the hexes.
- **Missing data stays missing:** null, never 0.

### Credits and terms

The code is MIT-licensed (see [LICENSE](LICENSE)): © Andrej Karpathy for usaciv, plus this fork's changes. The licence
covers the code, not the data. NSO, CBS, DoED and Ministry of Tourism figures are published statistics of the
Government of Nepal, used with attribution (no reuse licence is stated). OCHA boundaries are CC BY-IGO; ESA WorldCover
is CC BY 4.0 (© ESA WorldCover project 2021, contains modified Copernicus Sentinel data); OpenStreetMap data is ODbL
(© OpenStreetMap contributors); UNESCO data is CC BY-SA 3.0 IGO; Wikidata is CC0; OurAirports is public domain.

The look is inspired by turn-based 4X strategy games, but every glyph, icon and texture is original and drawn in code.
This project is not affiliated with or endorsed by any game publisher.
