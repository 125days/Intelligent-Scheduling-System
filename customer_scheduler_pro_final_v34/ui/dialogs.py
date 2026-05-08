# -*- coding: utf-8 -*-
"""Rule editing dialogs."""
from __future__ import annotations

import os
from typing import Any, Dict

from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QFormLayout, QHBoxLayout, QLabel,
    QLineEdit, QPushButton, QSpinBox, QTextEdit, QVBoxLayout,
)

from scheduler.config import CATEGORIES, LEVELS

RULE_TEMPLATES = [
    {
        "label": "休息节奏：目标≤7天，绝对上限9天",
        "name": "休息节奏弹性规则",
        "category": "健康节奏",
        "strength": 95,
        "level": "必须满足",
        "engine": "work_rest_rhythm",
        "description": "轻微超出休息节奏可接受，但连续上班/休息间隔不得大于9天；拼多多和天猫换班都可顺延1~2天。",
    },
    {
        "label": "拼多多半个月一转班：定性要求",
        "name": "拼多多半个月一转班",
        "category": "业务主规则",
        "strength": 96,
        "level": "定性要求",
        "engine": "pdd_half_rotation",
        "description": "上半月一组白/中、另一组晚/中，下半月反转；可因硬规则合理破例。",
    },
    {
        "label": "禁止晚转白：硬规则",
        "name": "禁止晚转白",
        "category": "基础硬规则",
        "strength": 100,
        "level": "必须满足",
        "engine": "forbid_late_to_early",
        "description": "晚/天猫晚后不能直接接白/天猫白。",
    },
    {
        "label": "天猫每天1白1晚：硬规则",
        "name": "天猫每天 1 白 1 晚",
        "category": "基础硬规则",
        "strength": 100,
        "level": "必须满足",
        "engine": "tmall_coverage",
        "description": "每天必须满足一个天猫白班和一个天猫晚班。",
    },
    {
        "label": "无人休息日优先周六，其次周日",
        "name": "无人休息日优先周六/周日",
        "category": "业务偏好",
        "strength": 82,
        "level": "尽量满足",
        "engine": "prefer_no_rest_weekend",
        "description": "总休息天数小于当月天数时，无人休息日尽量放到周六，不够再放周日。",
    },
    {
        "label": "减少转班，白中/中晚尽量连块",
        "name": "减少转班与连块",
        "category": "健康节奏",
        "strength": 60,
        "level": "优化",
        "engine": "shift_smoothness",
        "description": "减少白晚来回切，白班和中班、晚班和中班尽量连续。",
    },
    {
        "label": "白/中/晚数量尽量均衡",
        "name": "白/中/晚数量均衡",
        "category": "统计优化",
        "strength": 45,
        "level": "优化",
        "engine": "shift_balance",
        "description": "在不破坏硬规则和业务主规则的前提下均衡各班次数。",
    },
    {
        "label": "中班次数目标",
        "name": "中班次数目标",
        "category": "统计优化",
        "strength": 35,
        "level": "提示",
        "engine": "middle_target",
        "description": "中班次数尽量在设置范围内，默认只提示不阻止排班。",
    },
]


class RuleDialog(QDialog):
    def __init__(self, parent=None, rule: Dict[str, Any] | None = None):
        super().__init__(parent)
        self.setWindowTitle("编辑规则")
        self.resize(520, 420)
        self.rule = dict(rule or {})
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.name = QLineEdit(self.rule.get("name", ""))
        self.category = QComboBox()
        self.category.addItems(CATEGORIES)
        self.category.setEditable(True)
        self.category.setCurrentText(self.rule.get("category", "自定义"))
        self.level = QComboBox()
        self.level.addItems(LEVELS)
        self.level.setCurrentText(self.rule.get("level", "提示"))
        self.strength = QSpinBox()
        self.strength.setRange(0, 100)
        self.strength.setValue(int(self.rule.get("strength", 50)))
        self.enabled = QCheckBox("启用")
        self.enabled.setChecked(bool(self.rule.get("enabled", True)))
        self.desc = QTextEdit(self.rule.get("description", ""))
        self.desc.setMinimumHeight(120)
        form.addRow("规则名称", self.name)
        form.addRow("分类", self.category)
        form.addRow("强度", self.strength)
        form.addRow("等级", self.level)
        form.addRow("状态", self.enabled)
        form.addRow("说明", self.desc)
        layout.addLayout(form)
        hint = QLabel("说明：预设规则绑定了内置引擎映射，添加后会参与排班评分/校验。")
        hint.setWordWrap(True)
        hint.setObjectName("Hint")
        layout.addWidget(hint)
        btns = QHBoxLayout()
        btns.addStretch()
        ok = QPushButton("保存")
        cancel = QPushButton("取消")
        ok.clicked.connect(self.accept)
        cancel.clicked.connect(self.reject)
        btns.addWidget(cancel)
        btns.addWidget(ok)
        layout.addLayout(btns)

    def value(self) -> Dict[str, Any]:
        rid = self.rule.get("id") or f"custom_{os.urandom(3).hex()}"
        return {
            "id": rid,
            "name": self.name.text().strip() or "自定义规则",
            "category": self.category.currentText().strip() or "自定义",
            "enabled": self.enabled.isChecked(),
            "strength": int(self.strength.value()),
            "level": self.level.currentText(),
            "locked": bool(self.rule.get("locked", False)),
            "engine": self.rule.get("engine", "custom_note"),
            "description": self.desc.toPlainText().strip(),
            "priority": int(self.rule.get("priority", 9999)),
        }


class RuleTemplateDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("添加预设规则")
        self.resize(560, 300)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("选择一个预设规则。预设规则绑定了内置引擎映射，添加后会参与排班评分/校验。"))
        self.combo = QComboBox()
        for t in RULE_TEMPLATES:
            self.combo.addItem(t["label"])
        layout.addWidget(self.combo)
        self.preview = QTextEdit()
        self.preview.setReadOnly(True)
        self.preview.setMinimumHeight(120)
        layout.addWidget(self.preview)
        self.combo.currentIndexChanged.connect(self.refresh_preview)
        btns = QHBoxLayout()
        btns.addStretch()
        ok = QPushButton("添加")
        cancel = QPushButton("取消")
        ok.clicked.connect(self.accept)
        cancel.clicked.connect(self.reject)
        btns.addWidget(cancel)
        btns.addWidget(ok)
        layout.addLayout(btns)
        self.refresh_preview()

    def refresh_preview(self):
        t = RULE_TEMPLATES[self.combo.currentIndex()]
        self.preview.setPlainText(
            f"规则名称：{t['name']}\n分类：{t['category']}\n"
            f"等级：{t['level']}\n强度：{t['strength']}\n"
            f"引擎映射：{t['engine']}\n说明：{t['description']}")

    def value(self):
        t = dict(RULE_TEMPLATES[self.combo.currentIndex()])
        return {
            "id": f"preset_{t['engine']}_{os.urandom(3).hex()}",
            "name": t["name"],
            "category": t["category"],
            "enabled": True,
            "strength": int(t["strength"]),
            "level": t["level"],
            "locked": False,
            "engine": t["engine"],
            "description": t["description"],
            "priority": 9999,
        }
