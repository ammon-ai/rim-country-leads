# Rim Country Leads

Finds **off-market** houses worth buying as a short-term rental in five
Arizona Rim Country communities, scores them, and helps you mail the
owners a personal letter. It runs entirely on your Mac — no cloud, no
monthly services.

**Markets:** Forest Lakes · Whispering Pines · Munds Park · Kachina
Village · Pine / Strawberry

---

## What it does (plain English)

1. **Pulls** parcel records from the county (who owns what, how big, how
   long they've owned it) plus nearby Airbnb/VRBO rates and current
   for-sale listings.
2. **Filters** to your buy box: 2+ bed, 1,200+ sqft (less for cabins),
   owner doesn't live there, owned 10+ years, not for sale, not already
   an Airbnb, clean ownership.
3. **Scores** each survivor 0–100 on location, lot, rental income
   potential, and how likely the owner is to sell.
4. **Shows** you a ranked list in a simple web page where you click
   *Outreach*, *Skip*, or *Hold*.
5. **Writes** a personal letter (drafted by Claude) for everyone you
   marked, as a printable PDF.

---

## One-time setup

You need a Mac and an Anthropic API key. In Terminal:

```bash
cd ~/path/to/rim-country-leads
./scripts/setup.sh
```

That installs everything and creates a `.env` file. **Open `.env`** in a
text editor and fill in:

- `ANTHROPIC_API_KEY` — your key from console.anthropic.com
- `OWNER_NAME`, `OWNER_PHONE`, `OWNER_EMAIL`, `OWNER_ADDRESS_LINE1/2` —
  these go at the bottom of every letter and as the return address

`LOB_API_KEY` can stay blank for now (that's for auto-mailing later).

---

## Step 1 — verify the markets (do this first, once)

The community zip codes and map boxes shipped as **educated guesses**.
This command checks them against county GIS and a public ZIP database
and rewrites the config with the real values:

```bash
uv run python -m src.cli verify
```

If it prints `verified`, you're good. If a market says `unverified`,
the system still runs but warns you — the data for that one may be
incomplete.

> If verify can't find a county's data, set `COCONINO_PARCEL_LAYER` or
> `GILA_PARCEL_LAYER` in `.env` to the county's ArcGIS parcel layer URL.
> The README's troubleshooting section explains how.

---

## Step 2 — pull and score everything

```bash
./scripts/refresh.sh
```

This does the whole pipeline for all five markets and prints a summary
table: how many parcels, how many passed the buy box, and the top 5 per
market with scores. It **never crashes** on a bad source — if a website
blocks it, it says so in a yellow box and keeps going.

Re-running is safe; it updates in place, no duplicates.

---

## Step 3 — review candidates

```bash
uv run streamlit run src/ui/app.py
```

Opens `http://localhost:8501`. One tab per market. Each candidate shows
the address (with a satellite-view link), owner and mailing address,
years owned, sale/assessed values, the score breakdown, and nearby
Airbnb nightly rate. Buttons:

- **Mark for Outreach** — adds them to the letter queue
- **Skip** — hides them permanently from future runs
- **Hold** — park for later
- **Add Note** — jot a reminder

---

## Step 4 — generate letters

```bash
uv run python -m src.outreach.generate
```

It lists who you marked, asks you to confirm (Claude drafting is a paid
API call), then writes one PDF with a personal letter per owner to
`data/outreach/`. Print them, sign, mail. Nothing is mailed
automatically.

Later, if you set up Lob for automatic mailing, add `LOB_API_KEY` to
`.env` and run `uv run python -m src.outreach.generate --send` — it asks for a
second explicit confirmation before spending money.

---

## Step 5 — weekly autopilot (optional)

```bash
./scripts/install_schedule.sh
```

Registers a background job that re-runs the refresh every **Sunday 6am**
and survives reboots. Results go to `logs/weekly.log` (and emails you if
your Mac's `mail` is set up). Stop it with the command the script prints.

---

## Where things live

| Thing | Path |
|---|---|
| Your settings | `.env` |
| Market zips / map boxes | `config/markets.yaml` |
| Buy-box thresholds | `config/filters.yaml` |
| Score weights | `config/scoring.yaml` |
| The database | `data/leads.db` |
| Letter PDFs | `data/outreach/` |
| Raw scrape copies | `data/raw/` |
| Logs | `logs/` |

Edit any `config/*.yaml` value in a text editor and re-run
`./scripts/refresh.sh` — no code changes needed.

---

## Troubleshooting

- **A source shows up "blocked / partial".** Airbnb, VRBO, Zillow and
  Realtor actively block scrapers. The system obeys that (it will not
  break their rules). Filtering/scoring still works on what it has;
  consider a paid data feed for that layer if it's consistently blocked.
- **`verify` says a county couldn't be found.** County GIS URLs move.
  Open the county's ArcGIS site, find the parcel layer URL (ends in a
  number like `/MapServer/0`), and put it in `.env` as
  `COCONINO_PARCEL_LAYER=` or `GILA_PARCEL_LAYER=`, then re-run verify.
- **A market has very few parcels.** It may be genuinely small; loosen
  `config/filters.yaml` (e.g. lower `min_years_owned`) and re-refresh.
- **Re-run anything** — every step is safe to run again.

## Limits (v1, honest)

- Commercial sites (Airbnb/VRBO/Zillow/Realtor) may be blocked; those
  layers degrade gracefully rather than fail.
- Lot/privacy scoring uses a neutral proxy (no satellite-AI in v1).
- Refinance signal isn't sourced yet; it's wired but treated as "none".
