# -*- coding: utf-8 -*-
"""Overview page: schedule table, validation, manual editing."""
from __future__ import annotations

import json
import os
import warnings
from pathlib import Path
warnings.filterwarnings("ignore", ".*Failed to disconnect.*")

from typing import Any, Dict, List

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QComboBox, QFrame, QGridLayout, QHBoxLayout, QHeaderView, QLabel,
    QPushButton, QProgressBar, QSizePolicy, QSpinBox, QSplitter, QTableWidget,
    QTableWidgetItem, QTextEdit, QVBoxLayout, QWidget,
)

from scheduler.config import all_staff, month_days, normalize_config, weekday_cn
from scheduler.validate import validate_schedule, build_conflict_advice
from scheduler.config import SHIFT_OPTIONS

SHIFT_COLORS = {
    "白": "#e8f7ee", "中": "#fff5dc", "晚": "#e6f0ff",
    "天猫白": "#f0ecff", "天猫晚": "#e4f8fb", "休": "#f1f5f9",
}


def make_card(title: str = "") -> QFrame:
    card = QFrame()
    card.setObjectName("Card")
    lay = QVBoxLayout(card)
    lay.setContentsMargins(14, 12, 14, 12)
    lay.setSpacing(7)
    if title:
        lbl = QLabel(title)
        lbl.setObjectName("CardTitle")
        lay.addWidget(lbl)
    return card


class ScheduleTable(QTableWidget):
    editRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAlternatingRowColors(True)
        self.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectItems)
        self.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.horizontalHeader().setMinimumSectionSize(0)
        self.horizontalHeader().setDefaultAlignment(Qt.AlignmentFlag.AlignCenter)
        self.verticalHeader().setVisible(False)
        self.setShowGrid(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)


class OverviewPage(QWidget):
    scheduleEdited = Signal(dict)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._cfg: Dict[str, Any] = {}
        self._result: Dict[str, Any] = {}
        self._comboboxes: List[List[QComboBox | None]] = []
        self._ignore_changes = False
        self._summary_compact = False
        self.init_ui()

    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)

        top = QHBoxLayout(); top.setSpacing(12)
        title_col = QVBoxLayout(); title_col.setSpacing(2)
        t = QLabel("排班总览"); t.setObjectName("PageTitle")
        d = QLabel('生成、查看、校验当月客服排班。核心编辑统一放在「核心配置」。'); d.setObjectName("PageDesc")
        title_col.addWidget(t); title_col.addWidget(d)
        top.addLayout(title_col); top.addStretch()
        top.addWidget(QLabel("年份"))
        self.year_spin = QSpinBox(); self.year_spin.setRange(2000, 2100); self.year_spin.setFixedWidth(76)
        top.addWidget(self.year_spin)
        top.addWidget(QLabel("月份"))
        self.month_spin = QSpinBox(); self.month_spin.setRange(1, 12); self.month_spin.setFixedWidth(60)
        top.addWidget(self.month_spin)
        self.generate_btn = QPushButton("智能生成排班"); self.generate_btn.setObjectName("Primary")
        self.cancel_btn = QPushButton("取消生成"); self.cancel_btn.setObjectName("Danger"); self.cancel_btn.setEnabled(False)
        clear_sched = QPushButton("清空排班"); clear_sched.setObjectName("ToolButton")
        save = QPushButton("保存配置"); save.setObjectName("Success")
        exp = QPushButton("导出 Excel"); exp.setObjectName("Warn")
        top.addWidget(self.generate_btn); top.addWidget(self.cancel_btn); top.addWidget(clear_sched); top.addWidget(save); top.addWidget(exp)
        self._save_btn = save; self._export_btn = exp; self._clear_sched_btn = clear_sched
        layout.addLayout(top)

        self.progress = QProgressBar(); self.progress.setValue(0)
        self.progress.setTextVisible(True); self.progress.setFixedHeight(12)
        layout.addWidget(self.progress)

        self.summary_widget = QWidget()
        self.summary_widget.setMinimumHeight(72)
        self.summary_widget.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Ignored)
        summary_layout = QVBoxLayout(self.summary_widget)
        summary_layout.setContentsMargins(0, 0, 0, 0)
        summary_layout.setSpacing(10)

        self.compact_summary = QLabel()
        self.compact_summary.setObjectName("Hint")
        self.compact_summary.setWordWrap(True)
        compact_card = make_card("排班摘要")
        compact_card.setMinimumHeight(48)
        compact_card.layout().addWidget(self.compact_summary)
        self.compact_summary_card = compact_card
        self.compact_summary_card.hide()
        summary_layout.addWidget(self.compact_summary_card)

        self.summary_metrics_widget = QWidget()
        cards = QGridLayout(self.summary_metrics_widget)
        cards.setContentsMargins(0, 0, 0, 0)
        cards.setSpacing(10)
        self.card_staff   = _summary_card("0", "总客服人数"); cards.addWidget(self.card_staff, 0, 0)
        self.card_rest    = _summary_card("0 天", "每人月休"); cards.addWidget(self.card_rest, 0, 1)
        self.card_switch  = _summary_card("0 号", "半月调班日"); cards.addWidget(self.card_switch, 0, 2)
        self.card_status  = _summary_card("未生成", "校验状态"); cards.addWidget(self.card_status, 0, 3)
        for card in [self.card_staff, self.card_rest, self.card_switch, self.card_status]:
            card.setMinimumHeight(48)
            card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Ignored)
        for col in range(4):
            cards.setColumnStretch(col, 1)
        summary_layout.addWidget(self.summary_metrics_widget)

        self.summary_details_widget = QWidget()
        cards2 = QGridLayout(self.summary_details_widget)
        cards2.setContentsMargins(0, 0, 0, 0)
        cards2.setSpacing(10)
        self.personnel_text = QLabel(); self.personnel_text.setWordWrap(True)
        self.fixed_text = QLabel(); self.fixed_text.setWordWrap(True)
        self.rule_text = QLabel(); self.rule_text.setWordWrap(True)
        self.strategy_text = QLabel(); self.strategy_text.setWordWrap(True)
        for text_label in [self.personnel_text, self.fixed_text, self.rule_text, self.strategy_text]:
            text_label.setMinimumHeight(0)
            text_label.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
            text_label.setSizePolicy(
                QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Ignored)
        self.summary_detail_cards = []
        for i, (title, widget) in enumerate([
            ("人员配置", self.personnel_text),
            ("指定休息", self.fixed_text),
            ("核心规则", self.rule_text),
            ("调班策略", self.strategy_text),
        ]):
            card = make_card(title)
            card.layout().setContentsMargins(12, 9, 12, 9)
            card.layout().setSpacing(5)
            card.layout().addWidget(widget)
            card.setMinimumHeight(64)
            card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Ignored)
            cards2.addWidget(card, 0, i)
            self.summary_detail_cards.append(card)
        for col in range(4):
            cards2.setColumnStretch(col, 1)
        summary_layout.addWidget(self.summary_details_widget)

        table_card = make_card("排班结果")
        self.schedule_table = ScheduleTable()
        table_card.layout().addWidget(self.schedule_table)
        self.legend = QLabel(
            "<span style='background:#dcfce7;color:#166534;padding:2px 6px;border-radius:3px;'>白班</span>"
            "&nbsp;<span style='background:#fef3c7;color:#854d0e;padding:2px 6px;border-radius:3px;'>中班</span>"
            "&nbsp;<span style='background:#dbeafe;color:#1e40af;padding:2px 6px;border-radius:3px;'>晚班</span>"
            "&nbsp;<span style='background:#ede9fe;color:#5b21b6;padding:2px 6px;border-radius:3px;'>天猫白</span>"
            "&nbsp;<span style='background:#e0f2fe;color:#0c4a6e;padding:2px 6px;border-radius:3px;'>天猫晚</span>"
            "&nbsp;<span style='background:#f3f4f6;color:#6b7280;padding:2px 6px;border-radius:3px;'>休息</span>"
        )
        self.legend.setObjectName("Hint")
        table_card.layout().addWidget(self.legend)

        edit_bar = QHBoxLayout(); edit_bar.setContentsMargins(0, 4, 0, 0)
        self.manual_edit_btn = QPushButton("保存手动调整"); self.manual_edit_btn.setObjectName("Warn")
        self.revert_edit_btn = QPushButton("撤销手动调整"); self.revert_edit_btn.setEnabled(False)
        self.manual_edit_hint = QLabel(""); self.manual_edit_hint.setObjectName("Hint")
        edit_bar.addWidget(self.manual_edit_hint); edit_bar.addStretch()
        edit_bar.addWidget(self.revert_edit_btn); edit_bar.addWidget(self.manual_edit_btn)
        table_card.layout().addLayout(edit_bar)

        validation_card = make_card("校验结果")
        self.validation_text = QTextEdit(); self.validation_text.setReadOnly(True)
        validation_card.layout().addWidget(self.validation_text)

        advice_card = make_card("调整建议")
        self.advice_text = QTextEdit(); self.advice_text.setReadOnly(True)
        self.advice_text.setObjectName("AdviceBox")
        advice_card.layout().addWidget(self.advice_text)

        bottom_widget = QWidget()
        bottom_row = QHBoxLayout(bottom_widget); bottom_row.setContentsMargins(0, 0, 0, 0)
        bottom_row.setSpacing(10)
        bottom_row.addWidget(validation_card)
        bottom_row.addWidget(advice_card)

        self.splitter = QSplitter(Qt.Orientation.Vertical)
        self.splitter.addWidget(table_card)
        self.splitter.addWidget(bottom_widget)
        self.splitter.setStretchFactor(0, 3)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setChildrenCollapsible(False)
        self.splitter.splitterMoved.connect(lambda: self._auto_save())

        self.main_splitter = QSplitter(Qt.Orientation.Vertical)
        self.main_splitter.addWidget(self.summary_widget)
        self.main_splitter.addWidget(self.splitter)
        self.main_splitter.setStretchFactor(0, 1)
        self.main_splitter.setStretchFactor(1, 4)
        self.main_splitter.setChildrenCollapsible(False)
        self.main_splitter.setCollapsible(0, False)
        self.main_splitter.setCollapsible(1, False)
        self.main_splitter.splitterMoved.connect(self._on_main_splitter_moved)
        layout.addWidget(self.main_splitter, 1)

    def refresh(self, cfg: Dict[str, Any], result: Dict[str, Any],
                collect_callback, save_callback, generate_callback,
                cancel_callback, export_callback, clear_schedule_callback=None):
        self._cfg = normalize_config(cfg)
        self._result = result
        self._ignore_changes = True

        self.year_spin.setValue(int(self._cfg.get("year", 2025)))
        self.month_spin.setValue(int(self._cfg.get("month", 6)))

        try: self.generate_btn.clicked.disconnect()
        except RuntimeError: pass
        self.generate_btn.clicked.connect(generate_callback)
        try: self.cancel_btn.clicked.disconnect()
        except RuntimeError: pass
        self.cancel_btn.clicked.connect(cancel_callback)
        try: self._save_btn.clicked.disconnect()
        except RuntimeError: pass
        self._save_btn.clicked.connect(save_callback)
        try: self._export_btn.clicked.disconnect()
        except RuntimeError: pass
        self._export_btn.clicked.connect(export_callback)
        if clear_schedule_callback:
            try: self._clear_sched_btn.clicked.disconnect()
            except RuntimeError: pass
            self._clear_sched_btn.clicked.connect(clear_schedule_callback)
        try: self.manual_edit_btn.clicked.disconnect()
        except RuntimeError: pass
        self.manual_edit_btn.clicked.connect(lambda: self._save_manual_edits(save_callback))
        try: self.revert_edit_btn.clicked.disconnect()
        except RuntimeError: pass
        self.revert_edit_btn.clicked.connect(lambda: self._revert_edits())

        self.card_staff.value_label.setText(str(len(all_staff(self._cfg))))
        self.card_rest.value_label.setText(f"{self._cfg.get('monthly_rest_days')} 天")
        self.card_switch.value_label.setText(f"{self._cfg.get('switch_day')} 号")
        val = self._result.get("validation") if self._result else None
        status_text = "通过" if (val and not val.get("errors")) else ("需检查" if val else "未生成")
        self.card_status.value_label.setText(status_text)
        status_colors = {"通过": "#065f46", "需检查": "#92400e", "未生成": "#6b7280"}
        self.card_status.value_label.setStyleSheet(
            f"font-size: 20px; font-weight: 900; color: {status_colors.get(status_text, '#24364b')};")

        self._refresh_summary_text()

        self._refresh_schedule_table()
        saved_main_sizes = self._cfg.get("_overview_splitter_sizes")
        if saved_main_sizes and len(saved_main_sizes) == 2:
            self.main_splitter.setSizes(saved_main_sizes)
            self._sync_summary_density(saved_main_sizes[0])
        saved_sizes = self._cfg.get("_splitter_sizes")
        if saved_sizes and len(saved_sizes) == 2:
            self.splitter.setSizes(saved_sizes)
        self._ignore_changes = False

    def _rule_state_text(self, rid):
        for r in self._cfg.get('rule_priority', []):
            if r.get('id') == rid:
                return f"{'启用' if r.get('enabled') else '关闭'} / {r.get('level')} / 强度{r.get('strength')}"
        return "未启用"

    def _on_main_splitter_moved(self, pos, index):
        sizes = self.main_splitter.sizes()
        if sizes:
            self._sync_summary_density(sizes[0])
        self._auto_save()

    def _sync_summary_density(self, summary_height: int):
        compact = summary_height < 128
        if compact != self._summary_compact:
            self._summary_compact = compact
            self.compact_summary_card.setVisible(compact)
            self.summary_metrics_widget.setVisible(not compact)
            self.summary_details_widget.setVisible(not compact)
            self._refresh_summary_text()

    def _refresh_summary_text(self):
        pdd = self._cfg.get('pdd_staff', [])
        tmall = self._cfg.get('tmall_staff', [])
        cover = self._cfg.get('tmall_cover_staff', [])
        fixed = self._cfg.get('fixed_rest', {})
        from scheduler.config import days_to_text

        if self._summary_compact:
            fixed_items = [f"{n}:{days_to_text(ds)}" for n, ds in fixed.items()]
            if len(fixed_items) > 3:
                fixed_items = fixed_items[:3] + [f"等{len(fixed)}人"]
            compact_fixed = "无指定休息" if not fixed else "；".join(fixed_items)
            self.compact_summary.setText(
                f"人员 {len(all_staff(self._cfg))} 人 ｜ 月休 {self._cfg.get('monthly_rest_days')} 天 ｜ "
                f"调班 {self._cfg.get('switch_day')} 号 ｜ {compact_fixed} ｜ "
                f"间隔 {self._cfg.get('rest_gap_min')}~{self._cfg.get('rest_gap_max')} 天 ｜ "
                f"连续≤{self._cfg.get('max_consecutive_work')} / 上限{self._cfg.get('max_consecutive_absolute_limit', 9)}")
            self.personnel_text.setText(
                f"拼多多{len(pdd)}人：{', '.join(pdd)} ｜ 天猫{len(tmall)}人：{', '.join(tmall)} ｜ "
                f"补班：{', '.join(cover) or '无'} ｜ 主管：{self._cfg.get('supervisor_name')}")
            self.fixed_text.setText("暂无指定休息" if not fixed else " ｜ ".join(fixed_items))
            self.rule_text.setText(
                f"天猫1白1晚；拼多多4人=2白2晚、3人=白中晚；月休{self._cfg.get('monthly_rest_days')}天；"
                f"间隔{self._cfg.get('rest_gap_min')}~{self._cfg.get('rest_gap_max')}天；"
                f"连续≤{self._cfg.get('max_consecutive_work')} / 上限{self._cfg.get('max_consecutive_absolute_limit', 9)}")
            self.strategy_text.setText(
                f"拼多多：{self._rule_state_text('pdd_half_rotation')} ｜ "
                f"天猫：{self._rule_state_text('tmall_half_rotation')} ｜ "
                f"晚转白：{self._rule_state_text('forbid_late_to_early')}")
            return

        self.personnel_text.setText(
            f"拼多多 {len(pdd)} 人：{', '.join(pdd)} ｜ 天猫 {len(tmall)} 人：{', '.join(tmall)} ｜ "
            f"补班：{', '.join(cover) or '无'} ｜ 主管：{self._cfg.get('supervisor_name')}")
        fixed_items = [f"{n}: {days_to_text(ds)}" for n, ds in fixed.items()]
        if len(fixed_items) > 4:
            fixed_items = fixed_items[:4] + [f"等 {len(fixed)} 人"]
        self.fixed_text.setText("暂无指定休息" if not fixed else " ｜ ".join(fixed_items))
        self.rule_text.setText(
            f"天猫 1白1晚 ｜ 拼多多 4人=2白2晚 / 3人=白中晚 ｜ 月休 {self._cfg.get('monthly_rest_days')} 天 ｜ "
            f"间隔 {self._cfg.get('rest_gap_min')}~{self._cfg.get('rest_gap_max')} 天 ｜ "
            f"连续≤{self._cfg.get('max_consecutive_work')} / 上限 {self._cfg.get('max_consecutive_absolute_limit', 9)}")
        self.strategy_text.setText(
            f"拼多多：{self._rule_state_text('pdd_half_rotation')} ｜ "
            f"天猫：{self._rule_state_text('tmall_half_rotation')} ｜ "
            f"晚转白：{self._rule_state_text('forbid_late_to_early')}")

    def _refresh_schedule_table(self):
        sched = self._cfg.get('schedule') or (self._result.get('schedule') if self._result else {}) or {}
        staff = all_staff(self._cfg) + (
            [self._cfg.get('supervisor_name', '客服主管')]
            if self._cfg.get('supervisor_name', '客服主管') in sched else [])
        y, m = int(self._cfg.get('year', 2025)), int(self._cfg.get('month', 6))
        md = month_days(y, m)
        self.schedule_table.clear()
        self.schedule_table.setRowCount(len(staff))
        self.schedule_table.setColumnCount(md + 1)
        self.schedule_table.verticalHeader().setSectionResizeMode(QHeaderView.Stretch)
        headers = ["客服姓名"] + [f"{d}\n({weekday_cn(y, m, d)})" for d in range(1, md + 1)]
        self.schedule_table.setHorizontalHeaderLabels(headers)
        hh = self.schedule_table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        for col in range(1, md + 1):
            hh.setSectionResizeMode(col, QHeaderView.Stretch)
        self._comboboxes = []

        for r, n in enumerate(staff):
            name_item = QTableWidgetItem(n)
            name_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.schedule_table.setItem(r, 0, name_item)
            row_cbs = []
            for d in range(1, md + 1):
                sh = sched.get(n, {}).get(str(d), "")
                cb = QComboBox()
                cb.addItems(SHIFT_OPTIONS)
                cb.setCurrentText(sh)
                cb.setProperty("shift_type", sh)
                cb.setStyleSheet(
                    "QComboBox { background: %s; border: 1px solid rgba(15,23,42,0.05); border-radius: 0px; padding: 2px 4px; font-size: 11px; text-align: center; }"
                    "QComboBox::drop-down { width: 0px; border: none; }"
                    "QComboBox::down-arrow { image: none; width: 0px; height: 0px; }"
                    "QComboBox QAbstractItemView { min-width: 60px; font-size: 11px; }"
                    "QComboBox::item { text-align: center; background: #ffffff; color: #24364b; }"
                    "QComboBox::item:selected { background: #dbeafe; color: #1d4ed8; }"
                    "QComboBox QAbstractItemView { show-decoration-selected: 0; }"
                "QComboBox::indicator { width: 0px; height: 0px; }"
                "QComboBox QAbstractItemView::indicator { width: 0px; height: 0px; }"
                    % SHIFT_COLORS.get(sh, '#ffffff'))
                cb.currentTextChanged.connect(
                    lambda text, r0=r, d0=d, cb0=cb: self._on_cell_edited(r0, d0, cb0, text))
                self.schedule_table.setCellWidget(r, d, cb)
                row_cbs.append(cb)
            self._comboboxes.append(row_cbs)

        val = self._result.get('validation') if self._result else None
        if val:
            parts = []
            if val.get('errors'): parts.append("【错误】\n" + "\n".join(val['errors']))
            if val.get('warnings'): parts.append("【提示】\n" + "\n".join(val['warnings']))
            if val.get('infos'): parts.append("【信息】\n" + "\n".join(val['infos']))
            stats = self._result.get('stats') or {}
            if stats: parts.append("【搜索统计】\n" + "\n".join(f"{k}: {v}" for k, v in stats.items()))
            self.validation_text.setPlainText("\n\n".join(parts))
        else:
            self.validation_text.setPlainText("尚未生成排班。")

        if val:
            advice = build_conflict_advice(self._cfg, val)
            self.advice_text.setPlainText("\n".join(f"• {a}" for a in advice) if advice else "无调整建议，排班满足所有规则。")

    def _on_cell_edited(self, row: int, day: int, cb: QComboBox, new_text: str):
        if self._ignore_changes: return
        sched = self._cfg.get('schedule') or (self._result.get('schedule') if self._result else {}) or {}
        staff_list = all_staff(self._cfg)
        name = staff_list[row] if row < len(staff_list) else None
        if not name: return
        if name not in sched:
            sched[name] = {str(d): "" for d in range(1, len(self._comboboxes[row]) + 1)}
        sched[name][str(day)] = new_text
        val = validate_schedule(self._cfg, sched)
        errors = val.get("errors", [])
        if any(f"{name} {day}号" in e for e in errors):
            cb.setStyleSheet(
                "QComboBox { background: #fee2e2; border: 1px solid #fca5a5; font-size: 11px; padding: 2px 4px; text-align: center; }"
                "QComboBox::drop-down { width: 0px; border: none; }"
                "QComboBox::down-arrow { image: none; width: 0px; height: 0px; }"
                "QComboBox QAbstractItemView { min-width: 60px; font-size: 11px; }"
                "QComboBox::item { text-align: center; background: #ffffff; color: #24364b; }"
                "QComboBox::item:selected { background: #dbeafe; color: #1d4ed8; }"
                "QComboBox QAbstractItemView { show-decoration-selected: 0; }"
                "QComboBox::indicator { width: 0px; height: 0px; }"
                "QComboBox QAbstractItemView::indicator { width: 0px; height: 0px; }")
            cb.setProperty("shift_type", "error")
            self.manual_edit_hint.setText(f"⚠ {name} 第{day}号冲突")
        else:
            cb.setStyleSheet(
                "QComboBox { background: %s; border: 1px solid rgba(15,23,42,0.05); font-size: 11px; padding: 2px 4px; text-align: center; }"
                "QComboBox::drop-down { width: 0px; border: none; }"
                "QComboBox::down-arrow { image: none; width: 0px; height: 0px; }"
                "QComboBox QAbstractItemView { min-width: 60px; font-size: 11px; }"
                "QComboBox::item { text-align: center; background: #ffffff; color: #24364b; }"
                "QComboBox::item:selected { background: #dbeafe; color: #1d4ed8; }"
                "QComboBox QAbstractItemView { show-decoration-selected: 0; }"
                "QComboBox::indicator { width: 0px; height: 0px; }"
                "QComboBox QAbstractItemView::indicator { width: 0px; height: 0px; }"
                % SHIFT_COLORS.get(new_text, '#fff'))
            cb.setProperty("shift_type", new_text)
        self._cfg['schedule'] = sched
        self._auto_save()
        self.revert_edit_btn.setEnabled(True)
        parts = []
        if errors: parts.append("【错误】\n" + "\n".join(errors))
        if val.get('warnings'): parts.append("【提示】\n" + "\n".join(val['warnings']))
        self.validation_text.setPlainText("\n\n".join(parts))
        advice = build_conflict_advice(self._cfg, val)
        self.advice_text.setPlainText("\n".join(f"• {a}" for a in advice) if advice else "无调整建议。")
        self.manual_edit_hint.setText(f"已保存 {name} 第{day}号")

    def _auto_save(self):
        if hasattr(self, 'main_splitter') and not self._ignore_changes:
            sizes = self.main_splitter.sizes()
            if sizes and len(sizes) == 2 and sizes[0] > 0 and sizes[1] > 0:
                self._cfg["_overview_splitter_sizes"] = sizes
        if hasattr(self, 'splitter') and not self._ignore_changes:
            sizes = self.splitter.sizes()
            if sizes and len(sizes) == 2 and sizes[0] > 0 and sizes[1] > 0:
                self._cfg["_splitter_sizes"] = sizes
        appdata = os.getenv("APPDATA")
        cfg_dir = Path(appdata) / "CustomerSchedulerPro" if appdata else Path.home() / ".CustomerSchedulerPro"
        cfg_dir.mkdir(parents=True, exist_ok=True)
        (cfg_dir / "scheduler_config.json").write_text(
            json.dumps(self._cfg, ensure_ascii=False, indent=2), encoding="utf-8")

    def _save_manual_edits(self, save_callback):
        sched = self._build_current_schedule()
        if sched:
            self._cfg['schedule'] = sched
            save_callback()
            self.revert_edit_btn.setEnabled(False)
            self.manual_edit_hint.setText("手动调整已保存")

    def _revert_edits(self):
        sched = self._result.get('schedule') or {}
        if sched: self._cfg['schedule'] = sched
        self._refresh_schedule_table()
        self.revert_edit_btn.setEnabled(False)
        self.manual_edit_hint.setText("已撤销")

    def _build_current_schedule(self) -> Dict[str, Dict[str, str]]:
        staff = all_staff(self._cfg) + (
            [self._cfg.get('supervisor_name', '客服主管')]
            if self._cfg.get('supervisor_name', '客服主管') in
               (self._cfg.get('schedule') or self._result.get('schedule') or {})
            else [])
        sched = {}
        for r, n in enumerate(staff):
            sched[n] = {}
            for d, cb in enumerate(self._comboboxes[r] if r < len(self._comboboxes) else [], 1):
                if cb: sched[n][str(d)] = cb.currentText()
        return sched


def _summary_card(value: str, label: str):
    c = make_card()
    v = QLabel(value); v.setObjectName("Metric")
    l = QLabel(label); l.setObjectName("MetricLabel")
    c.layout().addWidget(v); c.layout().addWidget(l)
    c.value_label = v
    return c
