"""Private, local feedback used only to break close ATS resume ties."""
from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile
import threading


_LOCK = threading.RLock()


class ResumeSelectionFeedback:
    def __init__(self, path=None):
        self.path = Path(path) if path else Path(__file__).resolve().parents[1] / "data" / "ats_selection_feedback.json"

    def _read(self):
        try:
            value = json.loads(self.path.read_text(encoding="utf-8"))
            return value if isinstance(value, dict) else {}
        except (OSError, ValueError, TypeError):
            return {}

    @staticmethod
    def _key(role_family, file_hash):
        return f"{str(role_family or 'general')}::{str(file_hash or '')}"

    def score(self, role_family, file_hash):
        if not file_hash:
            return 0
        with _LOCK:
            row = self._read().get(self._key(role_family, file_hash), {})
        return max(-5, min(5, int(row.get("accepted", 0)) - int(row.get("rejected", 0))))

    def record(self, role_family, file_hash, accepted=True):
        """Record explicit user feedback without storing JD, path, or resume text."""
        if not file_hash:
            raise ValueError("A verified resume hash is required")
        with _LOCK:
            data = self._read()
            key = self._key(role_family, file_hash)
            row = data.setdefault(key, {"accepted": 0, "rejected": 0})
            field = "accepted" if accepted else "rejected"
            row[field] = int(row.get(field, 0)) + 1
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temporary = None
            try:
                with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=self.path.parent,
                                                 prefix=self.path.name, suffix=".tmp", delete=False) as handle:
                    temporary = handle.name
                    json.dump(data, handle, indent=2, sort_keys=True)
                    handle.flush()
                    os.fsync(handle.fileno())
                os.replace(temporary, self.path)
            finally:
                if temporary and os.path.exists(temporary):
                    os.unlink(temporary)


FEEDBACK = ResumeSelectionFeedback()
