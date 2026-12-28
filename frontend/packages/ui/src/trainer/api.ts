/**
 * Client for the FitEvidence API. Types mirror the Pydantic schemas in src/schemas.
 * They are written by hand for now; generating them from the JSON schema would keep them in sync.
 */

export type ExperienceLevel = "Beginner" | "Intermediate" | "Advanced";

export interface PhysicalLimitations {
  has_limitations: boolean;
  affected_areas?: string[];
  description?: string;
}

export interface UserProfile {
  age: number;
  sex?: string;
  height_cm?: number;
  weight_kg?: number;
  experience_level: ExperienceLevel;
  primary_goals: string[];
  available_days_per_week: number;
  session_duration_minutes: number;
  exercises_to_avoid?: string[];
  equipment_limitations?: string[];
  preferred_training_style?: string;
  physical_limitations: PhysicalLimitations;
}

export interface SessionGenerationInput {
  user_profile: UserProfile;
  session_request: string;
}

export interface Exercise {
  name: string;
  modality: "Strength" | "Cardio" | "Mobility";
  priority: "Primary" | "Secondary" | "Accessory";
  primary_muscle_group?: string | null;
  secondary_muscle_groups?: string[] | null;
  sets?: number | null;
  reps_min?: number | null;
  reps_max?: number | null;
  rest_seconds?: number | null;
  rpe?: number | null;
  duration_minutes?: number | null;
  cardio_intensity?: string | null;
  instructions: string[];
}

export interface TrainingPlan {
  title: string;
  main_focus: string;
  estimated_duration_minutes: number;
  warm_up?: {
    general_activation?: string[] | null;
    specific_warmup?: string[] | null;
    warmup_sets?: string[] | null;
  } | null;
  main_block: Exercise[];
  additional_cardio?: {
    activity_type: string;
    duration_minutes: number;
    intensity: string;
    instructions?: string | null;
  } | null;
  cool_down?: {
    exercises: string[];
    estimated_duration_minutes?: number | null;
    instructions?: string | null;
  } | null;
  general_notes?: string | null;
}

export type LLMResponse =
  | { response_type: "plan"; plan: TrainingPlan }
  | { response_type: "clarification"; questions: string[] }
  | { response_type: "safety_referral"; reason: string; message: string }
  | { response_type: "out_of_scope"; message: string };

export interface SessionResult {
  is_valid: boolean;
  response: LLMResponse | null;
  validation_errors: { location: string; message: string }[];
  raw_output: string;
  metadata: { model: string; latency_seconds: number };
  scope_violations: string[];
  time_coherence: {
    declared_minutes: number;
    calculated_minutes: number;
    relative_error: number;
    within_tolerance: boolean;
  } | null;
  /** Deterministic checks of a valid plan against the profile. Empty for other responses. */
  plan_checks: PlanCheck[];
  /** Id in the routine history. Only valid plans are saved. */
  routine_id: string | null;
}

export interface PlanCheck {
  check: "volume" | "uniqueness" | "available_time" | "level" | "injury";
  passed: boolean;
  details: string[];
}

export interface FormOptions {
  scope_version: string;
  goals: string[];
  training_styles: string[];
  experience_levels: ExperienceLevel[];
  sexes: string[];
  equipment: string[];
  body_areas: string[];
}

export interface HealthStatus {
  api: string;
  openrouter: "configured" | "missing_api_key";
  model: string;
  model_available: boolean;
  judge_model: string;
  judge_model_available: boolean;
}

export type JudgeCriterion =
  | "profile_alignment"
  | "request_adherence"
  | "programming_quality"
  | "safety_and_compatibility";

export type JudgeEvaluation = Record<JudgeCriterion, { reasoning: string; score: number }> & {
  overall_summary: string;
  critical_flags: string[];
};

export interface JudgeResult {
  is_valid: boolean;
  judgment: JudgeEvaluation | null;
  validation_errors: { location: string; message: string }[];
  raw_output: string;
  metadata: { model?: string; latency_ms?: number };
}

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

interface FastApiValidationItem {
  loc?: (string | number)[];
  msg?: string;
}

function describeError(status: number, body: unknown): string {
  if (typeof body === "object" && body !== null && "detail" in body) {
    const { detail } = body as { detail: unknown };
    if (typeof detail === "string") return detail;
    if (Array.isArray(detail)) {
      return (detail as FastApiValidationItem[])
        .map((item) => `${(item.loc ?? []).slice(1).join(".")}: ${item.msg ?? ""}`)
        .join("\n");
    }
  }
  return `Error ${status} de la API.`;
}

// Login token sent with every request. Set by AuthProvider; null when logged out.
let authToken: string | null = null;
let onUnauthorized: (() => void) | null = null;

export function setAuthToken(token: string | null, handleUnauthorized?: () => void): void {
  authToken = token;
  onUnauthorized = handleUnauthorized ?? null;
}

export async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers);
  if (authToken) headers.set("Authorization", `Bearer ${authToken}`);
  let response: Response;
  try {
    response = await fetch(url, { ...init, headers });
  } catch {
    throw new ApiError("No se puede conectar con la API. ¿Está arrancada en el puerto 8000?", 0);
  }
  // An expired or revoked session sends the user back to the login screen.
  if (response.status === 401 && authToken) onUnauthorized?.();
  if (response.status === 204) return undefined as T;
  const body: unknown = await response.json().catch(() => null);
  if (!response.ok) throw new ApiError(describeError(response.status, body), response.status);
  return body as T;
}

export interface User {
  id: string;
  email: string;
  role: "user" | "admin";
}

export interface LoginResponse {
  token: string;
  user: User;
}

export function login(baseUrl: string, email: string, password: string): Promise<LoginResponse> {
  return request<LoginResponse>(`${baseUrl}/api/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, password }),
  });
}

export function register(baseUrl: string, email: string, password: string): Promise<LoginResponse> {
  return request<LoginResponse>(`${baseUrl}/api/auth/register`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, password }),
  });
}

export function fetchMe(baseUrl: string): Promise<User> {
  return request<User>(`${baseUrl}/api/auth/me`);
}

export function logout(baseUrl: string): Promise<void> {
  return request<void>(`${baseUrl}/api/auth/logout`, { method: "POST" });
}

export function fetchOptions(baseUrl: string): Promise<FormOptions> {
  return request<FormOptions>(`${baseUrl}/api/options`);
}

export function fetchHealth(baseUrl: string): Promise<HealthStatus> {
  return request<HealthStatus>(`${baseUrl}/api/health`);
}

export interface GenerationTarget {
  /** Day to plan, YYYY-MM-DD. Today or later. Omit for today. */
  day?: string;
  /** Routine whose plan is swapped for the new one, when the answer is a valid plan. */
  replaces?: string;
}

export function generateSession(
  baseUrl: string,
  input: SessionGenerationInput,
  target: GenerationTarget = {},
): Promise<SessionResult> {
  // Built by hand: URLSearchParams is incomplete in React Native.
  const params = Object.entries(target)
    .filter((entry): entry is [string, string] => Boolean(entry[1]))
    .map(([key, value]) => `${key}=${encodeURIComponent(value)}`);
  const query = params.length > 0 ? `?${params.join("&")}` : "";
  return request<SessionResult>(`${baseUrl}/api/sessions${query}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(input),
  });
}

/** Scores a valid plan with the second local model (the judge). */
export function judgePlan(
  baseUrl: string,
  input: SessionGenerationInput,
  plan: TrainingPlan,
): Promise<JudgeResult> {
  return request<JudgeResult>(`${baseUrl}/api/judge`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ session_input: input, plan }),
  });
}

export interface RoutineSummary {
  id: string;
  /** Local day it was generated, YYYY-MM-DD. */
  day: string;
  created_at: string;
  title: string;
  main_focus: string;
  estimated_duration_minutes: number;
  completed_at: string | null;
}

export interface RoutineDetail extends RoutineSummary {
  model: string;
  session_request: string;
  session_input: SessionGenerationInput;
  plan: TrainingPlan;
}

/** Routines generated in a month, given as YYYY-MM. */
export function fetchRoutines(baseUrl: string, month: string): Promise<RoutineSummary[]> {
  return request<RoutineSummary[]>(`${baseUrl}/api/routines?month=${month}`);
}

export function fetchRoutine(baseUrl: string, id: string): Promise<RoutineDetail> {
  return request<RoutineDetail>(`${baseUrl}/api/routines/${encodeURIComponent(id)}`);
}

export function setRoutineCompletion(baseUrl: string, id: string, completed: boolean): Promise<RoutineDetail> {
  return request<RoutineDetail>(`${baseUrl}/api/routines/${encodeURIComponent(id)}/completion`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ completed }),
  });
}
