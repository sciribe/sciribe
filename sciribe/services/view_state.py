"""Where the user left each document (PLAN.md §10.2: state/view_state.json),
by document ID. Kept outside the file, so switching views never marks a
document as edited. Today: the view (Word or LaTeX); the PDF panel and the
cursor follow in Phase 1, increment 7."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from sciribe.config.paths import state_dir

MAX_DOCUMENTS = 200  # the oldest are forgotten


class ViewState:
    def __init__(self, file: Path | None = None) -> None:
        self.file = file or state_dir() / "view_state.json"

    def _load(self) -> dict[str, dict]:
        try:
            data = json.loads(self.file.read_text("utf-8")).get("documents", {})
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError, AttributeError):
            return {}

    def get(self, document_id: str) -> dict[str, Any]:
        return dict(self._load().get(document_id, {}))

    def update(self, document_id: str, **values: Any) -> None:
        documents = self._load()
        entry = {**documents.pop(document_id, {}), **values}
        documents[document_id] = entry  # most recent last
        while len(documents) > MAX_DOCUMENTS:
            documents.pop(next(iter(documents)))
        self.file.parent.mkdir(parents=True, exist_ok=True)
        temp = self.file.with_suffix(".tmp")
        temp.write_text(json.dumps({"version": 1, "documents": documents}, indent=1), "utf-8")
        os.replace(temp, self.file)
