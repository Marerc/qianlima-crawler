from __future__ import annotations

from datetime import datetime

ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    "idle": {"running"},
    "running": {"running", "stopping", "success", "failed", "stopped"},
    "stopping": {"stopping", "success", "failed", "stopped"},
    "success": {"running"},
    "failed": {"running"},
    "stopped": {"running"},
}


class RunRepository:
    def list_by_task(self, conn, task_id: int, limit: int = 20) -> list[dict]:
        rows = conn.execute(
            "SELECT * FROM runs WHERE task_id = ? ORDER BY id DESC LIMIT ?", (task_id, limit)
        ).fetchall()
        return [dict(row) for row in rows]

    def add_running(self, conn, task_id: int) -> int:
        now = datetime.now().isoformat(timespec="seconds")
        cursor = conn.execute(
            "INSERT INTO runs(task_id, started_at, status, stop_requested) VALUES(?, ?, ?, ?)",
            (task_id, now, "running", 0),
        )
        run_id = int(cursor.lastrowid)
        self.upsert_task_state(conn, task_id, "running", run_id, now)
        conn.commit()
        return run_id

    def finish(self, conn, run_id: int, status: str, message: str, new_count: int, downloaded_count: int) -> None:
        finished = datetime.now().isoformat(timespec="seconds")
        conn.execute(
            """
            UPDATE runs
            SET finished_at = ?, status = ?, message = ?, new_count = ?, downloaded_count = ?
            WHERE id = ?
            """,
            (finished, status, message, new_count, downloaded_count, run_id),
        )
        task_id = self.get_task_id_by_run(conn, run_id)
        if task_id is not None:
            self.upsert_task_state(conn, task_id, status, run_id, finished)
        conn.commit()

    def get_task_id_by_run(self, conn, run_id: int) -> int | None:
        row = conn.execute("SELECT task_id FROM runs WHERE id = ?", (run_id,)).fetchone()
        if not row:
            return None
        return int(row["task_id"])

    def list_unfinished_active_runs(self, conn) -> list[dict]:
        rows = conn.execute("""
            SELECT id, task_id, status
            FROM runs
            WHERE finished_at IS NULL
              AND status IN ('running', 'stopping')
            ORDER BY id DESC
            """).fetchall()
        return [dict(row) for row in rows]

    def find_running_run_id(self, conn, task_id: int) -> int | None:
        row = conn.execute(
            "SELECT id FROM runs WHERE task_id = ? AND status = ? ORDER BY id DESC LIMIT 1",
            (task_id, "running"),
        ).fetchone()
        if not row:
            return None
        return int(row["id"])

    def find_active_run_id(self, conn, task_id: int) -> int | None:
        task_state = self.get_task_state(conn, task_id)
        if task_state and task_state.get("status") in ("running", "stopping") and task_state.get("last_run_id"):
            return int(task_state["last_run_id"])

        row = conn.execute(
            """
            SELECT id
            FROM runs
            WHERE task_id = ?
              AND finished_at IS NULL
              AND status IN ('running', 'stopping')
            ORDER BY id DESC
            LIMIT 1
            """,
            (task_id,),
        ).fetchone()
        if not row:
            return None
        return int(row["id"])

    def request_stop(self, conn, run_id: int) -> None:
        conn.execute(
            """
            UPDATE runs
            SET stop_requested = 1,
                status = CASE WHEN status = 'running' THEN 'stopping' ELSE status END
            WHERE id = ?
            """,
            (run_id,),
        )

    def force_finish_if_unfinished(
        self,
        conn,
        run_id: int,
        status: str,
        message: str,
    ) -> bool:
        finished = datetime.now().isoformat(timespec="seconds")
        cursor = conn.execute(
            """
            UPDATE runs
            SET finished_at = ?, status = ?, message = ?
            WHERE id = ? AND finished_at IS NULL
            """,
            (finished, status, message, run_id),
        )
        changed = cursor.rowcount > 0
        if changed:
            task_id = self.get_task_id_by_run(conn, run_id)
            if task_id is not None:
                self.upsert_task_state(conn, task_id, status, run_id, finished)
        conn.commit()
        return changed

    def get_stop_requested(self, conn, run_id: int) -> bool:
        row = conn.execute("SELECT stop_requested FROM runs WHERE id = ?", (run_id,)).fetchone()
        return bool(row and row["stop_requested"])

    def get_task_state(self, conn, task_id: int) -> dict | None:
        row = conn.execute("SELECT status, last_run_id FROM task_state WHERE task_id = ?", (task_id,)).fetchone()
        return dict(row) if row else None

    def upsert_task_state(self, conn, task_id: int, status: str, last_run_id: int, updated_at: str) -> None:
        current = self.get_task_state(conn, task_id)
        current_status = current.get("status") if current else "idle"
        if not self._can_transition(current_status, status):
            return
        conn.execute(
            """
            INSERT INTO task_state(task_id, status, last_run_id, updated_at)
            VALUES(?, ?, ?, ?)
            ON CONFLICT(task_id) DO UPDATE SET status = excluded.status, last_run_id = excluded.last_run_id,
            updated_at = excluded.updated_at
            """,
            (task_id, status, last_run_id, updated_at),
        )

    def _can_transition(self, current: str, target: str) -> bool:
        if current == target:
            return True
        allowed = ALLOWED_TRANSITIONS.get(current, set())
        return target in allowed
