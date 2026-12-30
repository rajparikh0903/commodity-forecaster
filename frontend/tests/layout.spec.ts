import AxeBuilder from "@axe-core/playwright";
import type { Page } from "@playwright/test";
import { SAVED_HISTORY } from "../src/data/savedHistory.ts";
import { expect, FAILED_REQUEST, historyRows, json, MONITORING, pretend, test, type PretendApi } from "./pretend.ts";

const SCREENS = ["/forecasts", "/track-record", "/monitoring"];
const unsettled = json(historyRows(SAVED_HISTORY.map(day => ({ ...day, actual: null }))));
const STATES: Record<string, Partial<PretendApi>> = {
  full: {},
  empty: { history: unsettled, monitoring: json({ checks: [], last_retrain: null, range: { scored: 0, inside: 0 } }) },
  error: { history: json({}, 500), forecast: json({}, 500), monitoring: json({}, 500) }
};

async function open(page: Page, path: string, state: string) {
  await pretend(page, STATES[state]);
  await page.goto(path);
  await expect(page.locator(".data-state")).toContainText(state === "error" ? "unavailable" : "Live");
  await expect(page.locator("h1")).toBeVisible();
}

/** Things that stick out sideways, and texts that lie on top of each other. */
const layoutProblems = (page: Page) => page.evaluate(() => {
  const problems: string[] = [];
  const width = document.documentElement.clientWidth;
  if (document.documentElement.scrollWidth > width) problems.push(`page is ${document.documentElement.scrollWidth}px wide in a ${width}px window`);
  const boxes: { text: string; box: DOMRect; node: Element }[] = [];
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (walker.nextNode()) {
    const node = walker.currentNode, parent = node.parentElement;
    if (!parent || !node.textContent?.trim() || parent.closest(".visually-hidden, .skip-link, script, noscript")) continue;
    const list = parent.closest(".ledger-list");
    const range = document.createRange();
    range.selectNodeContents(node);
    for (const box of range.getClientRects()) {
      if (!box.width) continue;
      if (list) { const frame = list.getBoundingClientRect(); if (box.bottom > frame.bottom || box.top < frame.top) continue; }
      if (box.left < -0.5 || box.right > width + 0.5) problems.push(`"${node.textContent.slice(0, 40)}" is cut off`);
      boxes.push({ text: node.textContent.slice(0, 40), box, node: parent });
    }
  }
  for (const cell of document.querySelectorAll(".scale td.value")) {
    if (cell.textContent && cell.getBoundingClientRect().height > 1.9 * Number.parseFloat(getComputedStyle(cell).lineHeight)) problems.push(`"${cell.textContent}" is broken over two lines`);
  }
  const bar = document.querySelector(".top-bar");
  for (let i = 0; i < boxes.length; i += 1) for (let j = i + 1; j < boxes.length; j += 1) {
    const a = boxes[i], b = boxes[j];
    if (!a || !b || bar?.contains(a.node) !== bar?.contains(b.node)) continue;
    const across = Math.min(a.box.right, b.box.right) - Math.max(a.box.left, b.box.left), down = Math.min(a.box.bottom, b.box.bottom) - Math.max(a.box.top, b.box.top);
    if (across > 1 && down > 5) problems.push(`"${a.text}" and "${b.text}" overlap`);
  }
  return problems;
});

for (const state of Object.keys(STATES)) for (const path of SCREENS) {
  test(`U1 ${path} ${state}: fits at every width`, async ({ page, allowed }) => {
    if (state === "error") allowed.push(FAILED_REQUEST);
    await open(page, path, state);
    for (const width of [320, 375, 768, 1024, 1440, 1920]) {
      await page.setViewportSize({ width, height: 900 });
      await page.waitForTimeout(50);   // one redraw after the size change
      expect(await layoutProblems(page), `${width}px`).toEqual([]);
    }
  });

  // axe would download the font style sheets again to read them, which the pretend network does not serve.
  test(`U3 ${path} ${state}: no accessibility errors, contrast included`, async ({ page, allowed }) => {
    if (state === "error") allowed.push(FAILED_REQUEST);
    await open(page, path, state);
    for (const width of [375, 1440]) {
      await page.setViewportSize({ width, height: 900 });
      const { violations } = await new AxeBuilder({ page }).options({ preload: false }).analyze();
      expect(violations.map(item => `${item.id}: ${item.nodes.map(node => node.target.join(" ")).join(", ")}`), `${width}px`).toEqual([]);
    }
  });
}

for (const path of SCREENS) {
  test(`U2 ${path}: everything works with the keyboard, with a visible focus ring`, async ({ page }) => {
    await open(page, path, "full");
    await page.keyboard.press("Tab");
    await expect(page.locator(".skip-link")).toBeFocused();
    await page.keyboard.press("Enter");
    await expect(page.locator("#sheet")).toBeFocused();
    await page.evaluate(() => { document.getElementById("sheet")?.blur(); window.getSelection()?.removeAllRanges(); });
    await page.reload();
    await expect(page.locator(".data-state")).toContainText("Live");
    const expected = await page.evaluate(() => document.querySelectorAll('a[href]:not([tabindex="-1"]), button:not(:disabled)').length);
    const reached = new Set<string>();
    for (let index = 0; index < expected; index += 1) {
      await page.keyboard.press("Tab");
      const focus = await page.evaluate(() => {
        const node = document.activeElement as HTMLElement;
        const style = getComputedStyle(node), box = node.getBoundingClientRect();
        return { name: `${node.tagName} ${node.innerText} ${box.x} ${box.y + scrollY}`, ring: style.outlineStyle !== "none" && Number.parseFloat(style.outlineWidth) >= 2 };
      });
      expect(focus.ring, focus.name).toBe(true);
      reached.add(focus.name);
    }
    expect(reached.size).toBe(expected);
  });

  test(`U4 ${path}: nothing moves when reduced motion is on`, async ({ page }) => {
    await page.emulateMedia({ reducedMotion: "reduce" });
    await open(page, path, "full");
    const slow = await page.evaluate(() => [...document.querySelectorAll("*")].filter(node => {
      const style = getComputedStyle(node);
      return style.transitionDuration.split(",").some(time => Number.parseFloat(time) > 0.001) || style.animationName !== "none" || style.scrollBehavior === "smooth";
    }).length);
    expect(slow).toBe(0);
  });

  test(`U5 ${path}: readable at 200% zoom`, async ({ page }) => {
    // Zooming a 1280px window to 200% leaves a page 640 CSS pixels wide.
    await page.setViewportSize({ width: 640, height: 400 });
    await open(page, path, "full");
    expect(await layoutProblems(page)).toEqual([]);
  });

  test(`U5 ${path}: larger text from the browser settings still fits`, async ({ page }) => {
    await page.addInitScript(() => { document.addEventListener("DOMContentLoaded", () => { document.documentElement.style.fontSize = "24px"; }); });
    await open(page, path, "full");
    expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0);
  });
}

test("U5 the page works when the fonts do not load", async ({ page, allowed }) => {
  allowed.push(FAILED_REQUEST);
  await pretend(page, { monitoring: json(MONITORING) });
  await page.route(/fontshare\.com|googleapis\.com|gstatic\.com/, route => route.abort());
  await page.goto("/forecasts");
  await expect(page.locator("h1")).toHaveText("Gold on Wednesday 6 January 2027");
  expect(await layoutProblems(page)).toEqual([]);
});

test("F2 the page contacts only the project's API and the two font services", async ({ page }) => {
  const hosts = new Set<string>();
  page.on("request", request => hosts.add(new URL(request.url()).host));
  await pretend(page);
  for (const path of SCREENS) { await page.goto(path); await expect(page.locator(".data-state")).toContainText("Live"); }
  const free = ["localhost:4173", "commodity-forecaster-api.onrender.com", "api.fontshare.com", "cdn.fontshare.com", "fonts.googleapis.com", "fonts.gstatic.com"];
  expect([...hosts].filter(host => host && !free.includes(host))).toEqual([]);
});
