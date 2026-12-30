# Frontend plan

**Status:** approved on 30 December 2026. No React code has been written yet. Testing plan (section 11) and free-only rule (section 12) added the same day.
**Date:** 30 December 2026
**Design reference:** [forecasts-page.html](../frontend/forecasts-page.html), approved on 30 December 2026.
**Replaces:** [react-migration-plan.md](react-migration-plan.md), which was written for the older v6 page.

The goal is a three-screen dashboard that shows what the models predict, whether they are any good, and whether the system thinks they need retraining.

> **Strict rule: this project must be 100% free.** No paid features, services, APIs, models, tools or integrations, even when the paid option is better. No subscriptions, pay-as-you-go or hidden costs. Section 12 has the details, and it overrides everything else in this plan.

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
├── forecasts-page.html      the approved design, on the `frontend` branch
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
| 1. Setup | Create the project, tests and code checks. | The empty app builds and every check passes |
| 2. Forecasts in React | Move the logic, then the styles, then the screen | Text, numbers and layout match the approved page at 320, 375, 768, 1024, 1440 and 1920px. **You review it.** |
| 3. API | The two changes in section 6 | New and existing Python tests pass |
| 4. Track record | The screen in section 1 | Its figures match a separate Python calculation. **You review it.** |
| 5. Monitoring | The screen in section 1 | It works with full, partly missing and empty logs. **You review it.** |
| 6. Release | GitHub checks for the frontend, the Render static site, README update | The live site loads live data |

**During development** the local server passes requests on to the API, so Forecasts and Track record show live data from step 2. Monitoring uses the local API and local database until step 6, and that database ends on 18 December.

### Checks after every step

Every step ends with the test loop in section 11. A step is not finished while any test fails.

### Release details

- Render serves the built files for free, as long as the limits and the no-card rule in section 12 are respected. It needs one rule that sends every address to `index.html`, or links such as `/monitoring` fail when opened directly.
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
| Bugs in the approved page get copied into React | Section 11 lists the one already found, and tests the logic with bad data before it is moved |

## 10. Decisions for you

| # | Question | Recommendation |
|---|---|---|
| 1 | Is the content of Track record and Monitoring right? | Yes, as in section 1 |
| 2 | Add `/monitoring` to the API? | **Yes.** Without it, Monitoring would only have typed-in numbers that go out of date. |
| 3 | Add the older v5 and v6 pages to `.gitignore`? | **Yes.** Otherwise `git add frontend/` would include them by accident. |
| 4 | Load fonts from Fontshare and Google, as now? | **Yes.** It is what the approved page does. |
| 5 | Host on Render as a static site? | **Yes, with no payment card on the Render account.** Otherwise use GitHub Pages (section 12). |

## 11. Testing plan

Every feature is tested twice: when things go right, and when they go wrong. When a test fails, the cause is found and fixed, and the tests run again until they all pass.

### How it is tested

| Level | Tool | What it covers |
|---|---|---|
| Logic | Vitest | Dates, statistics, sentences, reading API data |
| Components | Vitest and Testing Library | Each shared part in every state |
| Screens | Playwright in Chrome | Whole screens with a pretend API, as a visitor uses them |
| Accessibility | axe and Playwright | Contrast, labels, keyboard, reduced motion |
| API | pytest | `/monitoring` and the permission for the dashboard |
| Real API | Playwright, run by hand | One check against the live API, kept apart because it can be asleep |

- The clock is fixed at 30 December 2026 in every test except the real API check. Otherwise "Due today" would break the tests tomorrow.
- The pretend API can answer correctly, slowly, wrongly or not at all. No normal test depends on the internet.
- Made-up monitoring data lives only in test files and is labelled as test data.

### Logic

| ID | Works when things go right | Handles it when things go wrong |
|---|---|---|
| L1 Reading forecasts | Rows become one record per day, oldest first | Not a list: refused with a clear reason. Empty list: refused. |
| L2 Bad rows | Good rows beside a bad one are kept | Missing, zero, negative or text prices, an empty row, or no LightGBM forecast: only that row or day is left out |
| L3 Bad dates | Real dates are accepted | Impossible dates (`2026-02-31`, `9999-99-99`) and forecasts made in the future are left out, and the page never freezes |
| L4 Repeated rows | | The same day sent twice counts once |
| L5 Trading calendar | 29 Dec 2026 plus 5 sessions is 6 Jan 2027 | Weekends, 25 Dec 2026, 1 Jan 2027 and Good Friday 2027 are skipped. 31 Dec 2026 is not. |
| L6 Result status | "Due today", "Due in 1 session", "Due in 2 sessions" | "Result due soon" and "Result overdue" when a result is late |
| L7 Average miss | LightGBM $86.96, no change $101.75, closer in 50 of 78 | No settled forecasts: no average, and never `NaN` |
| L8 Monthly results | Sep 99.05 and 83.04, Oct 62.05 and 69.22, Nov 138.43 and 176.31, Dec 37.93 and 76.24 | A month with no results is left out |
| L9 Advantage | $14.79, interval -$15.7 to $45.3, "could be luck" | Fewer than 30 results: no interval, and the page says there are too few |
| L10 Direction | 55 of 78, beside 57 for always "down" | A price that did not move is left out of the count |
| L11 Rolling error | Last 20 results: 1.30% and 2.41% | Fewer than 20 results: no line, with a reason |
| L12 Sentences | Rise, fall, too high, too low | Exactly right, a tie, no expected change, one session instead of "1 sessions" |
| L13 Settings | Same values as `common.py`, `settings.yaml` and `gold.yaml` | The test fails if any of the files changes |

### Loading data

| ID | The API does this | The visitor sees this |
|---|---|---|
| D1 | Answers correctly | "Live", with the newest date |
| D2 | Is slow | The saved copy straight away, with "Checking for live data" |
| D3 | Never answers | The saved copy after 90 seconds, a reason and Try again |
| D4 | Returns error 500 or 503 | The saved copy, a reason and Try again |
| D5 | Is offline or refuses the page | The same |
| D6 | Returns broken or non-JSON text | The same |
| D7 | Returns older or fewer forecasts than the saved copy | The saved copy stays |
| D8 | Fails, then works after Try again | Changes to "Live" with no reload |
| D9 | Gives forecasts, but `/forecast` fails or has no range | Live forecasts, without the 80% range |
| D10 | Gives a range with low above high, or for another day | Live forecasts, without the 80% range |
| D11 | Is several sessions behind | How many sessions behind |
| D12 | Answers while a forecast is open | The same forecast stays open |

### Screens

| ID | Works when things go right | Handles it when things go wrong |
|---|---|---|
| S1 Forecasts | Text and numbers match the approved page for all 83 forecasts | |
| S2 Choosing a forecast | Click, arrow keys, Home, End, Earlier, Later, Newest | Earlier is off on the first forecast; Later and Newest are off on the last |
| S3 Filters | All 83, Open 5, Settled 78 | Nothing matches: a message and a button back to all |
| S4 Chart | Pointing shows the day, clicking opens the forecast | A day with no forecast due does nothing |
| S5 Links | A shared link opens the same view; Back and Forward work | Unknown date, filter or period: a sensible default. Unknown page: a "not found" message with a way back. |
| S6 Track record | Figures match L7 to L11; All, Live and Backtests work | Live has 2 results: says there are too few to judge. Ensemble has none: "0 of 120". |
| S7 Monitoring | Daily list, both limits, rolling error, last retrain | See M1 to M7 |
| S8 Moving between screens | Each screen loads and its link is marked | Leaving during loading causes no error |
| S9 Unexpected crash | | A message and a reload button, never a blank page |

### Monitoring

| ID | Situation | Expected result |
|---|---|---|
| M1 | No alarm, error alarm, drift alarm, both | The right label and heading for each |
| M2 | Exactly on a limit | Same rule as the pipeline: drift at 50% **is** an alarm, error at 3% is **not** |
| M3 | Error under 3% but worse than no change | Error alarm, with that reason |
| M4 | Several checks on one day | Only the last one is shown |
| M5 | A check with no error value | "Nothing scored yet", never `NaN` or 0% |
| M6 | A missing table, or no checks at all | That part shows its empty message; the rest works |
| M7 | The API has no `/monitoring` yet (404), or fails | A clear message and Try again. Other screens still work. |

### API

| ID | Works when things go right | Handles it when things go wrong |
|---|---|---|
| A1 `/monitoring` | Newest check per day, last retrain, range results | Each missing table gives empty or null. No database gives 503. |
| A2 Permission | The dashboard's address is allowed | Another address is not. With no setting, no address is allowed. Writing is never allowed. |
| A3 Existing addresses | All current tests still pass | |

### Layout and accessibility

| ID | Checked on every screen, in the full, empty and error states |
|---|---|
| U1 | No sideways scrolling or overlapping text at 320, 375, 768, 1024, 1440 and 1920px |
| U2 | Everything works with the keyboard alone, with a visible focus ring |
| U3 | Text contrast of at least 4.5:1, and no axe errors |
| U4 | Nothing moves when reduced motion is on |
| U5 | Still readable at 200% zoom, and if the fonts do not load |
| U6 | No errors in the browser console |

### When a test fails

1. **Repeat it** on its own, to see that it fails every time. A test that fails only sometimes is also a bug.
2. **Find the root cause.** Write down what went wrong and where, not only what it looked like.
3. **Fix the cause** in the frontend code. If the test itself is wrong, say why before changing it.
4. **Add a test** for that bug, and check that it fails without the fix.
5. **Rerun** that test, then the whole set, because a fix can break something else.
6. **Log it** in `frontend/TEST-LOG.md`: test, cause, fix, result.

Not allowed: deleting or skipping a failing test, loosening it until it passes, retrying until it goes green, or hiding an error without fixing it.

If the cause is in the ML pipeline, it is reported to you and not changed.

### When testing is finished

- Every test in this section exists and passes, with none skipped
- The full set passes three times in a row, so there are no lucky passes
- Code checks, type checks, the build and the Python API tests pass
- The screens have been looked at in screenshots, not only tested by code
- The real API check has been run, or is listed as not done
- No known bug is open
- The free-only check in section 12 passes

This cannot prove that no bug exists anywhere. It does mean that every listed case works and that every bug found has been fixed. The final report lists anything that was not tested, such as browsers other than Chrome.

### Bugs found so far

| # | Bug | Root cause | Fix |
|---|---|---|---|
| 1 | An impossible date from the API, such as `9999-99-99`, freezes the approved page. `2026-02-31` is accepted as a real day. | `recordsFromApi` checks only the shape of the date, not that the day exists. The calendar then counts towards a day it never reaches. | Accept only real dates that are not in the future (test L3). To be fixed in the React version. |

## 12. Strict requirement: 100% free

This is a hard rule for the whole project, not a preference. Every feature must work using free resources only.

### Never allowed

- Paid services, APIs, AI models, tools, templates, fonts, icons or data
- Subscriptions, pay-as-you-go plans and paid upgrades
- Free trials, or free credits that run out and then charge
- Anything that needs a payment card, even if it says it is free
- Billing or payment code of any kind

If a feature cannot be built for free, it is left out and reported. It is never built with a paid service "for now".

### What the project uses

| Part | Free because | When the free limit is reached |
|---|---|---|
| React, TypeScript, Vite and the other packages | Open source | No limit |
| Python, DuckDB, LightGBM, MLflow, Evidently, Prefect, FastAPI | Open source, run by us and not on their paid clouds | No limit |
| GitHub and GitHub Actions | Free for public repositories on standard runners | Larger runners cost money, so they are never used |
| Hugging Face dataset | 100 GB of private storage on a free account | Far above what the project uses |
| Render, API and dashboard | 750 hours, 5 GB of traffic and 500 build minutes a month | The services pause until the next month, because there is no card |
| Gold prices (`yfinance`) and FRED data | No fee | Requests are refused; the saved data stays |
| Fonts from Google and Fontshare | No fee | The page falls back to the visitor's own fonts |

Free limits were checked on 30 December 2026. Services can change them.

### The hidden cost to avoid: Render

Render's traffic allowance is shared by the API and the dashboard. If it runs out:

- **With a payment card on the account:** Render charges for the extra traffic.
- **Without one:** Render pauses the free services until the next month. Nothing is charged.

So the Render account must have **no payment card**. The owner confirmed on 30 December 2026 that no card has been added to any service, and it must stay that way. If a card is ever needed there, the dashboard moves to GitHub Pages, which is free for public repositories.

### Rules for the build

- Before adding any package or service, check its licence and price. Use only open-source licences such as MIT, Apache, BSD, ISC, MPL or OFL.
- `render.yaml` uses only `plan: free` for the API and a static site for the dashboard. No database, disk or paid add-on.
- GitHub workflows use only `ubuntu-latest`. The repository must stay public, because private ones have limited free minutes.
- No analytics, error tracking, monitoring or testing service. The tests run on our own machine and in GitHub Actions.
- When a free limit is reached, the feature stops or falls back. It never switches to a paid plan.
- The GenAI assistant, built later, follows the same rule: a free AI plan with no card, and an answer without AI when that runs out.

### Free-only check, before release

| ID | Check |
|---|---|
| F1 | Every package that reaches the visitor, and every build tool, has an open-source licence |
| F2 | The built page contacts only the project's API and the two font services |
| F3 | `render.yaml` and the workflows contain no paid plan, larger runner or paid add-on |
| F4 | No billing code and no key for a paid service anywhere in the repository |
| F5 | There is still no payment card on Render or any other service (confirmed by the owner on 30 December 2026) |
