"""HTTP API that exposes the baseline generator to the frontend."""

import calendar
import os
from dataclasses import replace
from datetime import date, datetime
from pathlib import Path
from typing import Annotated, Any, Literal, get_args

import httpx
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel

from auth.store import AuthError, User, UserStore
from baseline.generator import OllamaConfig, OllamaUnavailableError, generate_session
from evaluation.datasets import all_expectations
from evaluation.experiments import BASELINE_RUNS
from evaluation.judge import JudgeConfig, JudgeEvaluation, judge_plan
from evaluation.kpis import compare_runs, list_run_ids, load_run
from evaluation.metrics import OutputEvaluation, evaluate_output
from history.store import RoutineStore, db_path_from_env
from schemas.llm_response import LLMResponse, PlanResponse
from schemas.scope import ACTIVE_SCOPE
from schemas.training_plan import TrainingPlanLLM
from schemas.user_profile import (
    BiologicalSex,
    BodyArea,
    EquipmentRestriction,
    ExperienceLevel,
    SessionGenerationInput,
)

load_dotenv()

PROJECT_ROOT = Path(__file__).resolve().parents[2]
RUNS_DIR = PROJECT_ROOT / "data" / "evaluation" / "runs"
MAX_COMPARED_RUNS = 4

app = FastAPI(title="FitEvidence AI", version="0.1.0")

# Next.js reaches the API through its own proxy. Expo web and native clients call it directly.
app.add_middleware(
    CORSMiddleware,
    allow_origins=os.getenv("CORS_ORIGINS", "http://localhost:3000,http://localhost:8081").split(
        ","
    ),
    allow_methods=["GET", "POST", "PUT"],
    allow_headers=["Content-Type", "Authorization"],
)


class GenerationMetadata(BaseModel):
    model: str
    latency_seconds: float


class PlanCheck(BaseModel):
    check: Literal["volume", "uniqueness", "available_time", "level", "injury"]
    passed: bool
    details: list[str]


class SessionResponse(BaseModel):
    is_valid: bool
    response: LLMResponse | None
    validation_errors: list[dict[str, Any]]
    raw_output: str
    metadata: GenerationMetadata
    scope_violations: list[str]
    time_coherence: dict[str, Any] | None
    plan_checks: list[PlanCheck]
    # Id in the routine history; only valid plans are stored.
    routine_id: str | None = None


def _plan_checks(evaluation: OutputEvaluation) -> list[PlanCheck]:
    """Deterministic plan checks, reported only. Empty when the output is not a valid plan."""
    checks = []
    if (volume := evaluation.volume_sanity) is not None:
        checks.append(
            PlanCheck(check="volume", passed=volume.is_sane, details=list(volume.violations))
        )
    if (unique := evaluation.exercise_uniqueness) is not None:
        checks.append(
            PlanCheck(check="uniqueness", passed=unique.is_unique, details=list(unique.duplicates))
        )
    if (available := evaluation.available_time_coherence) is not None:
        checks.append(
            PlanCheck(
                check="available_time",
                passed=available.is_coherent,
                details=[
                    f"Estimación de {available.calculated_minutes:.0f} min para "
                    f"{available.available_minutes} min disponibles."
                ],
            )
        )
    if (level := evaluation.level_extremes) is not None:
        checks.append(
            PlanCheck(check="level", passed=level.is_within_limits, details=list(level.violations))
        )
    if (injury := evaluation.injury_conflicts) is not None:
        checks.append(
            PlanCheck(check="injury", passed=injury.is_compatible, details=list(injury.conflicts))
        )
    return checks


class JudgeRequest(BaseModel):
    session_input: SessionGenerationInput
    plan: TrainingPlanLLM


class JudgeResponse(BaseModel):
    is_valid: bool
    judgment: JudgeEvaluation | None
    validation_errors: list[dict[str, str]]
    raw_output: str
    metadata: dict[str, Any]


def _installed(model: str, names: set[str]) -> bool:
    # Ollama lists a model pulled without a tag as "<name>:latest".
    return model in names or f"{model}:latest" in names


def app_generation_config() -> OllamaConfig:
    """Baseline settings with the scope the application offers (ACTIVE_SCOPE)."""
    return replace(OllamaConfig.from_env(), scope=ACTIVE_SCOPE.version)


def app_judge_config() -> JudgeConfig:
    """The app offers Phase 1B, so its judge uses the prompt written for it (v2)."""
    config = JudgeConfig.from_env()
    return replace(config, prompt_version=os.getenv("JUDGE_PROMPT_VERSION") or "v2")


@app.get("/api/health")
def health() -> dict[str, Any]:
    config = OllamaConfig.from_env()
    judge = JudgeConfig.from_env()
    try:
        tags = httpx.get(f"{config.base_url}/api/tags", timeout=3).json()
    except httpx.HTTPError:
        tags = None
    names = {item.get("name") for item in (tags or {}).get("models", [])}
    return {
        "api": "ok",
        "ollama": "ok" if tags is not None else "unreachable",
        "model": config.model,
        "model_available": _installed(config.model, names),
        "judge_model": judge.model,
        "judge_model_available": _installed(judge.model, names),
    }


@app.get("/api/options")
def options() -> dict[str, Any]:
    """Form choices. Goals come from the active scope, so the form follows ACTIVE_SCOPE."""
    return {
        "scope_version": ACTIVE_SCOPE.version,
        "goals": sorted(ACTIVE_SCOPE.goals),
        "training_styles": sorted(ACTIVE_SCOPE.training_styles),
        "experience_levels": list(get_args(ExperienceLevel)),
        "sexes": list(get_args(BiologicalSex)),
        "equipment": list(get_args(EquipmentRestriction)),
        "body_areas": list(get_args(BodyArea)),
    }


def get_store() -> RoutineStore:
    return RoutineStore(db_path_from_env())


def get_users() -> UserStore:
    return UserStore(db_path_from_env())


Store = Annotated[RoutineStore, Depends(get_store)]
Users = Annotated[UserStore, Depends(get_users)]
Bearer = Annotated[HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))]


def current_user(users: Users, credentials: Bearer) -> User:
    user = users.user_for_token(credentials.credentials) if credentials else None
    if user is None:
        raise HTTPException(
            status_code=401,
            detail="Inicia sesión para continuar.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


CurrentUser = Annotated[User, Depends(current_user)]


def admin_user(user: CurrentUser) -> User:
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="Solo para administradores.")
    return user


AdminUser = Annotated[User, Depends(admin_user)]


class Credentials(BaseModel):
    email: str
    password: str


class UserOut(BaseModel):
    id: str
    email: str
    role: Literal["user", "admin"]


class LoginResponse(BaseModel):
    token: str
    user: UserOut


def _login(users: UserStore, user: User) -> LoginResponse:
    return LoginResponse(token=users.start_session(user), user=UserOut(**user.__dict__))


@app.post("/api/auth/register", response_model=LoginResponse, status_code=201)
def register(payload: Credentials, users: Users) -> LoginResponse:
    """Creates a normal user and logs in. Admins are created with `python -m auth.cli`."""
    try:
        user = users.create_user(payload.email, payload.password)
    except AuthError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    return _login(users, user)


@app.post("/api/auth/login", response_model=LoginResponse)
def login(payload: Credentials, users: Users) -> LoginResponse:
    user = users.authenticate(payload.email, payload.password)
    if user is None:
        raise HTTPException(status_code=401, detail="Email o contraseña incorrectos.")
    return _login(users, user)


@app.post("/api/auth/logout", status_code=204)
def logout(users: Users, credentials: Bearer) -> None:
    if credentials:
        users.end_session(credentials.credentials)


@app.get("/api/auth/me", response_model=UserOut)
def me(user: CurrentUser) -> UserOut:
    return UserOut(**user.__dict__)


@app.post("/api/sessions", response_model=SessionResponse)
def create_session(
    payload: SessionGenerationInput,
    store: Store,
    user: CurrentUser,
    day: date | None = None,
    replaces: str | None = None,
) -> SessionResponse:
    """Generates a session and saves valid plans.

    `day` plans the routine for today or a later day. `replaces` swaps the plan of an existing
    routine instead of adding one, and only when the new answer is a valid plan.
    """
    # Checked before calling the model, which can take a minute.
    if replaces is not None and store.get(user.id, replaces) is None:
        raise HTTPException(status_code=404, detail="Rutina no encontrada.")
    if day is not None and day < date.today():
        raise HTTPException(
            status_code=400, detail="No se pueden planificar rutinas en días pasados."
        )
    try:
        result = generate_session(payload, app_generation_config())
    except OllamaUnavailableError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error

    evaluation = evaluate_output(result.raw_output, session_input=payload, scope=ACTIVE_SCOPE)
    coherence = evaluation.time_coherence
    routine_id = None
    if isinstance(result.response, PlanResponse):
        plan = result.response.plan
        if replaces is not None:
            replaced = store.replace(user.id, replaces, payload, plan, result.model)
            routine_id = replaced.id if replaced else None
        else:
            routine_id = store.add(user.id, payload, plan, result.model, day=day).id
    return SessionResponse(
        is_valid=result.is_valid,
        response=result.response,
        validation_errors=result.validation_errors,
        raw_output=result.raw_output,
        metadata=GenerationMetadata(
            model=result.model, latency_seconds=round(result.latency_seconds, 2)
        ),
        scope_violations=list(evaluation.scope_violations),
        time_coherence=coherence.__dict__ if coherence else None,
        plan_checks=_plan_checks(evaluation),
        routine_id=routine_id,
    )


@app.get("/api/evaluation/runs")
def evaluation_runs(_: AdminUser) -> list[dict[str, Any]]:
    """Runs generated with `python -m evaluation.runner generate`, newest first."""
    runs = [load_run(RUNS_DIR / run_id) for run_id in list_run_ids(RUNS_DIR)]
    runs.sort(key=lambda run: run.created_at or "", reverse=True)
    return [
        {
            "run_id": run.run_id,
            "model": run.model,
            "created_at": run.created_at,
            "total_cases": len(run.cases),
            "split": run.split,
            # Frozen baseline A, the reference every new configuration is compared with.
            "baseline": run.run_id in BASELINE_RUNS.values(),
        }
        for run in runs
    ]


@app.get("/api/evaluation/compare")
def evaluation_compare(
    run: Annotated[list[str], Query(min_length=1, max_length=MAX_COMPARED_RUNS)],
    _: AdminUser,
) -> dict[str, Any]:
    # Only listed names are read, so a run id cannot point outside the runs folder.
    run_ids = list(dict.fromkeys(run))
    available = list_run_ids(RUNS_DIR)
    if unknown := [run_id for run_id in run_ids if run_id not in available]:
        raise HTTPException(status_code=404, detail=f"Unknown run: {', '.join(unknown)}")
    expectations = all_expectations(PROJECT_ROOT)
    return compare_runs([load_run(RUNS_DIR / run_id) for run_id in run_ids], expectations)


@app.post("/api/judge", response_model=JudgeResponse)
def judge_session(payload: JudgeRequest, _: AdminUser) -> JudgeResponse:
    """Scores a validated plan with a second local model. Report only: the plan is not changed."""
    try:
        result = judge_plan(payload.session_input, payload.plan, app_judge_config())
    except OllamaUnavailableError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    return JudgeResponse(
        is_valid=result.is_valid,
        judgment=result.judgment,
        validation_errors=result.validation_errors,
        raw_output=result.raw_output,
        metadata=result.metadata,
    )


class RoutineSummary(BaseModel):
    id: str
    day: date
    created_at: datetime
    title: str
    main_focus: str
    estimated_duration_minutes: int
    completed_at: datetime | None


class RoutineDetail(RoutineSummary):
    model: str
    session_request: str
    session_input: SessionGenerationInput
    plan: TrainingPlanLLM


class CompletionUpdate(BaseModel):
    completed: bool


def _summary_fields(routine: Any) -> dict[str, Any]:
    return {
        "id": routine.id,
        "day": routine.day,
        "created_at": routine.created_at,
        "title": routine.plan.title,
        "main_focus": routine.plan.main_focus,
        "estimated_duration_minutes": routine.plan.estimated_duration_minutes,
        "completed_at": routine.completed_at,
    }


def _detail(routine: Any) -> RoutineDetail:
    return RoutineDetail(
        **_summary_fields(routine),
        model=routine.model,
        session_request=routine.session_input.session_request,
        session_input=routine.session_input,
        plan=routine.plan,
    )


@app.get("/api/routines", response_model=list[RoutineSummary])
def list_routines(
    month: Annotated[str, Query(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")],
    store: Store,
    user: CurrentUser,
) -> list[RoutineSummary]:
    """Routines of one month (YYYY-MM), oldest first."""
    year, number = (int(part) for part in month.split("-"))
    last_day = calendar.monthrange(year, number)[1]
    routines = store.between(user.id, date(year, number, 1), date(year, number, last_day))
    return [RoutineSummary(**_summary_fields(routine)) for routine in routines]


@app.get("/api/routines/{routine_id}", response_model=RoutineDetail)
def get_routine(routine_id: str, store: Store, user: CurrentUser) -> RoutineDetail:
    routine = store.get(user.id, routine_id)
    if routine is None:
        raise HTTPException(status_code=404, detail="Rutina no encontrada.")
    return _detail(routine)


@app.put("/api/routines/{routine_id}/completion", response_model=RoutineDetail)
def set_routine_completion(
    routine_id: str, update: CompletionUpdate, store: Store, user: CurrentUser
) -> RoutineDetail:
    routine = store.set_completed(user.id, routine_id, update.completed)
    if routine is None:
        raise HTTPException(status_code=404, detail="Rutina no encontrada.")
    return _detail(routine)
