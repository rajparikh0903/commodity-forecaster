import AxeBuilder from "@axe-core/playwright";
import type { Page, Route } from "@playwright/test";
import { assistantAnswer, expect, FAILED_REQUEST, historyRows, json, live, pretend, silence, test } from "./pretend.ts";
import { SAVED_HISTORY } from "../src/data/savedHistory.ts";

const askButton = (page: Page) => page.getByRole("button", { name: "Ask", exact: true });
const panel = (page: Page) => page.locator("#ask-panel");
const box = (page: Page) => page.getByRole("textbox", { name: "Your question" });

/** Remembers what the page sent, and answers with `reply`. */
function recorder(reply: (route: Route) => object = () => assistantAnswer()) {
  const sent: { question: string; screen: { name: string; made_on?: string } | null; previous_question: string | null }[] = [];
  return { sent, answer: (route: Route) => { sent.push(route.request().postDataJSON() as (typeof sent)[number]); return json(reply(route))(route); } };
}

test("a suggested question is answered with its figures and a link to the screen", async ({ page }) => {
  const { sent, answer } = recorder();
  await pretend(page, { "assistant/ask": answer });
  await page.goto("/track-record");
  await live(page);
  await askButton(page).click();
  await expect(box(page)).toBeFocused();
  await page.getByRole("button", { name: "Is LightGBM any good?" }).click();
  await expect(panel(page).locator(".answer")).toContainText("it could be luck");
  await expect(panel(page).locator(".evidence")).toContainText("$101.75");
  await expect(panel(page).getByRole("status")).toContainText("average miss of $86.96");
  await expect(panel(page).getByText("Data to 29 December 2026.")).toBeVisible();
  await expect(panel(page).getByText("The page shows data until")).toHaveCount(0);      // G15: same day, no note
  await expect(panel(page).locator(".ai-label")).toHaveCount(0);
  expect(sent).toEqual([{ question: "Is LightGBM any good?", screen: { name: "track-record" }, previous_question: null }]);
});

test("each screen has its own suggestions, and the chat stays when moving between them", async ({ page }) => {
  const { sent, answer } = recorder();
  await pretend(page, { "assistant/ask": answer });
  await page.goto("/forecasts?made=2026-12-21");
  await live(page);
  await askButton(page).click();
  await page.getByRole("button", { name: "Was this forecast right?" }).click();
  await expect(panel(page).locator(".answer")).toHaveCount(1);
  await page.getByRole("link", { name: "Monitoring" }).click();
  await expect(panel(page).locator(".answer")).toHaveCount(1);
  await expect(page.getByRole("button", { name: "What is drift?" })).toBeVisible();
  await box(page).fill("  and before that?  ");
  await page.keyboard.press("Enter");
  await expect(panel(page).locator(".exchanges > li")).toHaveCount(2);
  await expect(panel(page).locator(".exchanges h3").first()).toHaveText("and before that?");      // newest first
  await expect(box(page)).toHaveValue("");
  expect(sent).toEqual([
    { question: "Was this forecast right?", screen: { name: "forecasts", made_on: "2026-12-21" }, previous_question: null },
    { question: "and before that?", screen: { name: "monitoring" }, previous_question: "Was this forecast right?" }]);
});

test("G15 an answer about another day says so, and Reload fetches the page's data again", async ({ page }) => {
  let asked = 0;
  await pretend(page, {
    history: route => { asked += 1; return json(historyRows())(route); },
    "assistant/ask": json(assistantAnswer({ data_until: "2026-12-30" }))
  });
  await page.goto("/forecasts");
  await live(page);
  await askButton(page).click();
  await page.getByRole("button", { name: "What is the newest forecast?" }).click();
  await expect(panel(page).getByText("The page shows data until 29 December 2026. This answer uses 30 December 2026.")).toBeVisible();
  await page.getByRole("button", { name: "Reload the page's data" }).click();
  await expect.poll(() => asked).toBe(2);
  await expect(panel(page).locator(".answer")).toHaveCount(1);
});

test("old data is marked as out of date", async ({ page }) => {
  await pretend(page, { "assistant/ask": json(assistantAnswer({ data_until: "2026-12-22" })) });
  await page.goto("/forecasts");
  await askButton(page).click();
  await page.getByRole("button", { name: "What is the newest forecast?" }).click();
  await expect(panel(page).getByText("Data to 22 December 2026, out of date.")).toBeVisible();
});

test("G11 switched off: no button. An API without the assistant, or none at all: no button either", async ({ page, allowed }) => {
  allowed.push(FAILED_REQUEST);
  for (const status of [json({ enabled: false, ai: false }), json({ detail: "Not Found" }, 404), json({}, 500), json("hello")]) {
    await pretend(page, { "assistant/status": status });
    await page.goto("/forecasts");
    await live(page);
    await expect(askButton(page)).toHaveCount(0);
  }
});

test("while the server sleeps the panel says so", async ({ page }) => {
  await pretend(page, { "assistant/status": silence, "assistant/ask": silence });
  await page.goto("/monitoring");
  await askButton(page).click();
  await page.getByRole("button", { name: "What is drift?" }).click();
  await expect(panel(page).locator(".exchanges")).toContainText("Waking the server, this can take a minute");
  await expect(page.getByRole("button", { name: "Send" })).toBeDisabled();
});

test("waiting on a server that is awake", async ({ page }) => {
  await pretend(page, { "assistant/ask": silence });
  await page.goto("/monitoring");
  await live(page);
  await askButton(page).click();
  await page.getByRole("button", { name: "What is drift?" }).click();
  await expect(panel(page).locator(".exchanges")).toContainText("Looking up the figures");
});

test("a failed request can be tried again, and the rest of the page keeps working", async ({ page, allowed }) => {
  allowed.push(FAILED_REQUEST);
  const api = await pretend(page, { "assistant/ask": json({}, 500) });
  await page.goto("/forecasts");
  await live(page);
  await askButton(page).click();
  await page.getByRole("button", { name: "How sure is the model?" }).click();
  await expect(panel(page).getByText("There is no answer. The API answered with error 500.")).toBeVisible();
  await expect(page.locator("h1")).toHaveText("Gold on Wednesday 6 January 2027");
  api["assistant/ask"] = json({ hello: "there" });
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(panel(page).getByText("There is no answer. The assistant sent an answer that could not be read.")).toBeVisible();
  api["assistant/ask"] = json(assistantAnswer());
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(panel(page).locator(".answer")).toBeVisible();
});

test("a question that was not understood lists what can be answered, as buttons", async ({ page }) => {
  await pretend(page, { "assistant/ask": json(assistantAnswer({ status: "not_understood", answer: "I did not understand that.", evidence: [], data_until: null })) });
  await page.goto("/track-record");
  await askButton(page).click();
  await box(page).fill("qwerty");
  await page.getByRole("button", { name: "Send" }).click();
  await expect(panel(page).locator(".exchanges").getByRole("button")).toHaveCount(8);
  await expect(panel(page).getByText("Report a wrong answer")).toHaveCount(0);
});

test("AI answers carry a label, a resting AI is explained, and typed questions come with a privacy note", async ({ page }) => {
  const api = await pretend(page, { "assistant/status": json({ enabled: true, ai: true }), "assistant/ask": json(assistantAnswer({ source: "ai", opening: { lang: "hi", text: "जवाब आसान अंग्रेज़ी में है।" } })) });
  await page.goto("/track-record");
  await live(page);
  await askButton(page).click();
  await expect(panel(page).getByText("outside AI service")).toBeVisible();
  await box(page).fill("क्या मॉडल अच्छा है?");
  await page.keyboard.press("Enter");
  await expect(panel(page).locator(".ai-label")).toBeVisible();
  await expect(panel(page).locator('[lang="hi"]')).toHaveText("जवाब आसान अंग्रेज़ी में है।");
  api["assistant/ask"] = json(assistantAnswer({ note: "Simple answer: the AI is resting until tomorrow." }));
  await box(page).fill("Is it any good?");
  await page.keyboard.press("Enter");
  await expect(panel(page).getByText("Simple answer: the AI is resting until tomorrow.")).toBeVisible();
});

test("G12 HTML in an answer or a question shows as plain text, and links stay inside the dashboard", async ({ page }) => {
  const bad = "<img src=x onerror=alert(1)><b>bold</b>";
  await pretend(page, { "assistant/ask": json(assistantAnswer({ answer: bad, evidence: [{ title: bad, link: "https://evil.example", facts: [] }, { title: "Bad", link: "//evil.example", facts: [] }, { title: bad, link: "/forecasts", facts: [{ label: bad, value: bad }, { label: 5 }] }] })) });
  await page.goto("/forecasts");
  await askButton(page).click();
  await box(page).fill(bad);
  await page.keyboard.press("Enter");
  await expect(panel(page).locator(".answer")).toHaveText(bad);
  expect(await panel(page).locator("img, b").count()).toBe(0);
  await expect(panel(page).locator(".evidence")).toHaveCount(1);
});

test("Report a wrong answer opens a filled-in issue that the visitor sends", async ({ page }) => {
  await pretend(page);
  await page.goto("/track-record");
  await askButton(page).click();
  await page.getByRole("button", { name: "Could this be luck?" }).click();
  const link = page.getByRole("link", { name: "Report a wrong answer" });
  const address = new URL(await link.getAttribute("href") ?? "");
  expect(address.origin + address.pathname).toBe("https://github.com/rajparikh0903/commodity-forecaster/issues/new");
  expect(address.searchParams.get("body")).toContain("Question: Could this be luck?");
  await expect(link).toHaveAttribute("rel", /noopener/);
});

test("an empty question is not sent, and a long one is cut at 300 characters", async ({ page }) => {
  const { sent, answer } = recorder();
  await pretend(page, { "assistant/ask": answer });
  await page.goto("/forecasts");
  await askButton(page).click();
  await box(page).fill("   ");
  await page.keyboard.press("Enter");
  await expect(panel(page).locator(".exchanges > li")).toHaveCount(0);
  await box(page).clear();
  await box(page).pressSequentially("x".repeat(310), { delay: 0 });
  await page.keyboard.press("Enter");
  await expect(panel(page).locator(".answer")).toHaveCount(1);
  expect(sent.map(item => item.question.length)).toEqual([300]);
});

for (const width of [375, 1440]) {
  test(`keyboard at ${width}px: Escape closes, and focus returns to the button`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    await pretend(page);
    await page.goto("/forecasts");
    await live(page);
    await askButton(page).focus();
    await page.keyboard.press("Enter");
    await expect(width < 960 ? page.getByRole("heading", { name: "Ask about the forecasts" }) : box(page)).toBeFocused();
    if (width < 960) {      // over the whole screen, so the page behind cannot be reached
      await expect(page.getByRole("dialog", { name: "Ask about the forecasts" })).toBeVisible();
      for (let i = 0; i < 12; i += 1) {
        await page.keyboard.press("Tab");
        expect(await page.evaluate(() => document.activeElement?.closest(".page") === null)).toBe(true);
      }
    }
    await page.keyboard.press("Escape");
    await expect(panel(page)).toHaveCount(0);
    await expect(askButton(page)).toBeFocused();
  });
}

test("on a phone, following a link closes the panel. On a computer it stays", async ({ page }) => {
  await pretend(page);
  for (const [width, open] of [[375, 0], [1440, 1]] as const) {
    await page.setViewportSize({ width, height: 900 });
    await page.goto("/forecasts");
    await askButton(page).click();
    await page.getByRole("button", { name: "How sure is the model?" }).click();
    await page.getByRole("link", { name: "Open in Track record" }).click();
    await expect(page).toHaveURL(/track-record/);
    await expect(panel(page)).toHaveCount(open);
  }
});

const long = assistantAnswer({
  source: "ai", note: "Simple answer: the AI is resting until tomorrow.", data_until: "2026-12-22",
  opening: { lang: "gu", text: "જવાબ સરળ અંગ્રેજીમાં છે." }, evidence: [assistantAnswer().evidence[0], { title: "Forecast made on 13 November 2026", link: "/forecasts?made=2026-11-13", facts: [{ label: "Ensemble forecast, on trial", value: "$3,818.95" }, { label: "80% price range", value: "$3,457.27 to $3,671.13" }] }]
});
for (const screen of ["/forecasts", "/track-record", "/monitoring"]) {
  test(`U1 and U3 ${screen} with the panel: fits at every width, no accessibility errors`, async ({ page }) => {
    await pretend(page, { "assistant/ask": json(long) });
    await page.goto(screen);
    await live(page);
    await askButton(page).click();
    await box(page).fill("averyveryverylongwordwithoutanyspaces".repeat(3));
    await page.keyboard.press("Enter");
    await expect(panel(page).locator(".answer")).toBeVisible();
    for (const width of [320, 375, 768, 1024, 1280, 1366, 1440, 1920]) {
      await page.setViewportSize({ width, height: 900 });
      await page.waitForTimeout(50);
      const problems = await page.evaluate(() => {
        const found: string[] = [], view = document.documentElement, ask = document.getElementById("ask-panel");
        if (view.scrollWidth > view.clientWidth) found.push(`page ${view.scrollWidth}px wide`);
        if (!ask) return ["no panel"];
        if (ask.scrollWidth > ask.clientWidth) found.push(`panel content ${ask.scrollWidth}px in ${ask.clientWidth}px`);
        const edge = ask.getBoundingClientRect().left;
        if (edge > 0) for (const node of document.querySelectorAll("main *")) {
          const { right, width: size } = node.getBoundingClientRect();
          if (size && right > edge + 0.5 && !node.closest("svg, .visually-hidden")) found.push(`${node.className || node.tagName} is under the panel`);
        }
        return found;
      });
      expect(problems, `${width}px`).toEqual([]);
    }
    for (const width of [375, 1440]) {
      await page.setViewportSize({ width, height: 900 });
      const { violations } = await new AxeBuilder({ page }).options({ preload: false }).analyze();
      expect(violations.map(item => `${item.id}: ${item.nodes.map(node => node.target.join(" ")).join(", ")}`), `${width}px`).toEqual([]);
    }
  });
}

test("the panel also works with the saved copy", async ({ page, allowed }) => {
  allowed.push(FAILED_REQUEST);
  await pretend(page, { history: json({}, 500) });
  await page.goto("/forecasts");
  await askButton(page).click();
  await page.getByRole("button", { name: "What is the newest forecast?" }).click();
  await expect(panel(page).locator(".answer")).toBeVisible();
  expect(SAVED_HISTORY.at(-1)?.madeOn).toBe("2026-12-29");
});
