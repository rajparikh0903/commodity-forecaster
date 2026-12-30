import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import type { Page } from "@playwright/test";
import { SAVED_HISTORY } from "../src/data/savedHistory.ts";
import { expect, json, live, pretend, test } from "./pretend.ts";

// The page was approved before the assistant existed, so the two are compared with the assistant switched off.
const NO_ASSISTANT = { "assistant/status": json({ enabled: false, ai: false }) };

const approvedHtml = readFileSync(resolve(import.meta.dirname, "../forecasts-page.html"), "utf8");

/** Opens the approved page, with the same clock and the same answers, in a second tab. */
async function approvedPage(page: Page) {
  const other = await page.context().newPage();
  await pretend(other, NO_ASSISTANT);
  await other.route("http://approved.test/", route => route.fulfill({ contentType: "text/html", body: approvedHtml }));
  await other.goto("http://approved.test/");
  await live(other);
  return other;
}

const texts = (page: Page) => page.evaluate(() => {
  const read = (selector: string) => [...document.querySelectorAll<HTMLElement>(selector)].map(node => node.innerText.replace(/\s+/g, " ").trim());
  return {
    title: document.title, head: read(".sheet-head"), verdict: read(".verdict"), scale: read(".scale tr"), note: read(".scale-note"), readout: read(".readout"),
    legend: read(".legend li"), chart: [...document.querySelectorAll(".chart text")].map(node => node.textContent).sort(), label: document.querySelector(".chart svg")?.getAttribute("aria-label"),
    marks: [...document.querySelectorAll<HTMLElement>(".scale .mark, .scale .reference, .scale .spread, .scale .tick")].map(node => `${node.className} ${Number.parseFloat(node.style.left).toFixed(3)}`).sort(),
    line: document.querySelector(".chart .close-line")?.getAttribute("d"), disabled: [...document.querySelectorAll<HTMLButtonElement>(".steps button")].map(button => button.disabled)
  };
});

test("S1 text, numbers and marks match the approved page for all 83 forecasts", async ({ page }) => {
  test.setTimeout(120_000);
  await pretend(page, NO_ASSISTANT);
  await page.goto("/forecasts");
  await live(page);
  await expect(page.locator(".is-range")).toHaveCount(2);
  const approved = await approvedPage(page);
  const list = (tab: Page) => tab.locator(".ledger").evaluate(node => (node as HTMLElement).innerText.replace(/\s+/g, " "));
  expect(await list(page)).toBe(await list(approved));
  expect(SAVED_HISTORY).toHaveLength(83);
  for (const { madeOn } of SAVED_HISTORY) {
    await page.locator(`.entry[href*="made=${madeOn}"]`).evaluate(node => (node as HTMLElement).click());
    await approved.locator(`.entry[data-made="${madeOn}"]`).evaluate(node => (node as HTMLElement).click());
    await expect(page.locator(".entry[aria-current]")).toHaveAttribute("href", new RegExp(`made=${madeOn}`));
    await expect(approved.locator(".entry[aria-current]")).toHaveAttribute("data-made", madeOn);
    expect(await texts(page), madeOn).toEqual(await texts(approved));
  }
});

for (const width of [320, 375, 768, 1024, 1440, 1920]) {
  test(`S1 layout matches the approved page at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    await pretend(page, NO_ASSISTANT);
    const approved = await approvedPage(page);
    await approved.setViewportSize({ width, height: 900 });
    for (const made of ["2026-12-29", "2026-12-21", "2026-09-01"]) {
      await page.goto(`/forecasts?made=${made}&range=2m`);
      await live(page);
      await approved.goto(`http://approved.test/#made=${made}&show=all&range=2m`);
      await approved.reload();
      await live(approved);
      const boxes = (tab: Page) => tab.evaluate(() => [
        ".top-bar", ".wordmark", ".screens", ".data-state", ".ledger-head", ".ledger-list", ".entry", ".sheet", "h1", ".steps", ".verdict", ".scale", ".scale tr", ".scale .value", ".mark", ".chart-head", ".readout", ".chart svg", ".legend"
      ].map(selector => {
        const box = document.querySelector(selector)?.getBoundingClientRect();
        const style = getComputedStyle(document.querySelector(selector) ?? document.body);
        return [selector, ...[box?.x, box?.y, box?.width, box?.height].map(value => Math.round(value ?? -1)), style.color, style.backgroundColor, style.fontSize, style.fontWeight];
      }));
      expect(await boxes(page), made).toEqual(await boxes(approved));
    }
  });
}
