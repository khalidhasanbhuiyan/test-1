"""Read account attempt history without treating partial runs as complete."""
import json
from pathlib import Path


def load_attempts(file):
    path = Path(file)
    if not path.exists():
        return []
    attempts = {}
    with path.open("r", encoding="utf-8") as stream:
        for number, line in enumerate(stream, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError("Account history is damaged at line " + str(number)) from exc
            if not isinstance(row, dict) or not isinstance(row.get("run"), str) or not isinstance(row.get("status"), str):
                raise ValueError("Account history is invalid at line " + str(number))
            attempts[row["run"]] = {**attempts.get(row["run"], {}), **row}
    return list(attempts.values())


def needs_review(attempts):
    return [row for row in attempts if row.get("status") not in ("created", "reviewed")]


def final_worker_status(status, finished, exit_code):
    if not finished or exit_code != 0 or not isinstance(status, str) or not status:
        return "needs_review"
    return status
