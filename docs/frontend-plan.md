# Frontend plan

**Status:** waiting for approval. No React code has been written and nothing is installed.
**Date:** 30 December 2026
**Design reference:** [forecasts-page.html](../frontend/forecasts-page.html), approved on 30 December 2026.
**Replaces:** [react-migration-plan.md](react-migration-plan.md), which was written for the older v6 page.

The goal is a three-screen dashboard that shows what the models predict, whether they are any good, and whether the system thinks they need retraining.

## 1. Screens

All three use the same look and the same idea: **put the numbers on one scale so they can be compared at a glance.**

| Screen | Address | Question it answers |
|---|---|---|
| Forecasts | `/forecasts` | What does each model expect, and was it right? |
| Track record | `/track-record` | Is the model better than assuming no change? |
| Monitoring | `/monitoring` | Is the system healthy, and will it retrain? |

Opening `/` goes to Forecasts. What you select is kept in the address, for example `/forecasts?made=2026-12-21`, so any view can be shared and the Back button works.

### Forecasts

Same as the approved page. Nothing is redesigned.

### Track record

From top to bottom:

1. **Heading that states the result.** It is calculated, so it changes with the data. Today: "LightGBM is ahead, but it could be luck".
2. **Filter:** All, Live, Backtests. Live has only 2 results today, and the page says so.
3. **Average miss, on one scale.** LightGBM $86.96, no change $101.75, over 78 settled forecasts. Under it, the average advantage of $14.79 with its 95% interval, about -$16 to +$45. The interval includes zero, which is why the heading says it could be luck.
4. **Month by month.** One row per month with both misses on the same scale. It shows that LightGBM lost in September and won in the other three months.
5. **Direction.** LightGBM called up or down correctly in 55 of 78 forecasts. Always saying "down" would have scored 57, so the two are shown together.
6. **Long-run tests.** The results from the README, with their date: LightGBM's edge is -4.5% over 2012 to 2026, and the ensemble's is +0.4%. This stops the good recent months from giving the wrong impression.
7. **Ensemble trial.** Scored days out of the 120 needed before it may replace LightGBM. Today: 0 of 120.

### Monitoring

Same layout as Forecasts: a list on the left, the chosen day on the right.

1. **Left:** one row per daily check, with its result: No alarm, Error alarm, Drift alarm or Both alarms.
2. **Heading that states the result,** for example "Error is fine, drift is not".
3. **Error check, on one scale.** LightGBM's and no change's error over the last 20 results, with the 3% limit marked.
4. **Drift check, on one scale.** The share of inputs that drifted, with the 50% limit marked.
5. **Rolling error chart.** Both lines over time, with the limit.
6. **Retraining.** The day of the last retrain, and how many of the 20 waiting days have passed.
7. **Price range check.** How often the real price landed inside the ensemble's 80% range.

**Not shown, because the database does not store it:** which inputs drifted, and the champion and challenger scores. Adding them means changing the pipeline, so it is a separate job (section 8).

### States every screen needs

| State | What the user sees |
|---|---|
| Loading | Forecasts and Track record show the saved copy with "Checking for live data". Monitoring shows grey placeholder rows. |
| Error | What went wrong, and a Try again button |
| Empty | What will appear here, and when |
| Out of date | How many trading days behind the data is |

On phones and small tablets, each screen becomes one column with the chosen item first and the list below it.

## 2. Tech stack

| Part | Choice | Version today |
|---|---|---|
| Interface | React | 19.3 |
| Language | TypeScript | 6.0, not 7, because `typescript-eslint` supports only versions below 6.1 |
| Build tool | Vite | 8.4 |
| Pages | React Router | 8.5 |
| API data | TanStack Query | 5.109 |
| Styling | The approved page's CSS, split into files | |
| Charts | The approved page's own SVG charts | |
| Tests | Vitest, Testing Library, Playwright, axe | 5.1 and 1.66 for the main two |

Only four packages reach the visitor's browser: `react`, `react-dom`, `react-router` and `@tanstack/react-query`.

## 3. Folder structure

```
frontend/
├── forecasts-page.html      the approved design, local only
├── index.html
├── package.json, tsconfig.json, vite.config.ts, eslint.config.js, playwright.config.ts
├── src/
│   ├── main.tsx, App.tsx    routes and data setup
│   ├── styles/              tokens, base, controls, layout, scale, chart
│   ├── api/                 history, forecast, monitoring: fetch and check the data
│   ├── data/                savedHistory, longRunTests: dated copies
│   ├── domain/              calendar, dataset, statistics, format, sentences, settings
│   ├── components/          TopBar, Segments, Button, Ledger, Scale, LineChart, StateMessage
│   └── screens/             forecasts/, track-record/, monitoring/
└── tests/                   browser tests (unit tests sit beside their code)
```

**One rule keeps it tidy:** `domain/` never imports React. All dates, statistics and sentences live there, so they can be tested without a browser.

## 4. Shared components

| Component | Used by | Job |
|---|---|---|
| `TopBar` | All | Screen links and live or saved status |
| `Ledger` | Forecasts, Monitoring | The list, its filter, arrow keys and "Show all" on phones |
| `Scale` | All | Marks, limits and ranges on one shared scale |
| `LineChart` | Forecasts, Monitoring | Lines over time, with a day you can point at |
| `Segments` | All | The small button groups |
| `StateMessage` | All | Loading, empty and error messages |

`Scale` is the most important one. It is the main feature of every screen, so it is built once and tested the most.

## 5. Data

| Source | Gives | Used by | Exists? |
|---|---|---|---|
| `/history?limit=1000` | Forecasts and results | Forecasts, Track record, rolling error chart | Yes |
| `/forecast` | The newest 80% range | Forecasts | In the code, but Render still runs an older version |
| `/monitoring` | Daily checks, last retrain, range results | Monitoring | **New** |
| `data/longRunTests` | The README's test results, with their date | Track record | Typed in, updated by hand |

- **Fetching:** TanStack Query keeps an answer for one hour, the same as the API's own refresh. The time limit stays at 90 seconds because the free API can take over a minute to wake up.
- **Saved copy:** the page shows its saved forecasts straight away and swaps in live data when it arrives. It never mixes the two.
- **Bad data:** rows with missing or impossible values are left out. An answer that is older or shorter than the saved copy is refused.
- **Settings:** the 5-session horizon, 20-result window, 3% and 50% limits and 20-day wait are copied into `domain/settings`. A test compares them with `common.py` and `settings.yaml`.
- **Record limit:** `/history` returns at most 1,000 rows and each day now adds three, so the oldest forecasts start to drop off in about 277 trading days, early in 2028. Asking for one model at a time fixes that later.

## 6. API changes

Two changes, both in `api/main.py`, with tests in `tests/test_api.py`:

1. **Let the dashboard read the API.** Read-only requests are allowed from the addresses in a new `ALLOWED_ORIGINS` setting.
2. **Add `/monitoring`,** read-only:

```json
{
  "checks": [
    {"checked_on": "2026-12-22", "lgbm_mape": 2.04, "naive_mape": 3.13, "error_alarm": false,
     "drift_share": 0.67, "drift_alarm": true}
  ],
  "last_retrain": null,
  "range": {"scored": 0, "inside": 0}
}
```

- The logs can hold several rows for one day, so only the last one is returned.
- A table that does not exist yet gives an empty or null value, not an error. This matters because `retrain_log` is still uncommitted work.

## 7. Build steps

Work stops for your review after steps 2, 4 and 5. You make every commit and push.

| Step | What gets done | Finished when |
|---|---|---|
| 1. Setup | Back up the approved page outside the project. Create the project, tests and code checks. | The empty app builds and every check passes |
| 2. Forecasts in React | Move the logic, then the styles, then the screen | Text, numbers and layout match the approved page at 320, 375, 768, 1024, 1440 and 1920px. **You review it.** |
| 3. API | The two changes in section 6 | New and existing Python tests pass |
| 4. Track record | The screen in section 1 | Its figures match a separate Python calculation. **You review it.** |
| 5. Monitoring | The screen in section 1 | It works with full, partly missing and empty logs. **You review it.** |
| 6. Release | GitHub checks for the frontend, the Render static site, README update | The live site loads live data |

**During development** the local server passes requests on to the API, so Forecasts and Track record show live data from step 2. Monitoring uses the local API and local database until step 6, and that database ends on 18 December.

### Checks after every step

- Code checks, type checks, unit tests and the build
- Browser tests for selection, filters, keyboard, Back button and API failures
- No sideways scrolling, text contrast of at least 4.5:1, a visible focus ring, and no movement when reduced motion is on

### Release details

- Render serves the built files for free. It needs one rule that sends every address to `index.html`, or links such as `/monitoring` fail when opened directly.
- Render must also redeploy the API, which is needed for the 80% range anyway.
- Until step 6 nothing in `frontend/` needs to be pushed.

## 8. Left for later

- **Which inputs drifted, and champion and challenger results.** The pipeline would need to save them in the database first.
- **A commodity picker.** Silver and crude oil come in phase 8. Until then there is no menu with one choice. Components take the commodity name as an input, so adding the picker will not mean a rewrite.
- **The GenAI assistant (phase 10).** It gets its own plan.
- **Dark theme.** Colours are already named in one place, so it can be added without touching the screens.

## 9. Risks

| Risk | What we do about it |
|---|---|
| The React page drifts away from the approved design | Compare both pages side by side in step 2 before anything else is built |
| Monitoring files are being changed right now (uncommitted retraining work) | The frontend work does not touch `monitoring/`, `configs/`, `common.py`, `predictions/` or `training/` |
| Good recent results look like proof | Long-run tests and the interval sit on the same screen, and backtests are always labelled |
| The free API is slow to wake up | The saved copy shows immediately |
| The approved page exists only on this PC | Back it up in step 1 |

## 10. Decisions for you

| # | Question | Recommendation |
|---|---|---|
| 1 | Is the content of Track record and Monitoring right? | Yes, as in section 1 |
| 2 | Add `/monitoring` to the API? | **Yes.** Without it, Monitoring would only have typed-in numbers that go out of date. |
| 3 | Add the local HTML pages to `.gitignore`? | **Yes.** Otherwise `git add frontend/` would include them by accident. |
| 4 | Load fonts from Fontshare and Google, as now? | **Yes.** It is what the approved page does. |
| 5 | Host on Render as a static site? | **Yes.** It is free and next to the API. |
