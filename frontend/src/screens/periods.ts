export const PERIODS = [
  { id: "1m", label: "1 month", sessions: 22 }, { id: "2m", label: "2 months", sessions: 43 }, { id: "all", label: "All", sessions: null }
] as const;
export type PeriodId = (typeof PERIODS)[number]["id"];
export const sessionsIn = (id: PeriodId) => PERIODS.find(period => period.id === id)?.sessions ?? null;
