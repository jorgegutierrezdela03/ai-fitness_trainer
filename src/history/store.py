"""SQLite store for generated routines. Each routine belongs to one user.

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
    completed_at TEXT,
    user_id TEXT
);
CREATE INDEX IF NOT EXISTS routines_day ON routines (day);
"""


@dataclass(frozen=True)
class Routine:
    id: str
    user_id: str
    created_at: datetime
    day: date
    model: str
    session_input: SessionGenerationInput
    plan: TrainingPlanLLM
    completed_at: datetime | None


def db_path_from_env() -> Path:
    return Path(os.getenv("HISTORY_DB_PATH") or DEFAULT_DB_PATH)


@contextmanager
def connect(path: Path, schema: str) -> Iterator[sqlite3.Connection]:
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    try:
        connection.executescript(schema)
        with connection:
            yield connection
    finally:
        connection.close()


class RoutineStore:
    def __init__(self, path: Path) -> None:
        self.path = path

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        with connect(self.path, SCHEMA) as connection:
            columns = {row["name"] for row in connection.execute("PRAGMA table_info(routines)")}
            if "user_id" not in columns:
                # Routines saved before accounts existed have no owner, so nobody sees them.
                connection.execute("ALTER TABLE routines ADD COLUMN user_id TEXT")
            connection.execute(
                "CREATE INDEX IF NOT EXISTS routines_user_day ON routines (user_id, day)"
            )
            yield connection

    @staticmethod
    def _routine(row: sqlite3.Row) -> Routine:
        return Routine(
            id=row["id"],
            user_id=row["user_id"],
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
        user_id: str,
        session_input: SessionGenerationInput,
        plan: TrainingPlanLLM,
        model: str,
        now: datetime | None = None,
        day: date | None = None,
    ) -> Routine:
        """Saves a routine on `day`, or on the day it was generated when `day` is omitted."""
        created_at = (now or datetime.now()).astimezone()
        routine = Routine(
            id=uuid.uuid4().hex,
            user_id=user_id,
            created_at=created_at,
            day=day or created_at.date(),
            model=model,
            session_input=session_input,
            plan=plan,
            completed_at=None,
        )
        with self._connect() as connection:
            connection.execute(
                "INSERT INTO routines (id, created_at, day, model, session_input, plan, user_id) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    routine.id,
                    created_at.isoformat(),
                    routine.day.isoformat(),
                    model,
                    session_input.model_dump_json(exclude_none=True),
                    plan.model_dump_json(exclude_none=True),
                    user_id,
                ),
            )
        return routine

    def get(self, user_id: str, routine_id: str) -> Routine | None:
        """A routine of this user. Another user's routine is reported as missing."""
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM routines WHERE id = ? AND user_id = ?", (routine_id, user_id)
            ).fetchone()
        return self._routine(row) if row else None

    def between(self, user_id: str, first: date, last: date) -> list[Routine]:
        """Routines of this user from `first` to `last`, both included, oldest first."""
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM routines WHERE user_id = ? AND day BETWEEN ? AND ? "
                "ORDER BY created_at",
                (user_id, first.isoformat(), last.isoformat()),
            ).fetchall()
        return [self._routine(row) for row in rows]

    def replace(
        self,
        user_id: str,
        routine_id: str,
        session_input: SessionGenerationInput,
        plan: TrainingPlanLLM,
        model: str,
        now: datetime | None = None,
    ) -> Routine | None:
        """Swaps the plan of a routine and keeps its day. A new plan starts as not completed."""
        created_at = (now or datetime.now()).astimezone().isoformat()
        with self._connect() as connection:
            cursor = connection.execute(
                "UPDATE routines SET created_at = ?, model = ?, session_input = ?, plan = ?, "
                "completed_at = NULL WHERE id = ? AND user_id = ?",
                (
                    created_at,
                    model,
                    session_input.model_dump_json(exclude_none=True),
                    plan.model_dump_json(exclude_none=True),
                    routine_id,
                    user_id,
                ),
            )
        return self.get(user_id, routine_id) if cursor.rowcount else None

    def set_completed(
        self, user_id: str, routine_id: str, completed: bool, now: datetime | None = None
    ) -> Routine | None:
        completed_at = (now or datetime.now()).astimezone().isoformat() if completed else None
        with self._connect() as connection:
            cursor = connection.execute(
                "UPDATE routines SET completed_at = ? WHERE id = ? AND user_id = ?",
                (completed_at, routine_id, user_id),
            )
        return self.get(user_id, routine_id) if cursor.rowcount else None
