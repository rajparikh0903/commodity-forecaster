import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, useLocation } from "react-router";
import { expect, test, vi } from "vitest";
import { ErrorBoundary } from "./ErrorBoundary.tsx";
import { Ledger, type LedgerEntry } from "./Ledger.tsx";
import { LineChart, linePath, type Plot } from "./LineChart.tsx";
import { Scale, type ScaleRow } from "./Scale.tsx";
import { niceTicks } from "./scaleMath.ts";
import { Segments } from "./Segments.tsx";
import { Placeholder, StateMessage } from "./StateMessage.tsx";

const left = (node: Element | null | undefined) => Number.parseFloat((node as HTMLElement).style.left);
const row = (change: Partial<ScaleRow> = {}): ScaleRow => ({ id: "lgbm", name: "LightGBM", marks: [{ tone: "lgbm", value: 110 }], from: 100, cells: ["110.00", "+10.00"], ...change });
const scale = (props: Partial<Parameters<typeof Scale>[0]> = {}) =>
  render(<Scale label="Prices" headings={["Model", "Forecast", "Miss"]} rows={[row()]} reference={{ value: 100, label: "Real price 100.00" }} {...props} />).container;

test("Scale puts marks, the reference and the line between them in order", () => {
  const box = scale({ domain: { low: 0, high: 200 } });
  expect(left(box.querySelector(".mark"))).toBeCloseTo(55);
  expect(left(box.querySelector(".reference"))).toBeCloseTo(50);
  const reach = box.querySelector<HTMLElement>(".reach");
  expect([left(reach), Number.parseFloat(reach?.style.width ?? "")]).toEqual([50, 5]);
  expect(screen.getByRole("table", { name: "Prices" })).toBeDefined();
  expect(screen.getByRole("rowheader", { name: "LightGBM" })).toBeDefined();
});

test("Scale keeps every value inside, with room at both ends", () => {
  const box = scale({ rows: [row({ spread: { low: 50, high: 170 } })] });
  const spread = box.querySelector<HTMLElement>(".spread");
  expect(left(spread)).toBeGreaterThan(0);
  expect(left(spread) + Number.parseFloat(spread?.style.width ?? "")).toBeLessThan(100);
});

test("Scale survives equal values and flips a label near the right edge", () => {
  const box = scale({ rows: [row({ marks: [{ tone: "lgbm", value: 100 }] })] });
  expect(left(box.querySelector(".mark"))).toBeCloseTo(50);
  const far = scale({ domain: { low: 0, high: 101 } });
  expect(far.querySelector<HTMLElement>(".reference-label")?.style.right).not.toBe("");
});

test("ticks are round, inside the ends, and never endless", () => {
  expect(niceTicks(3, 97, 5)).toEqual([20, 40, 60, 80]);
  expect(niceTicks(0, 1, 5).at(-1)).toBeCloseTo(1);
  expect(Object.is(niceTicks(-20, 50, 3).find(tick => tick === 0), 0)).toBe(true);   // not -0
  expect(niceTicks(5, 5, 4)).toEqual([]);
  expect(niceTicks(NaN, 5, 4)).toEqual([]);
  expect(niceTicks(-Infinity, Infinity, 4)).toEqual([]);
});

test("Segments marks the pressed option and reports a new one", async () => {
  const onChange = vi.fn();
  render(<Segments label="Show" options={[{ id: "a", label: "A" }, { id: "b", label: "B" }]} value="a" onChange={onChange} />);
  expect(screen.getByRole("button", { name: "A" }).getAttribute("aria-pressed")).toBe("true");
  await userEvent.click(screen.getByRole("button", { name: "B" }));
  expect(onChange).toHaveBeenCalledWith("b");
});

test("StateMessage shows its reason and its button", async () => {
  const onClick = vi.fn();
  render(<StateMessage urgent action={{ label: "Try again", onClick }}>No answer.</StateMessage>);
  expect(screen.getByRole("alert").textContent).toContain("No answer.");
  await userEvent.click(screen.getByRole("button", { name: "Try again" }));
  expect(onClick).toHaveBeenCalledOnce();
  render(<Placeholder rows={3} label="Loading" />);
  expect(screen.getByRole("status").textContent).toBe("Loading");
});

test("S9 a crash shows a message and a reload button", () => {
  vi.spyOn(console, "error").mockImplementation(() => undefined);
  const Broken = () => { throw new Error("made-up crash"); };
  render(<ErrorBoundary><Broken /></ErrorBoundary>);
  expect(screen.getByRole("heading").textContent).toBe("Something went wrong on this page");
  expect(screen.getByRole("button", { name: "Reload the page" })).toBeDefined();
});

const entries: LedgerEntry[] = ["c", "b", "a"].map(id => ({ id, to: `?open=${id}`, group: id === "a" ? "May" : "June", title: `Day ${id}`, figure: "1", note: "", side: "" }));
const Address = () => <output>{useLocation().search}</output>;
const ledger = (props: Partial<Parameters<typeof Ledger>[0]> = {}) => render(
  <MemoryRouter>
    <Ledger heading="List" filterLabel="Show" filters={[{ id: "all", label: "All" }]} filter="all" onFilter={() => undefined} summary="" entries={entries} currentId="c" emptyText="Nothing here." {...props} />
    <Address />
  </MemoryRouter>);

test("Ledger has one Tab stop, and the arrow keys move inside it", async () => {
  ledger();
  const stops = () => screen.getAllByRole("link").map(link => link.tabIndex);
  expect(stops()).toEqual([0, -1, -1]);
  screen.getByRole("link", { name: /Day c/ }).focus();
  await userEvent.keyboard("{ArrowDown}{ArrowDown}{ArrowDown}");
  expect(document.activeElement?.textContent).toContain("Day a");
  expect(stops()).toEqual([-1, -1, 0]);
  await userEvent.keyboard("{Home}{ArrowUp}");
  expect(document.activeElement?.textContent).toContain("Day c");
  await userEvent.keyboard("{End}{Enter}");
  expect(screen.getByRole("status").textContent).toBe("?open=a");
  expect(screen.getAllByRole("heading", { level: 3 }).map(node => node.textContent)).toEqual(["June", "May"]);
});

test("Ledger keeps a Tab stop when the open item is filtered out, and explains an empty list", () => {
  ledger({ currentId: "z" });
  expect(screen.getAllByRole("link")[0]?.tabIndex).toBe(0);
  ledger({ entries: [], reset: { label: "Show all", onClick: () => undefined } });
  expect(screen.getByText("Nothing here.")).toBeDefined();
  expect(screen.getByRole("button", { name: "Show all" })).toBeDefined();
});

test("LineChart reads the day under the pointer and opens it on a click", () => {
  const onPick = vi.fn();
  render(<LineChart start={10} end={20} values={[1, 2]} dateAt={index => `day ${index}`} ownDates={[]} label="Lines" onPick={onPick}
    readout={index => (index === null ? "none" : `at ${index}`)}>{() => null}</LineChart>);
  const chart = screen.getByRole("img", { name: "Lines" });
  fireEvent.pointerMove(chart, { clientX: 8 });
  expect(screen.getByText("at 10")).toBeDefined();
  fireEvent.pointerMove(chart, { clientX: 5000 });
  expect(screen.getByText("at 20")).toBeDefined();
  fireEvent.click(chart, { clientX: 8 });
  expect(onPick).toHaveBeenCalledWith(10);
  fireEvent.pointerLeave(chart);
  expect(screen.getByText("none")).toBeDefined();
});

test("a line breaks where a value is missing", () => {
  const plot = { x: (index: number) => index, y: (value: number) => value } as Plot;
  expect(linePath([{ index: 0, value: 1 }, { index: 1, value: null }, { index: 2, value: 3 }, { index: 3, value: 4 }], plot)).toBe("M0.0 1.0M2.0 3.0L3.0 4.0");
});
