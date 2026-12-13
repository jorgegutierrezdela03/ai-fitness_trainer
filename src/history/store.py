"""SQLite store for generated routines. Local and single-user: there are no accounts.

Only valid plans are stored, together with the input that produced them, so a routine can be
shown again exactly as it was generated. Dates use the local time of the machine.
"""

import os
import sqlite3
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from schemas.training_plan import TrainingPlanLLM
from schemas.user_profile import SessionGenerationInput

DEFAULT_DB_PATH = Path(__file__).resolve().parents[2] / "data" / "app" / "history.sqlite3"

SCHEMA = """
CREATE TABLE IF NOT EXISTS routines (
    id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    day TEXT NOT NULL,
    model TEXT NOT NULL,
    session_input TEXT NOT NULL,
    plan TEXT NOT NULL,
    completed_at TEXT
);
CREATE INDEX IF NOT EXISTS routines_day ON routines (day);
"""


@dataclass(frozen=True)
class Routine:
    id: str
    created_at: datetime
    day: date
    model: str
    session_input: SessionGenerationInput
    plan: TrainingPlanLLM
    completed_at: datetime | None


def db_path_from_env() -> Path:
    return Path(os.getenv("HISTORY_DB_PATH") or DEFAULT_DB_PATH)


class RoutineStore:
    def __init__(self, path: Path) -> None:
        self.path = path

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        try:
            connection.executescript(SCHEMA)
            with connection:
                yield connection
        finally:
            connection.close()

    @staticmethod
    def _routine(row: sqlite3.Row) -> Routine:
        return Routine(
            id=row["id"],
            created_at=datetime.fromisoformat(row["created_at"]),
            day=date.fromisoformat(row["day"]),
            model=row["model"],
            session_input=SessionGenerationInput.model_validate_json(row["session_input"]),
            plan=TrainingPlanLLM.model_validate_json(row["plan"]),
            completed_at=(
                datetime.fromisoformat(row["completed_at"]) if row["completed_at"] else None
            ),
        )

    def add(
        self,
        session_input: SessionGenerationInput,
        plan: TrainingPlanLLM,
        model: str,
        now: datetime | None = None,
    ) -> Routine:
        created_at = (now or datetime.now()).astimezone()
        routine = Routine(
            id=uuid.uuid4().hex,
            created_at=created_at,
            day=created_at.date(),
            model=model,
            session_input=session_input,
            plan=plan,
            completed_at=None,
        )
        with self._connect() as connection:
            connection.execute(
                "INSERT INTO routines VALUES (?, ?, ?, ?, ?, ?, NULL)",
                (
                    routine.id,
                    created_at.isoformat(),
                    routine.day.isoformat(),
                    model,
                    session_input.model_dump_json(exclude_none=True),
                    plan.model_dump_json(exclude_none=True),
                ),
            )
        return routine

    def get(self, routine_id: str) -> Routine | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM routines WHERE id = ?", (routine_id,)
            ).fetchone()
        return self._routine(row) if row else None

    def between(self, first: date, last: date) -> list[Routine]:
        """Routines generated from `first` to `last`, both included, oldest first."""
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM routines WHERE day BETWEEN ? AND ? ORDER BY created_at",
                (first.isoformat(), last.isoformat()),
            ).fetchall()
        return [self._routine(row) for row in rows]

    def set_completed(
        self, routine_id: str, completed: bool, now: datetime | None = None
    ) -> Routine | None:
        completed_at = (now or datetime.now()).astimezone().isoformat() if completed else None
        with self._connect() as connection:
            cursor = connection.execute(
                "UPDATE routines SET completed_at = ? WHERE id = ?", (completed_at, routine_id)
            )
        return self.get(routine_id) if cursor.rowcount else None
