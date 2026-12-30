import { expect, test } from "vitest";
import { addSessions, isPastDay, isSession, newYorkToday, previousSession, sessionsBetween } from "./calendar.ts";

test("L3 accepts real days up to today", () => {
  for (const day of ["2026-12-30", "2024-02-29", "2000-01-01"]) expect(isPastDay(day, "2026-12-30")).toBe(true);
});

test("L3 refuses impossible, future and malformed days", () => {
  for (const day of ["2026-02-31", "2025-02-29", "9999-99-99", "2026-13-01", "2026-00-10", "2026-12-31", "9999-12-31", "0001-01-01", "2026-1-5", "today", "", null, undefined, 20261230]) {
    expect(isPastDay(day, "2026-12-30"), String(day)).toBe(false);
  }
});

test("L5 adds five sessions across New Year", () => expect(addSessions("2026-12-29", 5)).toBe("2027-01-06"));

test("L5 skips weekends and holidays, but not New Year's Eve", () => {
  for (const day of ["2026-12-26", "2026-12-27", "2026-12-25", "2027-01-01", "2027-03-26"]) expect(isSession(day), day).toBe(false);
  for (const day of ["2026-12-31", "2026-12-24", "2027-03-25", "2027-12-31"]) expect(isSession(day), day).toBe(true);
});

test("L5 moves a weekend holiday, except a Saturday New Year's Day", () => {
  expect(isSession("2027-07-05")).toBe(false);   // 4 July 2027 is a Sunday
  expect(isSession("2027-12-24")).toBe(false);   // 25 December 2027 is a Saturday
  expect(isSession("2021-12-31")).toBe(true);    // 1 January 2022 is a Saturday
});

test("counts sessions between days, and finds the one before", () => {
  expect(sessionsBetween("2026-12-23", "2026-12-28")).toBe(2);
  expect(sessionsBetween("2026-12-28", "2026-12-28")).toBe(0);
  expect(sessionsBetween("2026-12-28", "2026-12-23")).toBe(0);
  expect(previousSession("2026-12-28")).toBe("2026-12-24");
});

test("today is New York's day, not the visitor's", () => expect(newYorkToday()).toBe("2026-12-30"));
