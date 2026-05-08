# -*- coding: utf-8 -*-
"""Statistics and export page."""
from __future__ import annotations

import warnings
warnings.filterwarnings("ignore", ".*Failed to disconnect.*")

from typing import Any, Dict, List

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QHBoxLayout, QLabel, QPushButton, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget, QHeaderView,
)

from scheduler.validate import summarize_schedule


class StatsPage(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.init_ui()

    def init_ui(self):
        l = QVBoxLayout(self)
        l.setContentsMargins(18, 16, 18, 16)
        l.setSpacing(10)
        header = QHBoxLayout()
        title_box = QVBoxLayout()
        title = QLabel("统计导出")
        title.setObjectName("PageTitle")
        desc = QLabel("查看每人班次次数，并导出当前排班。")
        desc.setObjectName("PageDesc")
        title_box.addWidget(title)
        title_box.addWidget(desc)
        header.addLayout(title_box)
        header.addStretch()
        btn = QPushButton("导出 Excel")
        btn.setObjectName("Warn")
        header.addWidget(btn)
        l.addLayout(header)
        self.stats_table = QTableWidget()
        self.stats_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.stats_table.verticalHeader().setVisible(False)
        self.stats_table.setAlternatingRowColors(True)
        l.addWidget(self.stats_table, 1)
        self._export_btn = btn

    def refresh(self, cfg: Dict[str, Any], export_callback):
        try: self._export_btn.clicked.disconnect()
        except RuntimeError: pass
        self._export_btn.clicked.connect(export_callback)

        sched = cfg.get('schedule') or {}
        rows = summarize_schedule(cfg, sched) if sched else []
        headers = ['姓名', '休', '白', '中', '晚', '天猫白', '天猫晚', '转班次数']
        self.stats_table.setRowCount(len(rows))
        self.stats_table.setColumnCount(len(headers))
        self.stats_table.setHorizontalHeaderLabels(headers)
        for r, row in enumerate(rows):
            for c, h in enumerate(headers):
                self.stats_table.setItem(r, c, QTableWidgetItem(str(row.get(h, ''))))
            self.stats_table.setRowHeight(r, 34)
