# Free data sources: how to get a key and what to expect

Scraping is not used: most sites forbid it in their terms, and their pages change without notice. Every source below
has an official API, and the free tier is what this project relies on. Limits change, so check the provider's
pricing page before you rely on them. The numbers here are from the documentation at the time of writing,
not a guarantee.

## Used by the project now

| Source | What it gives | Key | How to get it | Limits and notes |
|---|---|---|---|---|
| Open-Meteo weather | hourly temperature, wind, gusts, precipitation, history | none | nothing to do | free for non-commercial use; see open-meteo.com/en/terms |
| Open-Meteo Air Quality (CAMS) | hourly PM2.5 model, up to 92 days back | none | nothing to do | model output, not stations; attribution to CAMS and Open-Meteo is required |
| MET Norway | hourly weather forecast | none | identifying User-Agent (already set in code) | follow api.met.no terms; keep the request rate low |
| Sensor.Community | PM2.5 from citizen sensors; the job takes the median within 5 km | none | nothing to do | open data (ODbL): attribute Sensor.Community; the `area=` filter syntax is not checked against a live response yet |
| Yandex Weather (GraphQL) | hourly temperature and wind forecast | `YANDEX_WEATHER_KEY` | yandex.ru/pogoda/b2b/console: sign in with Yandex ID, choose the Weather data API, create a key or use the demo key | demo and free plans have low daily and monthly limits; the current numbers are on the pricing page |
| Google Weather API | hourly temperature, wind, gusts, precipitation probability | `GOOGLE_WEATHER_KEY` | console.cloud.google.com: create a project, link a billing account, enable the Weather API, create an API key and restrict it to that API | a monthly free usage cap applies per SKU; check the usage page |
| OpenWeatherMap | weather, 3-hourly | `OPENWEATHER_API_KEY` | openweathermap.org: sign up, copy the key from the account page | free plan with a daily cap |
| AQICN / WAQI | current PM2.5 by station or city | `AQICN_TOKEN` | aqicn.org: request a token on the data platform page | current values only; no history |
| OpenAQ | measured PM2.5 history from stations | `OPENAQ_API_KEY` | openaq.org: register and create a key in the account | the best measured history when sensors are alive; check each one with `scripts/check_sensors.py` |
| Kazhydromet | official values, entered by hand | none | not scraped (no API; the terms do not allow automated collection) | `POST /places/{id}/import-kazhydromet` as CSV, then `run_checks.py --only kazhydromet` |

Put the keys into `.env` and rebuild: `docker compose up --build -d`. Check the result with `/status` or `scripts/run_checks.py`.

## Temperature at altitude: what to expect

- Open-Meteo and MET Norway report the elevation of their grid cell, so their temperatures are corrected to the trail
  elevation with the lapse rate. Yandex and Google do not report it, so their values are compared as they are.
  Reconciliation at altitude is therefore strongest with Open-Meteo and MET Norway as reference.
- The hiking score uses whatever reference you choose. For mountains, pick `open_meteo` or `met_no` as reference.
- The lapse rate (6.5 °C per km) is an average. The real gradient changes with weather and time of day. The
  comparison against a measured mountain station is the only honest test; add one when you can.

## Which source is best: how to decide with your own data

There is no universal ranking without measurements. The reliable way is to compare each source with the
Kazhydromet values you import by hand over a few weeks:

```bash
docker compose exec api python scripts/run_checks.py --only kazhydromet
```

It prints the mean absolute error and bias per variable, against the reference you choose. The tolerances are
2 °C for temperature and 1.5 m/s for wind. These are project judgements; change them in `app/checks.py` if you want stricter ones.

For PM2.5, a measured station is better than a model where the station is close. The model is the only option for
the four districts without a sensor, so state that difference on the defense slide.
