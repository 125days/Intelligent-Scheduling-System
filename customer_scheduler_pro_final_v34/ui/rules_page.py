# -*- coding: utf-8 -*-
"""Rules priority page."""
from __future__ import annotations

import warnings
warnings.filterwarnings("ignore", ".*Failed to disconnect.*")

from typing import Any, Dict, List

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox, QGridLayout, QHBoxLayout, QLabel, QMessageBox,
    QPushButton, QTableWidget, QTableWidgetItem, QTextEdit,
    QVBoxLayout, QWidget, QHeaderView,
)

from scheduler.config import (
    BUILTIN_RULES, default_rule_priorities, normalize_rule_priorities,
)


def make_card(title: str = ""):
    from PySide6.QtWidgets import QFrame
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


def _summary_card(value: str, label: str):
    c = make_card()
    v = QLabel(value)
    v.setObjectName("Metric")
    l = QLabel(label)
    l.setObjectName("MetricLabel")
    c.layout().addWidget(v)
    c.layout().addWidget(l)
    c.value_label = v
    return c


class RulesPage(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._cfg: Dict[str, Any] = {}
        self.init_ui()

    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)
        title = QLabel("规则优先级")
        title.setObjectName("PageTitle")
        desc = QLabel("上移/下移会真实影响求解器评分；添加/删除会保存到配置。锁定硬规则不可删除。")
        desc.setObjectName("PageDesc")
        layout.addWidget(title)
        layout.addWidget(desc)

        top = QGridLayout()
        top.setSpacing(10)
        self.top_rule_card = _summary_card("-", "最高优先级")
        self.active_rule_card = _summary_card("-", "启用规则")
        self.qual_rule_card = _summary_card("-", "定性要求")
        self.custom_rule_card = _summary_card("-", "自定义规则")
        for i, c in enumerate([self.top_rule_card, self.active_rule_card,
                               self.qual_rule_card, self.custom_rule_card]):
            top.addWidget(c, 0, i)
        layout.addLayout(top)

        body = QHBoxLayout()
        layout.addLayout(body, 1)
        left = make_card("规则列表")
        btns = QHBoxLayout()
        btns.setSpacing(6)
        for text in ["添加自定义", "添加预设", "编辑", "删除/关闭",
                     "上移", "下移", "置顶", "应用优先级", "恢复默认"]:
            b = QPushButton(text)
            if text == "应用优先级":
                b.setObjectName("Primary")
            elif text == "删除/关闭":
                b.setObjectName("Danger")
            else:
                b.setObjectName("ToolButton")
            btns.addWidget(b)
        left.layout().addLayout(btns)
        self.rule_table = QTableWidget()
        self.rule_table.setColumnCount(8)
        self.rule_table.setHorizontalHeaderLabels(
            ["顺序", "启用", "规则名称", "分类", "强度", "等级", "引擎映射", "说明"])
        self.rule_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.rule_table.horizontalHeader().setStretchLastSection(True)
        self.rule_table.verticalHeader().setVisible(False)
        self.rule_table.setAlternatingRowColors(True)
        left.layout().addWidget(self.rule_table, 1)
        body.addWidget(left, 3)

        right = make_card("当前生效摘要")
        self.rule_summary = QTextEdit()
        self.rule_summary.setReadOnly(True)
        right.layout().addWidget(self.rule_summary)
        body.addWidget(right, 1)

        self._btns = btns

    def refresh(self, cfg: Dict[str, Any], add_custom, add_preset, edit_rule,
                delete_rule, move_up, move_down, top_rule, apply_rules, restore_rules):
        self._cfg = cfg
        rules = normalize_rule_priorities(cfg.get('rule_priority', []))
        cfg['rule_priority'] = rules

        btn_labels = {
            "添加自定义": add_custom, "添加预设": add_preset, "编辑": edit_rule,
            "删除/关闭": delete_rule, "上移": move_up, "下移": move_down,
            "置顶": top_rule, "应用优先级": apply_rules, "恢复默认": restore_rules,
        }
        for i in range(self._btns.count()):
            btn = self._btns.itemAt(i).widget()
            if btn and btn.text() in btn_labels:
                try: btn.clicked.disconnect()
                except RuntimeError: pass
                btn.clicked.connect(btn_labels[btn.text()])

        self.rule_table.setRowCount(len(rules))
        for i, r in enumerate(rules):
            self.rule_table.setItem(i, 0, QTableWidgetItem(str(i + 1)))
            chk = QCheckBox()
            chk.setChecked(bool(r.get('enabled', True)))
            chk.setEnabled(not r.get('locked', False))
            self.rule_table.setCellWidget(i, 1, chk)
            for col, key in [(2, 'name'), (3, 'category'), (4, 'strength'),
                             (5, 'level'), (6, 'engine'), (7, 'description')]:
                item = QTableWidgetItem(str(r.get(key, '')))
                item.setData(Qt.UserRole, r.get('id'))
                if r.get('locked'):
                    item.setBackground(QColor('#fff7ed'))
                self.rule_table.setItem(i, col, item)
            self.rule_table.setRowHeight(i, 34)

        active = sum(1 for r in rules if r.get('enabled'))
        qual = sum(1 for r in rules if r.get('enabled') and '定性' in str(r.get('level')))
        custom = sum(1 for r in rules if r.get('engine') == 'custom_note')
        self.top_rule_card.value_label.setText(rules[0].get('name', '-') if rules else '-')
        self.active_rule_card.value_label.setText(str(active))
        self.qual_rule_card.value_label.setText(str(qual))
        self.custom_rule_card.value_label.setText(str(custom))

        lines = ["当前引擎生效规则："]
        for r in rules:
            if r.get('enabled'):
                lines.append(
                    f"{r.get('priority')}. {r.get('name')} / {r.get('level')} / "
                    f"强度{r.get('strength')} / {r.get('engine')}")
        self.rule_summary.setPlainText("\n".join(lines))

    def table_rules(self) -> List[Dict[str, Any]]:
        rules = []
        for i in range(self.rule_table.rowCount()):
            rid = self.rule_table.item(i, 2).data(Qt.UserRole) if self.rule_table.item(i, 2) else None
            base = BUILTIN_RULES.get(rid, {})
            chk = self.rule_table.cellWidget(i, 1)
            rules.append({
                'id': rid or f'custom_{i + 1}',
                'name': self.rule_table.item(i, 2).text() if self.rule_table.item(i, 2) else '规则',
                'category': self.rule_table.item(i, 3).text() if self.rule_table.item(i, 3) else '自定义',
                'enabled': chk.isChecked() if isinstance(chk, QCheckBox) else True,
                'strength': int(self.rule_table.item(i, 4).text())
                if self.rule_table.item(i, 4) and self.rule_table.item(i, 4).text().isdigit()
                else int(base.get('strength', 50)),
                'level': self.rule_table.item(i, 5).text() if self.rule_table.item(i, 5) else '提示',
                'engine': self.rule_table.item(i, 6).text() if self.rule_table.item(i, 6) else base.get('engine', 'custom_note'),
                'description': self.rule_table.item(i, 7).text() if self.rule_table.item(i, 7) else '',
                'locked': bool(base.get('locked', False)),
                'priority': (i + 1) * 10,
            })
        return normalize_rule_priorities(rules)

    def selected_row(self) -> int:
        rows = self.rule_table.selectionModel().selectedRows()
        return rows[0].row() if rows else -1

    def select_row(self, row: int):
        self.rule_table.selectRow(row)
