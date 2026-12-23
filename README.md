# SmogRoute

Decision support for outdoor activity in Almaty: hourly PM2.5 and weather per district, a short-term PM2.5
forecast with a go / wait / avoid recommendation for a chosen profile, and a rule-based hiking score for
trails at their real elevation.

FastAPI + PostgreSQL (SQLite for local runs), plain-JavaScript front end served by the same API.

> Decision support only. Not medical advice. Thresholds are configurable (`app/forecast.py`, `app/hiking.py`).

## Quick start

Docker:

```bash
cp .env.example .env                 # set POSTGRES_PASSWORD and any optional keys
docker compose up --build -d
docker compose exec api python scripts/load_presets.py
docker compose exec api python scripts/ingest_all.py --days 7
```

Local, without Docker (SQLite):

```bash
python -m pip install -r requirements.txt
export DATABASE_URL="sqlite:///./smog_local.db" PYTHONPATH=.
python scripts/load_presets.py
python scripts/ingest_all.py --days 7
python -m uvicorn app.main:app --port 8000
```

Then open http://localhost:8000 (site), http://localhost:8000/docs (API), http://localhost:8000/status (sources).

`ingest_all.py` prints one line per source (`[ok]`, `[skip]` for a missing key, `[fail]` with the provider's
error) and, at the end, how much history each district has. Run it on a schedule (cron) so the PM2.5 history grows.

## Data

`app/data/almaty_presets.json` holds the trails and districts. Each entry records where its coordinates came
from; entries with missing coordinates are listed by `load_presets.py` and skipped until they are filled in.

| Source | Used for | Needs | Notes |
|---|---|---|---|
| Open-Meteo | weather (trails, districts) | nothing | hourly, returns grid elevation |
| MET Norway | weather | nothing | hourly, then 6-hourly |
| OpenWeatherMap | weather | `OPENWEATHER_API_KEY` | 3-hourly, no grid elevation |
| OpenAQ | PM2.5 history for districts | `OPENAQ_API_KEY` + a sensor id per district | the only source with history |
| Open-Meteo Air Quality (CAMS model) | PM2.5 history for every district | nothing | model output on an ~11 km grid, not station measurements; up to 92 days back; attribution required |
| AQICN / WAQI | PM2.5 for districts | `AQICN_TOKEN` | current value only, nearest station |
| Yandex Weather | weather | `YANDEX_WEATHER_KEY` | field names not yet checked against a live response |
| Kazhydromet | weather, manual CSV import | nothing | `POST /places/{id}/import-kazhydromet`; no public API |

`GET /sources` lists them and whether they are configured; `GET /status` shows the last fetch of each.

**Air-quality forecasts need history.** With Open-Meteo Air Quality the history for all districts is available after the first run. The model needs about 48 aligned hours (PM2.5 and wind at the same hour)
plus the forecast horizon, so `hours=12` needs about 60 hours. Two days of data is not enough, which is why the
default ingest window is seven days. AQICN gives one value per request, so it adds to the history only if the
job runs often. Districts without an OpenAQ sensor (see the presets file) cannot get a forecast from the
sources above until one is chosen.

To see where a district stands: `GET /coverage/{district_id}` (hours of PM2.5 and weather, and which horizons are ready).

## Endpoints

| Resource | Notes |
|---|---|
| `/districts`, `/readings`, `/weather` | CRUD; one value per district and hour |
| `/forecast/{district_id}?horizon=6` | point forecast and 80% band |
| `/advice/{district_id}?profile=child&hours=12` | verdict `go_now` / `wait` / `avoid`, best hour |
| `/evaluation/{district_id}?horizon=6` | backtest: model against persistence and climatology |
| `/coverage/{district_id}` | history available for the forecast |
| `/places`, `/places/{id}/ingest?source=...` | places and provider fetches |
| `/places/{id}/reconcile?variable=...&reference=...` | compares sources hour by hour |
| `/places/{id}/hiking?start=...&end=...` | hourly conditions at trail elevation with a score |
| `/sources`, `/status`, `/profiles`, `/health` | metadata and health |

Times are accepted with or without a timezone and stored as UTC. Errors are 422 (bad input or not enough data),
404 (missing), 409 (duplicate), 502 (provider failed), 500 (bug; the response names the error type).

Write endpoints (POST, PUT, DELETE, ingest) require the header `X-Admin-Token` when `ADMIN_TOKEN` is set in `.env`.
When it is empty, writes are open. Set it before showing the service to anyone else.

## Model

- Per horizon h, one linear regression on the district's own history:
  `pm25[t+h] ~ 1 + pm25[t] + climatology[hour(t+h)] + wind[t] + sin(hour) + cos(hour)`.
- Gaps in PM2.5 are filled by linear interpolation and reported (`interpolated_hours`).
- Band: residual standard deviation on the training data, 80% normal interval. It is not calibrated on held-out
  data, so it may be too narrow.
- Advice: probability that PM2.5 stays under the profile threshold (normal approximation). `go_now` if the next
  hour has p ≥ 0.5, `wait` if a later hour is best, `avoid` if no hour in the window reaches 0.5.
- Backtest baselines: persistence (last value) and climatology (mean for the same hour of day).

Thresholds in µg/m³ (`app/forecast.py`): general 35, child 15, asthma 15, runner 25. They are placeholders
chosen for the project, not medical values.

## Reconciliation and hiking

Every source is stored in one long table (`observations`). `app/reconcile.py` compares sources per hour and
variable: with three or more sources, a source more than 3 robust standard deviations from the median is an
outlier; the consensus is the median of the rest. Temperatures are corrected from each source's grid elevation to
the trail elevation with the standard lapse rate (6.5 °C per km).

The hiking score (`app/hiking.py`) starts at 100 and subtracts penalties for rain, gusts, cold, heat and
precipitation probability. Verdict: good ≥ 70, marginal 40–69, poor < 40. These thresholds are a judgement, not an
official standard.

## Project layout

```
app/
  main.py               FastAPI app, static files
  config.py, database.py, models.py, schemas.py, security.py, timeutil.py
  ingest.py             fetch from a provider and store values (shared by API and scripts)
  sync.py               copies district values into the forecast tables
  series.py             hourly arrays and coverage for the forecast
  forecast.py           model, advice, backtest (pure functions)
  reconcile.py          per-hour comparison of sources
  hiking.py             elevation correction and score
  routers/              districts, readings, weather, forecast_api, places, sources
  sources/              one adapter per provider
  data/almaty_presets.json
  static/               index.html, app.js, i18n.js, style.css
scripts/
  load_presets.py       trails and districts from the presets file
  ingest_all.py         every source for every place, then sync and coverage report
  run_evaluation.py     backtest table to results/evaluation.csv
  bench.py              latency of the endpoints
  hiking_report.py      hiking table in the terminal
  find_openaq_sensors.py  find OpenAQ sensors near a district
tests/                  pytest, runs on SQLite, no network
```

## Tests

```bash
python -m pytest -q
```

The tests use SQLite and fake provider responses; they do not call the internet. They pin the parsers to each
provider's documented format, the reconciliation rules, the forecast thresholds and messages, and the API contract.

## Known limitations

- The provider adapters follow the documented formats, but a live fetch has not been verified end to end in this
  project yet. Run `ingest_all.py` once with your keys and check the `[ok]` / `[fail]` lines.
- The model is linear and only uses wind as weather input. It cannot anticipate pollution from events not in its history.
- No measured results exist yet for Almaty. Run `run_evaluation.py` after a week or more of real data and quote
  its numbers, not earlier estimates.
- Schema is created with `create_all`, not migrations.
- No user accounts. Reads are public; writes need `ADMIN_TOKEN`.
- Kazakh (kk) interface text is not included; the site is in Russian and English.

## Operations

- After changing code, rebuild the image: `docker compose up --build -d`. The code is copied into the image, so a restart alone runs the old version.
- Remove leftovers from the old synthetic seed: `python scripts/purge_synthetic.py` (dry run), then `--yes`.
- Health of everything in one place: `python scripts/check_data.py` (exit code 1 = attention needed) or `GET /monitor`.
- Check OpenAQ sensors: `python scripts/check_sensors.py`. Look at `last`: a sensor whose last report is months old cannot forecast.
- Source priority for PM2.5 per hour: measured stations (OpenAQ), then the CAMS model, then the AQICN city feed.
- AQICN has no history. Its city-wide fallback is one value per run; history builds only if `ingest_all.py` runs hourly. The city value describes the whole city, so the PM2.5 signal is the same for every district and only the weather differs.
- Schedule `ingest_all.py` hourly (see the commands in the Quick start section).

## Checks: one command

```bash
python scripts/run_checks.py              # everything (needs network for the live groups)
python scripts/run_checks.py --offline    # no network: tests, presets and the monitor only
python scripts/run_checks.py --only presets monitor
python scripts/run_checks.py --json > checks.json
```

Groups: `tests` (pytest), `presets` (coordinates, verification status, sensors listed in the presets file),
`links` (the source pages cited in the presets and the providers' homepages and terms, reachability only),
`live` (asks Open-Meteo, MET Norway and Open-Meteo Air Quality for two days at one point),
`sensors` (OpenAQ sensors, if `OPENAQ_API_KEY` is set), `kazhydromet` (compares values imported by hand from
Казгидромет with Open-Meteo: mean difference, bias), `monitor` (the same report as `/monitor`).

Exit code 1 means a failure. Warnings are for you to read and do not fail the run.

Kazhydromet is not scraped. The site has no API, and automated collection from it is likely to breach its terms.
Values are entered by hand (CSV import) and then checked against a free reference.

## Map and trail chart

The map has a parameter selector. Each choice draws a circle around every point with the source's coverage
radius (half of the model grid cell, or an assumed range for stations and city feeds). The note under the
selector says which of these it is. The temperature chart has ticks at round values, a grid, date labels under
the first hour of each day, a legend, and hover values on each point. Phones get a smaller layout.

## Automatic loading (recommended)

`docker compose up -d` starts three services: `db`, `api` and `worker`. The worker loads 7 days of data as soon as
it starts, then refreshes every hour (the last 2 days, which picks up late values) and logs a monitor summary:

```bash
docker compose logs -f worker      # live log: each pass, [ok]/[empty]/[fail] lines, monitor summary
docker compose exec api python scripts/check_data.py   # the same report on demand
```

Manual runs are still available: `scripts/ingest_all.py --days 7` loads once in the foreground.
Windows Task Scheduler and cron are no longer needed.

## Sources with keys

Add the keys to `.env` (see `docs/free_sources.md` for where to get them) and rebuild. Yandex and Google are
used for trail and district weather; Sensor.Community is used for district PM2.5 without a key. Sources without a key
are skipped with a `[skip]` line, so the project runs with only the free ones.

## AI forecast: the main function

The air-quality advice is produced by an AI pipeline (`app/ml.py`). It is the default for `GET /advice/{district_id}`;
`model=classic` returns the original linear model for comparison.

For each district and each forecast hour:

1. **Clean the sensor history.** Suspicious hours are removed before anything learns from them: a stuck sensor
   (the same value for more than six hours), a spike against the surrounding median, and an unusual joint pattern of
   PM2.5, its change and the wind (Isolation Forest). Short gaps (up to six hours) are interpolated; longer gaps stay missing.
2. **Select a model by backtest.** The history is split in time: 70% trains, 30% tests. A ridge regression with lagged
   features and a gradient-boosted model are scored by mean absolute error on the same test hours. Boosting is used only
   if it beats ridge by at least 5%.
3. **Refit and forecast.** The chosen model is refitted on all usable cleaned history. The 80% band comes from its errors on
   the held-out hours.
4. **Advise.** The verdict (go now, wait, avoid) uses the same rules as before, applied to the AI forecast.

Every advice response carries an `ai` block: the model for each horizon, how many hours were removed, and the error of the
AI forecast against the classic model on the held-out hours. The page shows these numbers as they are.

**Fallback:** if a horizon cannot be selected (too little clean history, or the latest hour was flagged), that horizon uses
the classic model on the original series, and the page says so. Nothing is silently substituted.

**Endpoints:** `GET /ml/compare/{district_id}?horizon=6` (the backtest table for one horizon) and
`GET /ml/anomalies/{district_id}` (the flagged hours and the reason for each).

**Cost:** an AI answer takes about one to three seconds for 6 to 24 hours, depending on the horizon count.

**What to check before trusting it:** the improvement shown on the page is measured on the history you have. Look at it on
real data for at least a few weeks. On the synthetic data used while developing the project, the ridge model with lags was
clearly better than the classic model; on real stations the result may differ.
