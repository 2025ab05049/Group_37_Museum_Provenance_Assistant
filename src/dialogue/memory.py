import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from src.db.database import DEFAULT_DB_PATH, get_connection

ARTIFACT_ID_PATTERN = re.compile(r"\bART-\d{4}\b", re.IGNORECASE)


class DialogueMemory:
    """Manages multi-turn conversation history and active entity state in SQLite."""

    def __init__(self, db_path: str = DEFAULT_DB_PATH):
        self.db_path = db_path

    @staticmethod
    def extract_artifact_id(text: str) -> Optional[str]:
        match = ARTIFACT_ID_PATTERN.search(text or "")
        return match.group(0).upper() if match else None

    def get_active_artifact_id(self, session_id: str) -> Optional[str]:
        with get_connection(self.db_path) as conn:
            row = conn.execute(
                """
                SELECT active_artifact_id
                FROM conversation_turns
                WHERE session_id = ? AND active_artifact_id IS NOT NULL
                ORDER BY turn_id DESC
                LIMIT 1
                """,
                (session_id,),
            ).fetchone()
            return row["active_artifact_id"] if row else None

    def save_turn(
        self,
        session_id: str,
        role: str,
        message: str,
        active_artifact_id: Optional[str] = None,
        action_status: Optional[str] = None,
    ) -> None:
        detected = self.extract_artifact_id(message)
        resolved_artifact = detected or active_artifact_id or self.get_active_artifact_id(session_id)
        now = datetime.now(timezone.utc).isoformat()

        with get_connection(self.db_path) as conn:
            conn.execute(
                """
                INSERT INTO conversation_turns (
                    session_id, role, message, active_artifact_id, action_status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (session_id, role, message, resolved_artifact, action_status, now),
            )

    def get_history(self, session_id: str, limit: int = 10) -> List[Dict[str, Any]]:
        with get_connection(self.db_path) as conn:
            rows = conn.execute(
                """
                SELECT role, message, active_artifact_id, action_status, created_at
                FROM conversation_turns
                WHERE session_id = ?
                ORDER BY turn_id DESC
                LIMIT ?
                """,
                (session_id, limit),
            ).fetchall()
            return [dict(r) for r in reversed(rows)]

    def clear_session(self, session_id: str) -> None:
        with get_connection(self.db_path) as conn:
            conn.execute("DELETE FROM conversation_turns WHERE session_id = ?", (session_id,))
