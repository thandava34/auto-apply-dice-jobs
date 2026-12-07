"""Generate an inspectable diagnostics report without private job/message data."""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
from importlib import metadata
import json
import platform
from pathlib import Path
import sqlite3


_PACKAGES = ("selenium", "pandas", "openpyxl", "fastembed", "groq", "python-docx")


def _settings_summary(path: Path, product: str):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return {"readable": False}
    allowed = ("theme_mode", "resume_selection_mode", "send_mode", "email_provider")
    result = {"readable": True, "profile_count": len(data.get("resume_profiles") or [])}
    if product == "nvoids":
        result["profile_count"] = len(data.get("profiles") or [])
    for key in allowed:
        if key in data and isinstance(data[key], (str, int, float, bool)):
            result[key] = data[key]
    return result


def _state_counts(path: Path):
    if not path.exists():
        return {"available": False}
    try:
        connection = sqlite3.connect(str(path), timeout=2)
        try:
            connection.execute("PRAGMA query_only=ON")
            tables = {row[0] for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )}
            result = {"available": True}
            for table, column, label in (
                ("application_attempts", "outcome", "dice_outcomes"),
                ("outreach_messages", "status", "outreach_outcomes"),
                ("work_items", "phase", "checkpoint_phases"),
                ("export_tasks", "status", "export_statuses"),
            ):
                if table in tables:
                    rows = connection.execute(
                        f"SELECT {column},COUNT(*) FROM {table} GROUP BY {column}"
                    ).fetchall()
                    result[label] = {str(key or "unknown"): int(count) for key, count in rows}
            return result
        finally:
            connection.close()
    except (sqlite3.Error, OSError) as exc:
        return {"available": True, "read_error": type(exc).__name__}


def _workbook_summary(path: Path, status_column: str):
    if not path.exists():
        return {"available": False}
    try:
        from openpyxl import load_workbook
        book = load_workbook(path, read_only=True, data_only=True)
        try:
            rows = book.active.iter_rows(values_only=True)
            headers = list(next(rows, ()))
            index = headers.index(status_column) if status_column in headers else None
            counts, total = Counter(), 0
            for row in rows:
                if not any(value not in (None, "") for value in row):
                    continue
                total += 1
                if index is not None:
                    value = str(row[index] or "unknown").casefold()
                    # Only expose a normalized class, never a free-text reason.
                    category = next((name for name in (
                        "applied", "draft", "sent", "review", "failed", "skipped", "pending"
                    ) if name in value), "other")
                    counts[category] += 1
            return {"available": True, "row_count": total, "outcome_classes": dict(counts)}
        finally:
            book.close()
    except (OSError, ValueError, KeyError) as exc:
        return {"available": True, "read_error": type(exc).__name__}


def build_support_report(root="."):
    root = Path(root)
    packages = {}
    for name in _PACKAGES:
        try:
            packages[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            packages[name] = "not installed"
    return {
        "report_format": 1,
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "privacy": "Aggregates only: no credentials, paths, resume text, recipients, messages, job URLs, or raw logs.",
        "runtime": {
            "python": platform.python_version(),
            "system": platform.system(),
            "release": platform.release(),
            "packages": packages,
        },
        "configuration": {
            "dice": _settings_summary(root / "config" / "settings.json", "dice"),
            "nvoids": _settings_summary(root / "config" / "outreach_settings.json", "nvoids"),
        },
        "state": _state_counts(root / "data" / "bot_state.db"),
        "exports": {
            "dice_applied": _workbook_summary(root / "applied_jobs.xlsx", "Applied"),
            "dice_not_applied": _workbook_summary(root / "not_applied_jobs.xlsx", "Applied"),
            "nvoids": _workbook_summary(root / "data" / "outreach_jobs.xlsx", "Status"),
        },
    }


def write_support_report(destination, root="."):
    destination = Path(destination)
    destination.write_text(
        json.dumps(build_support_report(root), indent=2, sort_keys=True), encoding="utf-8"
    )
    return destination
