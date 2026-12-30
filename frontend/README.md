# Dashboard

React and TypeScript page with three screens, fed by the project's API:

| Address | Question it answers |
|---|---|
| `/forecasts` | What does each model expect, and was it right? |
| `/track-record` | Is the model better than assuming no change? |
| `/monitoring` | Is the system healthy, and will it retrain? |

`forecasts-page.html` is the approved design. The tests compare the Forecasts screen with it.

## Run it

Needs Node 22.12 or newer.

```bash
npm ci
npm run dev                                       # uses the live API
API_TARGET=http://localhost:8000 npm run dev      # uses an API on this computer
```

## Check it

```bash
npm run check       # everything below, except real-api
npm run lint        # code rules
npm run types       # types
npm run unit        # dates, statistics, sentences, components
npm run e2e         # whole screens in Chrome, with a pretend API
npm run free        # licences of every package
npm run real-api    # one check against the live API, by hand
```

The browser tests need Chrome once: `npx playwright install chromium`.
The tests run on a fixed date, 30 December 2026. Bugs found so far are in [TEST-LOG.md](TEST-LOG.md).

## Where things are

| Folder | What it holds |
|---|---|
| `src/domain/` | Dates, statistics and sentences. It never imports React. |
| `src/api/` | Fetches data and leaves out anything unusable |
| `src/data/` | The dated copy of the forecasts, and the long-run results from `evaluation/results.json` |
| `src/components/` | Parts shared by the screens |
| `src/screens/` | The three screens |
| `src/assistant/` | The Ask panel. Its suggested questions are in `api/assistant/suggested.json`. |
| `src/styles/` | The approved page's CSS, split into files |

To build for another API address, set `VITE_API_BASE` before `npm run build`.
