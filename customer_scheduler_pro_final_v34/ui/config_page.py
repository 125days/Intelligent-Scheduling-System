# -*- coding: utf-8 -*-
"""Core configuration page with all tabs."""
from __future__ import annotations

import warnings
warnings.filterwarnings("ignore", ".*Failed to disconnect.*")

import json
from pathlib import Path
from typing import Any, Dict, List

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QComboBox, QFileDialog, QFormLayout, QFrame, QGridLayout, QGroupBox, QHBoxLayout,
    QLabel, QLineEdit, QMessageBox, QPushButton, QSpinBox,
    QTabWidget, QTableWidget, QTableWidgetItem, QTextEdit, QVBoxLayout,
    QWidget, QHeaderView, QCheckBox,
)

from scheduler.config import (
    SHIFT_OPTIONS, all_staff, days_to_text, get_consecutive_work_days,
    get_previous_shift, month_days, normalize_config, parse_days_text,
)


def make_card(title: str = "", variant: str = "Card"):
    from PySide6.QtWidgets import QFrame
    card = QFrame()
    card.setObjectName(variant)
    lay = QVBoxLayout(card)
    lay.setContentsMargins(16, 14, 16, 14)
    lay.setSpacing(8)
    if title:
        lbl = QLabel(title)
        lbl.setObjectName("CardTitle")
        lay.addWidget(lbl)
    return card


class ConfigPage(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._cfg: Dict[str, Any] = {}
        self._staff_change_callback = None
        self.init_ui()

    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)

        header = QHBoxLayout()
        header.setSpacing(12)
        title_box = QVBoxLayout()
        title = QLabel("核心配置")
        title.setObjectName("PageTitle")
        desc = QLabel("维护人员、休息和求解参数，保存后重新生成即可生效。")
        desc.setObjectName("PageDesc")
        title_box.addWidget(title)
        title_box.addWidget(desc)
        header.addLayout(title_box)
        header.addStretch()
        self.config_save_btn = QPushButton("保存核心配置")
        self.config_save_btn.setObjectName("Success")
        self.config_apply_btn = QPushButton("保存并生成排班")
        self.config_apply_btn.setObjectName("Primary")
        header.addWidget(self.config_save_btn)
        header.addWidget(self.config_apply_btn)
        layout.addLayout(header)

        self.config_tabs = QTabWidget()
        self.config_tabs.setObjectName("ConfigTabs")
        self.config_tabs.setDocumentMode(False)
        self.config_tabs.tabBar().setDrawBase(False)
        layout.addWidget(self.config_tabs, 1)
        self.config_tabs.addTab(self._build_people_rest_tab(), "1 人员与休息")
        self.config_tabs.addTab(self._build_rules_values_tab(), "2 基础数值")
        self.config_tabs.addTab(self._build_advanced_tab(), "3 高级配置")

        bottom = QHBoxLayout()
        bottom.addStretch()
        self.config_bottom_hint = QLabel("提示：人员、上月班次、指定休息、基础数值修改后都需要保存。")
        self.config_bottom_hint.setObjectName("Hint")
        bottom.addWidget(self.config_bottom_hint)
        save2 = QPushButton("保存修改")
        save2.setObjectName("Success")
        bottom.addWidget(save2)
        layout.addLayout(bottom)
        self._save2_btn = save2

    def _build_people_rest_tab(self):
        w = QWidget()
        outer = QVBoxLayout(w)
        outer.setContentsMargins(14, 14, 14, 14)
        outer.setSpacing(12)

        self.pdd_edit = QTextEdit()
        self.tmall_edit = QTextEdit()
        self.cover_edit = QTextEdit()
        self.supervisor_edit = QLineEdit()
        for e in [self.pdd_edit, self.tmall_edit, self.cover_edit]:
            e.setMaximumHeight(72)
            e.setPlaceholderText("例如：张三, 李四")

        people = make_card("人员岗位", "CardStaff")
        people_grid = QGridLayout()
        people_grid.setContentsMargins(0, 0, 0, 0)
        people_grid.setHorizontalSpacing(12)
        people_grid.setVerticalSpacing(8)
        people_fields = [
            ("拼多多客服", "拼多多平台客服人员", self.pdd_edit),
            ("天猫客服", "天猫平台客服人员", self.tmall_edit),
            ("可支援天猫", "拼多多员工中可临时支援天猫的人员", self.cover_edit),
            ("主管名称", "排班表显示的负责人称谓", self.supervisor_edit),
        ]
        for i, (title, hint, widget) in enumerate(people_fields):
            box = QVBoxLayout()
            box.setSpacing(4)
            label = QLabel(title)
            label.setObjectName("FormLabel")
            desc = QLabel(hint)
            desc.setObjectName("Hint")
            desc.setWordWrap(True)
            box.addWidget(label)
            box.addWidget(desc)
            box.addWidget(widget)
            people_grid.addLayout(box, i // 4, i % 4)
            people_grid.setColumnStretch(i % 4, 1)
        people_grid.setColumnMinimumWidth(0, 220)
        people_grid.setColumnMinimumWidth(1, 220)
        people_grid.setColumnMinimumWidth(2, 220)
        people_grid.setColumnMinimumWidth(3, 180)
        people.layout().addLayout(people_grid)
        outer.addWidget(people)

        lower = QHBoxLayout()
        lower.setSpacing(12)

        prev_card = make_card("上月班次与连续天数", "CardShift")
        prev_desc = QLabel("用于跨月节奏计算，避免晚班转白班等不合理排班。")
        prev_desc.setObjectName("Hint")
        prev_desc.setWordWrap(True)
        prev_card.layout().addWidget(prev_desc)
        self.prev_table = QTableWidget()
        self.prev_table.setColumnCount(3)
        self.prev_table.setHorizontalHeaderLabels(["客服姓名", "上月班次", "连续天数"])
        self.prev_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.prev_table.verticalHeader().setVisible(False)
        self.prev_table.setAlternatingRowColors(True)
        self.prev_table.setMinimumHeight(300)
        prev_card.layout().addWidget(self.prev_table, 1)
        lower.addWidget(prev_card, 1)

        fixed_card = make_card("指定休息", "CardRest")
        fixed_top = QHBoxLayout()
        fixed_desc = QLabel("格式：9,10 或 9-12。指定休息固定保留，不自动补休。")
        fixed_desc.setObjectName("Hint")
        fixed_desc.setWordWrap(True)
        fixed_top.addWidget(fixed_desc, 1)
        for cls, text in [("ImpactNone", "无"), ("ImpactLight", "轻微"),
                          ("ImpactMedium", "中等"), ("ImpactHigh", "较大")]:
            lb = QLabel(text)
            lb.setObjectName(cls)
            fixed_top.addWidget(lb)
        fixed_card.layout().addLayout(fixed_top)
        self.fixed_table = QTableWidget()
        self.fixed_table.setColumnCount(3)
        self.fixed_table.setHorizontalHeaderLabels(["客服姓名", "指定休息日期", "影响程度"])
        self.fixed_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.fixed_table.verticalHeader().setVisible(False)
        self.fixed_table.setAlternatingRowColors(True)
        self.fixed_table.setMinimumHeight(300)
        fixed_card.layout().addWidget(self.fixed_table, 1)
        fixed_btns = QHBoxLayout()
        self.clear_fixed_btn = QPushButton("清空指定休息")
        self.clear_fixed_btn.setObjectName("Warn")
        fixed_btns.addStretch()
        fixed_btns.addWidget(self.clear_fixed_btn)
        fixed_card.layout().addLayout(fixed_btns)
        lower.addWidget(fixed_card, 1)

        outer.addLayout(lower, 1)
        return w

    def _build_team_tab(self):
        w = QWidget()
        l = QGridLayout(w)
        l.setContentsMargins(14, 14, 14, 14)
        l.setSpacing(12)

        self.pdd_edit = QTextEdit()
        self.tmall_edit = QTextEdit()
        self.cover_edit = QTextEdit()
        self.supervisor_edit = QLineEdit()
        for e in [self.pdd_edit, self.tmall_edit, self.cover_edit]:
            e.setMaximumHeight(100)
            e.setPlaceholderText("例如：张三, 李四")

        cards_data = [
            ("拼多多客服", self.pdd_edit, "CardStaff",
             "拼多多平台客服人员，输入姓名用逗号或顿号分隔"),
            ("天猫客服", self.tmall_edit, "CardShift",
             "天猫平台客服人员，输入姓名用逗号或顿号分隔"),
            ("可支援天猫人员", self.cover_edit, "CardRest",
             "拼多多员工中可临时支援天猫的人员"),
            ("主管名称", self.supervisor_edit, "CardOptimize",
             "排班表显示的负责人称谓"),
        ]
        for i, (title, widget, variant, desc) in enumerate(cards_data):
            c = make_card(title, variant)
            hint = QLabel(desc)
            hint.setObjectName("Hint")
            hint.setWordWrap(True)
            c.layout().addWidget(hint)
            c.layout().addWidget(widget)
            l.addWidget(c, i // 2, i % 2)
        return w

    def _build_previous_tab(self):
        w = QWidget()
        l = QVBoxLayout(w)
        l.setContentsMargins(14, 14, 14, 14)
        l.setSpacing(10)

        info_row = QHBoxLayout()
        info_card = make_card("", "CardShift")
        info_lay = info_card.layout()
        info_title = QLabel("上月最后一天班次（含连续上班天数）")
        info_title.setObjectName("CardTitle")
        info_desc = QLabel("用于跨月节奏计算，避免出现晚班转白班等不合理排班。请为每位客服设置上月最后一天的班次和已连续上班天数。")
        info_desc.setWordWrap(True)
        info_desc.setObjectName("Hint")
        info_lay.addWidget(info_title)
        info_lay.addWidget(info_desc)
        info_row.addWidget(info_card, 1)
        l.addLayout(info_row)

        self.prev_table = QTableWidget()
        self.prev_table.setColumnCount(3)
        self.prev_table.setHorizontalHeaderLabels(["客服姓名", "上月最后一天班次", "连续上班天数"])
        self.prev_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.prev_table.verticalHeader().setVisible(False)
        self.prev_table.setAlternatingRowColors(True)
        self.prev_table.setMinimumHeight(200)
        l.addWidget(self.prev_table, 1)
        return w

    def _build_fixed_tab(self):
        w = QWidget()
        l = QVBoxLayout(w)
        l.setContentsMargins(14, 14, 14, 14)
        l.setSpacing(10)

        header_row = QHBoxLayout()
        info_card = make_card("", "CardRest")
        info_lay = info_card.layout()
        info_title = QLabel("指定休息日期")
        info_title.setObjectName("CardTitle")
        info_desc = QLabel("为特定客服指定固定休息日。格式：9,10 或 9-12。休息天数固定不补休；轻微超出最长节奏仅提示，休息最小间隔不小于5天。")
        info_desc.setWordWrap(True)
        info_desc.setObjectName("Hint")
        info_lay.addWidget(info_title)
        info_lay.addWidget(info_desc)

        legend = QHBoxLayout()
        legend.setSpacing(12)
        for cls, text in [("ImpactNone", "○ 无影响"), ("ImpactLight", "● 轻微"),
                          ("ImpactMedium", "● 中等"), ("ImpactHigh", "● 较大")]:
            lb = QLabel(text)
            lb.setObjectName(cls)
            legend.addWidget(lb)
        legend.addStretch()
        info_lay.addLayout(legend)
        info_row = QHBoxLayout()
        info_row.addWidget(info_card, 1)
        l.addLayout(info_row)

        self.fixed_table = QTableWidget()
        self.fixed_table.setColumnCount(3)
        self.fixed_table.setHorizontalHeaderLabels(["客服姓名", "指定休息日期", "影响程度"])
        self.fixed_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.fixed_table.verticalHeader().setVisible(False)
        self.fixed_table.setAlternatingRowColors(True)
        self.fixed_table.setMinimumHeight(200)
        l.addWidget(self.fixed_table, 1)

        btns = QHBoxLayout()
        self.clear_fixed_btn = QPushButton("清空指定休息")
        self.clear_fixed_btn.setObjectName("Warn")
        btns.addStretch()
        btns.addWidget(self.clear_fixed_btn)
        l.addLayout(btns)
        return w

    def _build_rules_values_tab(self):
        w = QWidget()
        outer = QVBoxLayout(w)
        outer.setContentsMargins(14, 14, 14, 14)
        outer.setSpacing(12)

        self.monthly_rest_spin = QSpinBox(); self.monthly_rest_spin.setRange(0, 31)
        self.max_work_spin = QSpinBox(); self.max_work_spin.setRange(5, 7)
        self.flex_work_spin = QSpinBox(); self.flex_work_spin.setRange(0, 2)
        self.absolute_limit_spin = QSpinBox(); self.absolute_limit_spin.setRange(8, 14)
        self.rest_min_spin = QSpinBox(); self.rest_min_spin.setRange(5, 31)
        self.rest_max_spin = QSpinBox(); self.rest_max_spin.setRange(0, 31)
        self.rest_gap_abs_spin = QSpinBox(); self.rest_gap_abs_spin.setRange(7, 31)
        self.middle_min_spin = QSpinBox(); self.middle_min_spin.setRange(0, 31)
        self.middle_max_spin = QSpinBox(); self.middle_max_spin.setRange(0, 31)
        self.white_late_diff_spin = QSpinBox(); self.white_late_diff_spin.setRange(0, 31)
        self.monthly_rest_spin.setToolTip("每人每月休息天数，通常4~6天")
        self.max_work_spin.setToolTip("连续上班天数的软目标上限")
        self.flex_work_spin.setToolTip("员工有指定连休时，允许连续上班额外延长的天数")
        self.absolute_limit_spin.setToolTip("连续上班天数的绝对硬上限，不可逾越")
        self.rest_gap_abs_spin.setToolTip("两次休息之间间隔天数的绝对硬上限")
        self.rest_min_spin.setToolTip("两次休息之间最少间隔天数，强制不小于5天")
        self.rest_max_spin.setToolTip("两次休息之间最多间隔天数的目标值")
        self.middle_min_spin.setToolTip("中班次数下限（低于此值会扣分）")
        self.middle_max_spin.setToolTip("中班次数上限（高于此值会扣分）")
        self.white_late_diff_spin.setToolTip("白班与晚班次数差异的最大允许值")
        self.pdd_struct_4_edit = QLineEdit("白, 白, 晚, 晚")
        self.pdd_struct_4_edit.setToolTip("拼多多4人在岗时的班次结构，用逗号分隔")
        self.pdd_struct_3_edit = QLineEdit("白, 中, 晚")
        self.pdd_struct_3_edit.setToolTip("拼多多3人在岗时的班次结构，用逗号分隔")
        self.switch_day_spin = QSpinBox(); self.switch_day_spin.setRange(2, 31)
        self.switch_day_spin.setToolTip("每月第几天切换上下半月的班组分配")
        self.tmall_delay_spin = QSpinBox(); self.tmall_delay_spin.setRange(0, 5)
        self.tmall_delay_spin.setToolTip("天猫换班时允许顺延的天数上限")
        self.pdd_delay_spin = QSpinBox(); self.pdd_delay_spin.setRange(0, 2)
        self.pdd_delay_spin.setToolTip("拼多多换班时允许顺延的天数上限")
        self.a_group_edit = QLineEdit()
        self.a_group_edit.setToolTip("上半月安排白班/中班的人员名单，下半月自动对调")
        self.time_spin = QSpinBox(); self.time_spin.setRange(10, 300)
        self.time_spin.setToolTip("单次排班计算的最长时间限制，超时返回当前最优结果")
        self.rounds_spin = QSpinBox(); self.rounds_spin.setRange(100, 100000)
        self.rounds_spin.setToolTip("候选方案比较的迭代次数上限，越大排班质量越高但越慢")
        self.rest_pool_spin = QSpinBox(); self.rest_pool_spin.setRange(50, 20000)
        self.rest_pool_spin.setToolTip("随机生成的休息方案候选数量，越大覆盖越广")
        self.beam_spin = QSpinBox(); self.beam_spin.setRange(5, 3000)
        self.beam_spin.setToolTip("班次分配的集束搜索宽度，越大搜索越充分")
        self.eval_spin = QSpinBox(); self.eval_spin.setRange(10, 5000)
        self.eval_spin.setToolTip("每轮评估的休息方案数量上限")
        self.restarts_spin = QSpinBox(); self.restarts_spin.setRange(0, 20)
        self.restarts_spin.setToolTip("班次搜索随机重启次数，有助于跳出局部最优")

        top_row = QHBoxLayout()
        top_row.setSpacing(12)

        c = make_card("基础规则", "CardRules")
        form = QFormLayout()
        form.setSpacing(8)
        form.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)

        pair = [
            ("每人每月休息", self.monthly_rest_spin),
            ("最大连续上班目标", self.max_work_spin),
            ("有指定连休可延长", self.flex_work_spin),
            ("连续上班绝对上限", self.absolute_limit_spin),
        ]
        for label, widget in pair:
            lbl = QLabel(label)
            lbl.setObjectName("FormLabel")
            form.addRow(lbl, widget)
        divider1 = QFrame()
        divider1.setFrameShape(QFrame.HLine)
        divider1.setStyleSheet("QFrame { color: #e4ebf5; max-height: 1px; }")
        c.layout().addLayout(form)
        c.layout().addWidget(divider1)

        pair2 = [
            ("休息间隔最少", self.rest_min_spin),
            ("休息间隔最多", self.rest_max_spin),
            ("休息间隔绝对上限", self.rest_gap_abs_spin),
            ("白/晚差值限制", self.white_late_diff_spin),
        ]
        form1b = QFormLayout()
        form1b.setSpacing(8)
        form1b.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
        for label, widget in pair2:
            lbl = QLabel(label)
            lbl.setObjectName("FormLabel")
            form1b.addRow(lbl, widget)
        c.layout().addLayout(form1b)

        divider2 = QFrame()
        divider2.setFrameShape(QFrame.HLine)
        divider2.setStyleSheet("QFrame { color: #e4ebf5; max-height: 1px; }")
        c.layout().addWidget(divider2)

        mid_sec = QLabel("中班次数限制")
        mid_sec.setObjectName("SectionTitle")
        c.layout().addWidget(mid_sec)
        form1c = QFormLayout()
        form1c.setSpacing(8)
        form1c.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
        mid_min_label = QLabel("中班最少"); mid_min_label.setObjectName("FormLabel")
        mid_max_label = QLabel("中班最多"); mid_max_label.setObjectName("FormLabel")
        form1c.addRow(mid_min_label, self.middle_min_spin)
        form1c.addRow(mid_max_label, self.middle_max_spin)
        c.layout().addLayout(form1c)

        divider3 = QFrame()
        divider3.setFrameShape(QFrame.HLine)
        divider3.setStyleSheet("QFrame { color: #e4ebf5; max-height: 1px; }")
        c.layout().addWidget(divider3)

        pdd_sec = QLabel("拼多多班次结构")
        pdd_sec.setObjectName("SectionTitle")
        c.layout().addWidget(pdd_sec)
        struct_form = QFormLayout()
        struct_form.setSpacing(8)
        struct_form.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
        s4_label = QLabel("4人结构"); s4_label.setObjectName("FormLabel")
        s3_label = QLabel("3人结构"); s3_label.setObjectName("FormLabel")
        struct_form.addRow(s4_label, self.pdd_struct_4_edit)
        struct_form.addRow(s3_label, self.pdd_struct_3_edit)
        c.layout().addLayout(struct_form)

        top_row.addWidget(c, 1)

        right_col = QVBoxLayout()
        right_col.setSpacing(12)

        c2 = make_card("半月调班", "CardHalf")
        form2 = QFormLayout()
        form2.setSpacing(8)
        form2.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
        switch_label = QLabel("月中切换日"); switch_label.setObjectName("FormLabel")
        tmall_label = QLabel("天猫换班最多顺延"); tmall_label.setObjectName("FormLabel")
        pdd_label = QLabel("拼多多换班最多顺延"); pdd_label.setObjectName("FormLabel")
        ag_label = QLabel("上半月白/中组"); ag_label.setObjectName("FormLabel")
        form2.addRow(switch_label, self.switch_day_spin)
        form2.addRow(tmall_label, self.tmall_delay_spin)
        form2.addRow(pdd_label, self.pdd_delay_spin)
        form2.addRow(ag_label, self.a_group_edit)
        c2.layout().addLayout(form2)
        note = QLabel("拼多多半个月一转班建议放在规则优先级靠前；白/中/晚均衡和中班次数放后面。")
        note.setWordWrap(True)
        note.setObjectName("Hint")
        c2.layout().addWidget(note)
        right_col.addWidget(c2)

        c3 = make_card("优化设置", "CardOptimize")
        form3 = QFormLayout()
        form3.setSpacing(8)
        form3.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
        opt_pairs = [
            ("排班最长时间(秒)", self.time_spin),
            ("候选比较上限", self.rounds_spin),
            ("休息候选池", self.rest_pool_spin),
            ("班次搜索宽度", self.beam_spin),
            ("评估方案上限", self.eval_spin),
            ("随机重启次数", self.restarts_spin),
        ]
        for label, widget in opt_pairs:
            lbl = QLabel(label)
            lbl.setObjectName("FormLabel")
            form3.addRow(lbl, widget)
        c3.layout().addLayout(form3)
        right_col.addWidget(c3)

        top_row.addLayout(right_col, 1)
        outer.addLayout(top_row, 1)
        return w

    def _build_advanced_tab(self):
        w = QWidget()
        l = QVBoxLayout(w)
        l.setContentsMargins(14, 14, 14, 14)
        l.setSpacing(12)

        hint_card = make_card("", "CardOptimize")
        hint_lay = hint_card.layout()
        hint_title = QLabel("高级配置 JSON")
        hint_title.setObjectName("CardTitle")
        hint_desc = QLabel('直接编辑完整 JSON 配置，修改后点击"从 JSON 应用"生效。也可导入/导出配置文件进行备份或迁移。')
        hint_desc.setWordWrap(True)
        hint_desc.setObjectName("Hint")
        hint_lay.addWidget(hint_title)
        hint_lay.addWidget(hint_desc)
        l.addWidget(hint_card)

        self.json_edit = QTextEdit()
        self.json_edit.setFont(QFont("Menlo", 11))
        self.json_edit.setStyleSheet("""
            QTextEdit {
                background: #1e1e2e;
                color: #cdd6f4;
                border: 1px solid #313244;
                border-radius: 8px;
                padding: 12px;
                selection-background-color: #45475a;
            }
        """)
        self.json_edit.setMinimumHeight(300)
        l.addWidget(self.json_edit, 1)

        btns = QHBoxLayout()
        btns.setSpacing(8)
        load = QPushButton("从 JSON 应用")
        load.setObjectName("Primary")
        export = QPushButton("导出配置备份")
        export.setObjectName("Success")
        importb = QPushButton("导入配置")
        importb.setObjectName("ToolButton")
        reset = QPushButton("恢复默认配置")
        reset.setObjectName("Danger")
        btns.addWidget(load)
        btns.addStretch()
        btns.addWidget(importb)
        btns.addWidget(export)
        btns.addWidget(reset)
        l.addLayout(btns)

        self._json_load_btn = load
        self._json_export_btn = export
        self._json_import_btn = importb
        self._json_reset_btn = reset
        return w

    def refresh(self, cfg: Dict[str, Any], collect_callback, save_callback,
                apply_json_callback, export_callback, import_callback,
                reset_callback, clear_fixed_callback):
        self._cfg = normalize_config(cfg)

        try: self.config_save_btn.clicked.disconnect()
        except RuntimeError: pass
        self.config_save_btn.clicked.connect(save_callback)
        try: self.config_apply_btn.clicked.disconnect()
        except RuntimeError: pass
        self.config_apply_btn.clicked.connect(collect_callback)
        try: self._save2_btn.clicked.disconnect()
        except RuntimeError: pass
        self._save2_btn.clicked.connect(save_callback)
        try: self._json_load_btn.clicked.disconnect()
        except RuntimeError: pass
        self._json_load_btn.clicked.connect(apply_json_callback)
        try: self._json_export_btn.clicked.disconnect()
        except RuntimeError: pass
        self._json_export_btn.clicked.connect(export_callback)
        try: self._json_import_btn.clicked.disconnect()
        except RuntimeError: pass
        self._json_import_btn.clicked.connect(import_callback)
        try: self._json_reset_btn.clicked.disconnect()
        except RuntimeError: pass
        self._json_reset_btn.clicked.connect(reset_callback)
        try: self.clear_fixed_btn.clicked.disconnect()
        except RuntimeError: pass
        self.clear_fixed_btn.clicked.connect(clear_fixed_callback)

        self.pdd_edit.setPlainText(", ".join(self._cfg.get("pdd_staff", [])))
        self.tmall_edit.setPlainText(", ".join(self._cfg.get("tmall_staff", [])))
        self.cover_edit.setPlainText(", ".join(self._cfg.get("tmall_cover_staff", [])))
        self.supervisor_edit.setText(self._cfg.get("supervisor_name", "客服主管"))

        staff = all_staff(self._cfg)
        self.prev_table.setRowCount(len(staff))
        for i, n in enumerate(staff):
            self.prev_table.setItem(i, 0, QTableWidgetItem(n))
            cb = QComboBox()
            cb.addItems(SHIFT_OPTIONS)
            cb.setCurrentText(get_previous_shift(self._cfg, n))
            self.prev_table.setCellWidget(i, 1, cb)
            streak = get_consecutive_work_days(self._cfg, n)
            streak_edit = QSpinBox()
            streak_edit.setRange(0, 31)
            streak_edit.setValue(streak)
            self.prev_table.setCellWidget(i, 2, streak_edit)
            self.prev_table.setRowHeight(i, 34)

        md = month_days(int(self._cfg['year']), int(self._cfg['month']))
        self.fixed_table.setRowCount(len(staff))
        for i, n in enumerate(staff):
            self.fixed_table.setItem(i, 0, QTableWidgetItem(n))
            edit = QLineEdit(days_to_text(self._cfg.get('fixed_rest', {}).get(n, [])))
            self.fixed_table.setCellWidget(i, 1, edit)
            days = parse_days_text(edit.text(), md)
            blocks = []
            if days:
                max_block = 1
                last = None
                cur = 0
                for d in days:
                    if last is not None and d == last + 1:
                        cur += 1
                    else:
                        cur = 1
                    max_block = max(max_block, cur)
                    last = d
                impact_level = "轻微" if max_block <= 2 else ("中等" if max_block == 3 else "较大")
                blocks.append(f"最长连休{max_block}天 / {impact_level}")
            impact_text = "；".join(blocks) if blocks else "无"
            item = QTableWidgetItem(impact_text)
            if impact_text == "无":
                from PySide6.QtGui import QColor
                item.setForeground(QColor("#78879a"))
            elif "较大" in impact_text:
                from PySide6.QtGui import QColor
                item.setForeground(QColor("#dc2626"))
            elif "中等" in impact_text:
                from PySide6.QtGui import QColor
                item.setForeground(QColor("#d97706"))
            elif "轻微" in impact_text:
                from PySide6.QtGui import QColor
                item.setForeground(QColor("#b45309"))
            self.fixed_table.setItem(i, 2, item)
            self.fixed_table.setRowHeight(i, 34)

        self.monthly_rest_spin.setValue(int(self._cfg.get("monthly_rest_days", 4)))
        self.max_work_spin.setValue(int(self._cfg.get("max_consecutive_work", 7)))
        self.flex_work_spin.setValue(int(self._cfg.get("max_consecutive_flex_if_consecutive_rest", 2)))
        self.absolute_limit_spin.setValue(int(self._cfg.get("max_consecutive_absolute_limit", 9)))
        self.rest_gap_abs_spin.setValue(int(self._cfg.get("rest_gap_absolute_limit", 9)))
        self.rest_min_spin.setValue(int(self._cfg.get("rest_gap_min", 5)))
        self.rest_max_spin.setValue(int(self._cfg.get("rest_gap_max", 7)))
        self.middle_min_spin.setValue(int(self._cfg.get("middle_min", 5)))
        self.middle_max_spin.setValue(int(self._cfg.get("middle_max", 8)))
        self.white_late_diff_spin.setValue(int(self._cfg.get("white_late_diff_limit", 4)))
        self.switch_day_spin.setValue(int(self._cfg.get("switch_day", 16)))
        self.tmall_delay_spin.setValue(int(self._cfg.get("tmall_switch_delay_max", 2)))
        if hasattr(self, 'pdd_delay_spin'):
            self.pdd_delay_spin.setValue(int(self._cfg.get("pdd_switch_delay_max", 2)))
        self.a_group_edit.setText(", ".join(self._cfg.get("first_half_prefer_white", [])))
        self.time_spin.setValue(int(self._cfg.get("solver_time_limit_seconds", 75)))
        self.rounds_spin.setValue(int(self._cfg.get("optimization_rounds", 1200)))
        self.rest_pool_spin.setValue(int(self._cfg.get("rest_pool_size", 900)))
        self.beam_spin.setValue(int(self._cfg.get("shift_beam_width", 220)))
        self.eval_spin.setValue(int(self._cfg.get("max_evaluated_rest_plans", 200)))
        self.restarts_spin.setValue(int(self._cfg.get("shift_random_restarts", 3)))

        pdd_struct = self._cfg.get("pdd_shift_structure", {})
        self.pdd_struct_4_edit.setText(", ".join(pdd_struct.get("4", ["白", "白", "晚", "晚"])))
        self.pdd_struct_3_edit.setText(", ".join(pdd_struct.get("3", ["白", "中", "晚"])))

        self.json_edit.setPlainText(json.dumps(self._cfg, ensure_ascii=False, indent=2))

    def collect(self, cfg: Dict[str, Any]) -> Dict[str, Any]:

        def _csv(text):
            return [x.strip() for x in text.replace("，", ",").replace("、", ",").split(",") if x.strip()]

        cfg.setdefault('year', self._cfg.get('year', 2025))
        cfg.setdefault('month', self._cfg.get('month', 6))
        cfg['pdd_staff'] = _csv(self.pdd_edit.toPlainText())
        cfg['tmall_staff'] = _csv(self.tmall_edit.toPlainText())
        cfg['tmall_cover_staff'] = _csv(self.cover_edit.toPlainText())
        cfg['supervisor_name'] = self.supervisor_edit.text().strip() or '客服主管'

        staff = all_staff(cfg)
        old_prev = dict(cfg.get('previous_last_day_shift', {}))
        old_ctx = dict(cfg.get('previous_month_context', {}))
        prev_by_name = {}
        ctx_by_name = {}
        for i in range(self.prev_table.rowCount()):
            item = self.prev_table.item(i, 0)
            name = item.text().strip() if item else ""
            if not name:
                continue
            cb = self.prev_table.cellWidget(i, 1)
            shift = cb.currentText() if isinstance(cb, QComboBox) else old_prev.get(name, '休')
            streak_widget = self.prev_table.cellWidget(i, 2)
            streak_val = streak_widget.value() if isinstance(streak_widget, QSpinBox) else 0
            prev_by_name[name] = shift
            ctx_entry = old_ctx.get(name, {})
            if not isinstance(ctx_entry, dict):
                ctx_entry = {}
            ctx_entry = dict(ctx_entry)
            ctx_entry["last_shift"] = shift
            ctx_entry["consecutive_work_days"] = streak_val
            ctx_by_name[name] = ctx_entry

        prev = {}
        ctx = {}
        for n in staff:
            prev[n] = prev_by_name.get(n, old_prev.get(n, '休'))
            ctx_entry = old_ctx.get(n, {})
            if not isinstance(ctx_entry, dict):
                ctx_entry = {}
            ctx_entry = dict(ctx_entry)
            if n in ctx_by_name:
                ctx_entry.update(ctx_by_name[n])
            else:
                streak_val = int(ctx_entry.get("consecutive_work_days", 0) or 0)
                ctx_entry["last_shift"] = prev[n]
                ctx_entry["consecutive_work_days"] = streak_val
            ctx[n] = ctx_entry
        cfg['previous_last_day_shift'] = prev
        cfg['previous_month_context'] = ctx

        md = month_days(int(cfg.get('year', 2025)), int(cfg.get('month', 6)))
        fixed_by_name = {}
        for i in range(self.fixed_table.rowCount()):
            item = self.fixed_table.item(i, 0)
            name = item.text().strip() if item else ""
            if not name:
                continue
            edit = self.fixed_table.cellWidget(i, 1)
            if isinstance(edit, QLineEdit):
                ds = parse_days_text(edit.text(), md)
                if ds:
                    fixed_by_name[name] = ds
        fixed = {}
        for n in staff:
            if fixed_by_name.get(n):
                fixed[n] = fixed_by_name[n]
        cfg['fixed_rest'] = fixed

        cfg['monthly_rest_days'] = self.monthly_rest_spin.value()
        cfg['max_consecutive_work'] = self.max_work_spin.value()
        cfg['max_consecutive_flex_if_consecutive_rest'] = self.flex_work_spin.value()
        cfg['rest_gap_min'] = max(5, self.rest_min_spin.value())
        cfg['rest_gap_max'] = max(self.rest_max_spin.value(), self.rest_min_spin.value())
        cfg['middle_min'] = self.middle_min_spin.value()
        cfg['middle_max'] = max(self.middle_max_spin.value(), self.middle_min_spin.value())
        cfg['white_late_diff_limit'] = self.white_late_diff_spin.value()
        cfg['switch_day'] = self.switch_day_spin.value()
        cfg['tmall_switch_delay_max'] = self.tmall_delay_spin.value()
        if hasattr(self, 'pdd_delay_spin'):
            cfg['pdd_switch_delay_max'] = self.pdd_delay_spin.value()
        cfg['max_consecutive_absolute_limit'] = self.absolute_limit_spin.value()
        cfg['rest_gap_absolute_limit'] = self.rest_gap_abs_spin.value()
        cfg['first_half_prefer_white'] = [
            n for n in _csv(self.a_group_edit.text())
            if n in cfg.get('pdd_staff', [])]
        cfg['solver_time_limit_seconds'] = self.time_spin.value()
        cfg['optimization_rounds'] = self.rounds_spin.value()
        cfg['rest_pool_size'] = self.rest_pool_spin.value()
        cfg['shift_beam_width'] = self.beam_spin.value()
        cfg['max_evaluated_rest_plans'] = self.eval_spin.value()
        cfg['shift_random_restarts'] = self.restarts_spin.value()

        pdd_struct = {
            "4": [x.strip() for x in self.pdd_struct_4_edit.text().replace("，", ",").split(",") if x.strip()],
            "3": [x.strip() for x in self.pdd_struct_3_edit.text().replace("，", ",").split(",") if x.strip()],
        }
        if not pdd_struct["4"]:
            pdd_struct["4"] = ["白", "白", "晚", "晚"]
        if not pdd_struct["3"]:
            pdd_struct["3"] = ["白", "中", "晚"]
        cfg['pdd_shift_structure'] = pdd_struct

        return normalize_config(cfg)
