# -*- coding: utf-8 -*-
"""Background worker thread for schedule generation."""
from __future__ import annotations

from typing import Any, Dict

from PySide6.QtCore import QThread, Signal

from scheduler.engine import generate_schedule


class SchedulerWorker(QThread):
    progress = Signal(int, str, int)
    finished = Signal(dict)

    def __init__(self, cfg: Dict[str, Any]):
        super().__init__()
        self.cfg = cfg

    def cancel(self):
        self.requestInterruption()

    def run(self):
        result = generate_schedule(
            self.cfg,
            lambda p, m, r: self.progress.emit(p, m, r),
            lambda: self.isInterruptionRequested(),
        )
        self.finished.emit(result)
