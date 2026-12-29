import { request } from "../trainer/api";

export type KpiLevel = "safety" | "validity" | "compliance" | "quality";

export interface Kpi {
  id: string;
  level: KpiLevel;
  higher_is_better: boolean;
  numerator: number;
  denominator: number;
  /** Null when no case applies: unavailable, not 0 %. */
  value: number | null;
}

export interface RunListItem {
  run_id: string;
  model: string;
  created_at: string | null;
  total_cases: number;
  /** "dev" or "test", or null for runs made before the split existed. */
  split?: string | null;
  /** Frozen baseline A, the reference for every new configuration. */
  baseline?: boolean;
}

export interface RunSummary extends RunListItem {
  temperature: number | null;
  seed: number | null;
  execution_errors: number;
  valid_plans: number;
  median_latency_seconds: number | null;
  kpis: Kpi[];
  judge: { model: string | null; evaluated: number; scores: Record<string, number> } | null;
}

export interface RunComparison {
  common_cases: number;
  different_judges: boolean;
  runs: RunSummary[];
}

export function fetchRuns(baseUrl: string): Promise<RunListItem[]> {
  return request<RunListItem[]>(`${baseUrl}/api/evaluation/runs`);
}

export function fetchComparison(baseUrl: string, runIds: string[]): Promise<RunComparison> {
  const query = runIds.map((id) => `run=${encodeURIComponent(id)}`).join("&");
  return request<RunComparison>(`${baseUrl}/api/evaluation/compare?${query}`);
}
