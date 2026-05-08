# -*- coding: utf-8 -*-
"""Main application window."""
from __future__ import annotations

import warnings
warnings.filterwarnings("ignore", ".*Failed to disconnect.*")
warnings.filterwarnings("ignore", ".*missing font family.*")

import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List

from PySide6.QtCore import Qt, QThread, QTimer
from PySide6.QtWidgets import (
    QApplication, QFileDialog, QFrame, QHBoxLayout, QLabel,
    QLineEdit, QMainWindow, QMessageBox, QPushButton, QStackedWidget,
    QVBoxLayout, QWidget,
)

from scheduler.config import (
    DEFAULT_CONFIG, normalize_config, normalize_rule_priorities,
)
from scheduler.validate import summarize_schedule
from scheduler.config import month_days, weekday_cn, all_staff

from ui.worker import SchedulerWorker
from ui.overview import OverviewPage
from ui.config_page import ConfigPage
from ui.rules_page import RulesPage
from ui.stats_page import StatsPage
from ui.dialogs import RuleDialog, RuleTemplateDialog

APP_NAME = "CustomerSchedulerPro"

C = {
    "bg": "#f5f7fb",
    "sidebar1": "#111827",
    "sidebar2": "#172033",
    "card": "#ffffff",
    "card_soft": "#f8fafc",
    "line": "#d9e2ef",
    "line_soft": "#e7edf5",
    "text": "#172033",
    "muted": "#64748b",
    "accent": "#2563eb",
    "accent_dark": "#1d4ed8",
    "accent_soft": "#dbeafe",
    "green": "#16a34a",
    "green_soft": "#dcfce7",
    "orange": "#f59e0b",
    "orange_soft": "#fff7ed",
    "red": "#dc2626",
    "red_soft": "#fef2f2",
    "cyan": "#0891b2",
    "cyan_soft": "#ecfeff",
}


def get_config_dir() -> Path:
    appdata = os.getenv("APPDATA")
    if appdata:
        cfg_dir = Path(appdata) / APP_NAME
    else:
        cfg_dir = Path.home() / ".CustomerSchedulerPro"
    cfg_dir.mkdir(parents=True, exist_ok=True)
    return cfg_dir


CONFIG_DIR = get_config_dir()
CONFIG_FILE = CONFIG_DIR / "scheduler_config.json"
APP_DIR = Path(__file__).resolve().parent.parent
LEGACY_CONFIG_FILE = APP_DIR / "scheduler_config.json"


def read_config() -> Dict[str, Any]:
    if CONFIG_FILE.exists():
        try:
            return normalize_config(json.loads(CONFIG_FILE.read_text(encoding="utf-8")))
        except Exception:
            pass
    if LEGACY_CONFIG_FILE.exists():
        try:
            cfg = normalize_config(json.loads(LEGACY_CONFIG_FILE.read_text(encoding="utf-8")))
            save_config(cfg)
            return cfg
        except Exception:
            pass
    return normalize_config(DEFAULT_CONFIG)


def save_config(cfg: Dict[str, Any]):
    cfg = normalize_config(cfg)
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    CONFIG_FILE.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.cfg = read_config()
        self.result: Dict[str, Any] = {}
        self.worker: SchedulerWorker | None = None
        self._generation_cancelled_by_user = False
        self.setWindowTitle("客服排班系统 Pro Final v35")
        self.setMinimumSize(1120, 700)
        self.resize(1440, 860)
        self._geometry_ready = False
        self._geometry_timer = QTimer(self)
        self._geometry_timer.setSingleShot(True)
        self._geometry_timer.timeout.connect(self.save_window_geometry)
        self.init_ui()
        self.restore_window_geometry()
        self.refresh_all()
        self._geometry_ready = True

    def restore_window_geometry(self):
        geo = self.cfg.get("window_geometry", {}) if isinstance(
            self.cfg.get("window_geometry", {}), dict) else {}
        try:
            w = int(geo.get("width", 1440))
            h = int(geo.get("height", 860))
            x = geo.get("x")
            y = geo.get("y")
            self.resize(max(1100, w), max(720, h))
            if x is not None and y is not None:
                self.move(int(x), int(y))
        except Exception:
            pass

    def save_window_geometry(self):
        if not getattr(self, "_geometry_ready", False):
            return
        self.cfg["window_geometry"] = {
            "x": int(self.x()), "y": int(self.y()),
            "width": int(self.width()), "height": int(self.height()),
        }
        try:
            save_config(self.cfg)
        except Exception:
            pass

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if getattr(self, "_geometry_ready", False):
            self._geometry_timer.start(500)

    def moveEvent(self, event):
        super().moveEvent(event)
        if getattr(self, "_geometry_ready", False):
            self._geometry_timer.start(500)

    def init_ui(self):
        root = QWidget()
        self.setCentralWidget(root)
        main = QHBoxLayout(root)
        main.setContentsMargins(0, 0, 0, 0)
        main.setSpacing(0)

        self.sidebar = QFrame()
        self.sidebar.setObjectName("Sidebar")
        self.sidebar.setMinimumWidth(188)
        self.sidebar.setMaximumWidth(220)
        self.sidebar.resize(204, 1)
        sl = QVBoxLayout(self.sidebar)
        sl.setContentsMargins(18, 22, 18, 16)
        sl.setSpacing(10)
        title = QLabel("客服排班系统")
        title.setObjectName("AppTitle")
        sub = QLabel("Customer Scheduler Pro")
        sub.setObjectName("SubTitle")
        sl.addWidget(title)
        sl.addWidget(sub)
        sl.addSpacing(18)
        self.nav_buttons = []
        for text in ["排班总览", "核心配置", "规则优先级", "统计导出"]:
            btn = QPushButton(text)
            btn.setCheckable(True)
            btn.setObjectName("NavButton")
            btn.clicked.connect(lambda _, t=text: self.switch_page(t))
            sl.addWidget(btn)
            self.nav_buttons.append(btn)
        sl.addStretch()
        self.user_box = QLabel("管理员\n配置已本地保存")
        self.user_box.setObjectName("UserBox")
        sl.addWidget(self.user_box)
        main.addWidget(self.sidebar)

        self.pages = QStackedWidget()
        main.addWidget(self.pages)

        self.overview_page = OverviewPage()
        self.pages.addWidget(self.overview_page)
        self.config_page = ConfigPage()
        self.pages.addWidget(self.config_page)
        self.rules_page = RulesPage()
        self.pages.addWidget(self.rules_page)
        self.stats_page = StatsPage()
        self.pages.addWidget(self.stats_page)

        self.nav_buttons[0].setChecked(True)

    def switch_page(self, text):
        mapping = {"排班总览": 0, "核心配置": 1, "规则优先级": 2, "统计导出": 3}
        self.capture_overview_layout()
        idx = mapping[text]
        self.pages.setCurrentIndex(idx)
        for i, b in enumerate(self.nav_buttons):
            b.setChecked(i == idx)
        self.refresh_page(idx)

    def refresh_all(self):
        self.capture_overview_layout()
        self.cfg = normalize_config(self.cfg)
        self.overview_page.refresh(
            self.cfg, self.result,
            self.collect_from_ui, self.save_from_ui, self.generate,
            self.cancel_generation, self.export_excel,
            self.clear_schedule)
        self.config_page.refresh(
            self.cfg,
            self.save_and_generate, self.save_from_ui,
            self.apply_json, self.export_config, self.import_config,
            self.reset_config, self.clear_fixed_rest)
        self.rules_page.refresh(
            self.cfg,
            self.add_rule, self.add_preset_rule, self.edit_rule,
            self.delete_rule, lambda: self.move_rule(-1),
            lambda: self.move_rule(1), self.top_rule,
            self.apply_rule_table, self.restore_rules)
        self.stats_page.refresh(self.cfg, self.export_excel)

    def refresh_page(self, idx: int | None = None):
        self.capture_overview_layout()
        self.cfg = normalize_config(self.cfg)
        if idx is None:
            idx = self.pages.currentIndex()
        if idx == 0:
            self.overview_page.refresh(
                self.cfg, self.result,
                self.collect_from_ui, self.save_from_ui, self.generate,
                self.cancel_generation, self.export_excel,
                self.clear_schedule)
        elif idx == 1:
            self.config_page.refresh(
                self.cfg,
                self.save_and_generate, self.save_from_ui,
                self.apply_json, self.export_config, self.import_config,
                self.reset_config, self.clear_fixed_rest)
        elif idx == 2:
            self.rules_page.refresh(
                self.cfg,
                self.add_rule, self.add_preset_rule, self.edit_rule,
                self.delete_rule, lambda: self.move_rule(-1),
                lambda: self.move_rule(1), self.top_rule,
                self.apply_rule_table, self.restore_rules)
        elif idx == 3:
            self.stats_page.refresh(self.cfg, self.export_excel)

    def collect_from_ui(self):
        self.cfg['year'] = self.overview_page.year_spin.value()
        self.cfg['month'] = self.overview_page.month_spin.value()
        self.cfg = self.config_page.collect(self.cfg)
        self.cfg = normalize_config(self.cfg)
        self.cfg['rule_priority'] = self.rules_page.table_rules()
        self.cfg = normalize_config(self.cfg)
        self.capture_overview_layout()

    def capture_overview_layout(self):
        overview = getattr(self, 'overview_page', None)
        if not overview:
            return
        layout_sources = [
            ('main_splitter', '_overview_splitter_sizes'),
            ('splitter', '_splitter_sizes'),
        ]
        for attr, key in layout_sources:
            splitter = getattr(overview, attr, None)
            if not splitter:
                continue
            sizes = splitter.sizes()
            if sizes and len(sizes) == 2 and sizes[0] > 0 and sizes[1] > 0:
                self.cfg[key] = sizes

    def save_from_ui(self):
        self.collect_from_ui()
        save_config(self.cfg)
        self.refresh_all()
        QMessageBox.information(self, "已保存", "配置已保存到本地。")

    def save_and_generate(self):
        self.collect_from_ui()
        save_config(self.cfg)
        self.refresh_all()
        self.switch_page("排班总览")
        self.generate()

    def apply_rule_table(self, silent=False):
        self.cfg['rule_priority'] = self.rules_page.table_rules()
        self.cfg = normalize_config(self.cfg)
        if not silent:
            save_config(self.cfg)
            self.refresh_all()
            QMessageBox.information(self, '已应用', '规则优先级已应用到排班引擎。')

    def add_rule(self):
        dlg = RuleDialog(self)
        if dlg.exec() == RuleDialog.DialogCode.Accepted:
            rules = self.rules_page.table_rules()
            item = dlg.value()
            item['priority'] = (len(rules) + 1) * 10
            rules.append(item)
            self.cfg['rule_priority'] = normalize_rule_priorities(rules)
            self.refresh_rules_only()

    def add_preset_rule(self):
        dlg = RuleTemplateDialog(self)
        if dlg.exec() == RuleTemplateDialog.DialogCode.Accepted:
            rules = self.rules_page.table_rules()
            item = dlg.value()
            item['priority'] = (len(rules) + 1) * 10
            rules.append(item)
            self.cfg['rule_priority'] = normalize_rule_priorities(rules)
            self.refresh_rules_only()
            QMessageBox.information(self, '已添加预设', '预设规则已添加。')

    def edit_rule(self):
        row = self.rules_page.selected_row()
        if row < 0:
            return
        rules = self.rules_page.table_rules()
        r = rules[row]
        dlg = RuleDialog(self, r)
        if r.get('locked'):
            dlg.name.setEnabled(False)
            dlg.category.setEnabled(False)
            dlg.level.setEnabled(False)
            dlg.enabled.setEnabled(False)
        if dlg.exec() == RuleDialog.DialogCode.Accepted:
            rules[row] = dlg.value()
            rules[row]['priority'] = (row + 1) * 10
            self.cfg['rule_priority'] = normalize_rule_priorities(rules)
            self.refresh_rules_only()

    def delete_rule(self):
        row = self.rules_page.selected_row()
        if row < 0:
            return
        rules = self.rules_page.table_rules()
        r = rules[row]
        if r.get('locked'):
            QMessageBox.warning(self, '不能删除', '基础硬规则不可删除。')
            return
        rules.pop(row)
        self.cfg['rule_priority'] = normalize_rule_priorities(rules)
        self.refresh_rules_only()

    def move_rule(self, delta):
        row = self.rules_page.selected_row()
        if row < 0:
            return
        rules = self.rules_page.table_rules()
        new = row + delta
        if not (0 <= new < len(rules)):
            return
        rules[row], rules[new] = rules[new], rules[row]
        for i, r in enumerate(rules):
            r['priority'] = (i + 1) * 10
        self.cfg['rule_priority'] = normalize_rule_priorities(rules)
        self.refresh_rules_only()
        self.rules_page.select_row(new)

    def top_rule(self):
        row = self.rules_page.selected_row()
        if row <= 0:
            return
        rules = self.rules_page.table_rules()
        item = rules.pop(row)
        rules.insert(0, item)
        for i, r in enumerate(rules):
            r['priority'] = (i + 1) * 10
        self.cfg['rule_priority'] = normalize_rule_priorities(rules)
        self.refresh_rules_only()
        self.rules_page.select_row(0)

    def restore_rules(self):
        from scheduler.config import default_rule_priorities
        self.cfg['rule_priority'] = default_rule_priorities()
        self.refresh_rules_only()

    def refresh_rules_only(self):
        self.rules_page.refresh(
            self.cfg,
            self.add_rule, self.add_preset_rule, self.edit_rule,
            self.delete_rule, lambda: self.move_rule(-1),
            lambda: self.move_rule(1), self.top_rule,
            self.apply_rule_table, self.restore_rules)

    def generate(self):
        self.collect_from_ui()
        save_config(self.cfg)
        if self.worker and self.worker.isRunning():
            QMessageBox.information(self, '正在生成', '排班正在计算中。')
            return
        self._generation_cancelled_by_user = False
        self.overview_page.progress.setValue(0)
        self.overview_page.progress.setFormat('准备生成...')
        self.overview_page.generate_btn.setEnabled(False)
        self.overview_page.cancel_btn.setEnabled(True)
        self.worker = SchedulerWorker(self.cfg)
        self.worker.progress.connect(
            lambda p, m, r: (self.overview_page.progress.setValue(p),
                             self.overview_page.progress.setFormat(
                                 f"{p}%  {m}  剩余{r}s")))
        self.worker.finished.connect(self.on_generated)
        self.worker.start(QThread.Priority.LowPriority)

    def cancel_generation(self):
        if self.worker and self.worker.isRunning():
            self._generation_cancelled_by_user = True
            self.overview_page.progress.setFormat('正在取消，请稍候...')
            self.overview_page.cancel_btn.setEnabled(False)
            self.worker.cancel()
        else:
            self.overview_page.progress.setFormat('当前没有正在生成的任务')

    def on_generated(self, result):
        self.overview_page.generate_btn.setEnabled(True)
        self.overview_page.cancel_btn.setEnabled(False)
        self.result = result
        if result.get('canceled') or self._generation_cancelled_by_user:
            self.overview_page.progress.setValue(0)
            self.overview_page.progress.setFormat('已取消生成')
            self._generation_cancelled_by_user = False
            return
        if result.get('schedule'):
            self.cfg['schedule'] = result['schedule']
            save_config(self.cfg)
        self.refresh_all()
        if not result.get('ok'):
            QMessageBox.warning(
                self, '需要检查',
                "\n".join(result.get('validation', {}).get('errors', [])[:8])
                or '未找到完全合格的排班。')
        else:
            QMessageBox.information(self, '完成', '已从多轮候选中选择当前最优排班。')

    def clear_schedule(self):
        reply = QMessageBox.question(
            self, '清空排班', '确定要清空当前排班结果吗？此操作不可撤销。',
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No)
        if reply == QMessageBox.StandardButton.Yes:
            self.cfg['schedule'] = {}
            self.result = {}
            save_config(self.cfg)
            self.refresh_all()
            QMessageBox.information(self, '已清空', '排班结果已清空。')

    def clear_fixed_rest(self):
        for i in range(self.config_page.fixed_table.rowCount()):
            edit = self.config_page.fixed_table.cellWidget(i, 1)
            if isinstance(edit, QLineEdit):
                edit.clear()
            impact = self.config_page.fixed_table.item(i, 2)
            if impact:
                impact.setText("无")

    def export_excel(self):
        self.collect_from_ui()
        sched = self.cfg.get('schedule') or {}
        if not sched:
            QMessageBox.warning(self, '没有排班', '请先生成排班。')
            return
        path, _ = QFileDialog.getSaveFileName(
            self, '导出 Excel',
            f"{self.cfg['month']}月客服自动排班.xlsx", "Excel (*.xlsx)")
        if not path:
            return
        try:
            from openpyxl import Workbook
            from openpyxl.utils import get_column_letter
            from openpyxl.styles import Alignment, PatternFill, Font, Border, Side
            wb = Workbook()
            ws = wb.active
            ws.title = '排班表'
            md = month_days(int(self.cfg['year']), int(self.cfg['month']))
            names = all_staff(self.cfg) + (
                [self.cfg.get('supervisor_name', '客服主管')]
                if self.cfg.get('supervisor_name', '客服主管') in sched else [])
            ws.cell(1, 1, '客服姓名')
            for d in range(1, md + 1):
                ws.cell(1, d + 1, f"{d}({weekday_cn(int(self.cfg['year']), int(self.cfg['month']), d)})")
            for r, n in enumerate(names, 2):
                ws.cell(r, 1, n)
                for d in range(1, md + 1):
                    ws.cell(r, d + 1, sched.get(n, {}).get(str(d), ''))
            colors = {'白': 'DCFCE7', '中': 'FEF3C7', '晚': 'DBEAFE',
                      '天猫白': 'EDE9FE', '天猫晚': 'E0F2FE', '休': 'F3F4F6'}
            thin = Side(style='thin', color='DDDDDD')
            for row in ws.iter_rows():
                for cell in row:
                    cell.alignment = Alignment(horizontal='center', vertical='center')
                    cell.border = Border(left=thin, right=thin, top=thin, bottom=thin)
                    if cell.value in colors:
                        cell.fill = PatternFill('solid', fgColor=colors[cell.value])
            ws.column_dimensions['A'].width = 14
            for col in range(2, md + 2):
                ws.column_dimensions[get_column_letter(col)].width = 10
            ws2 = wb.create_sheet('统计')
            rows = summarize_schedule(self.cfg, sched)
            headers = ['姓名', '休', '白', '中', '晚', '天猫白', '天猫晚', '转班次数']
            ws2.append(headers)
            for row in rows:
                ws2.append([row.get(h, '') for h in headers])
            wb.save(path)
            QMessageBox.information(self, '导出完成', path)
        except Exception as e:
            QMessageBox.critical(self, '导出失败', str(e))

    def apply_json(self):
        try:
            self.cfg = normalize_config(
                json.loads(self.config_page.json_edit.toPlainText()))
            save_config(self.cfg)
            self.refresh_all()
            QMessageBox.information(self, '已应用', 'JSON配置已应用。')
        except Exception as e:
            QMessageBox.critical(self, 'JSON错误', str(e))

    def export_config(self):
        path, _ = QFileDialog.getSaveFileName(
            self, '导出配置', 'scheduler_config_backup.json', 'JSON (*.json)')
        if path:
            self.collect_from_ui()
            Path(path).write_text(
                json.dumps(self.cfg, ensure_ascii=False, indent=2), encoding='utf-8')

    def import_config(self):
        path, _ = QFileDialog.getOpenFileName(
            self, '导入配置', '', 'JSON (*.json)')
        if path:
            try:
                self.cfg = normalize_config(
                    json.loads(Path(path).read_text(encoding='utf-8')))
                save_config(self.cfg)
                self.refresh_all()
            except Exception as e:
                QMessageBox.critical(self, '导入失败', str(e))

    def reset_config(self):
        if QMessageBox.question(self, '恢复默认', '确定恢复默认配置？') == QMessageBox.StandardButton.Yes:
            self.cfg = normalize_config(DEFAULT_CONFIG)
            self.result = {}
            save_config(self.cfg)
            self.refresh_all()


def build_stylesheet() -> str:
    return f"""
    * {{ font-family: 'PingFang SC','Microsoft YaHei','Segoe UI',Arial,sans-serif; font-size: 13px; }}
    QWidget {{ background: {C['bg']}; color: {C['text']}; }}

    #Sidebar {{ background: qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 {C['sidebar1']}, stop:1 {C['sidebar2']}); border-right: 1px solid #0f172a; }}
    #AppTitle {{ background: transparent; color: #f8fafc; font-size: 19px; font-weight: 850; }}
    #SubTitle {{ background: transparent; color: #94a3b8; font-size: 12px; }}
    #Hint, #PageDesc {{ color: {C['muted']}; }}
    #UserBox {{ background: rgba(255,255,255,0.07); border:1px solid rgba(255,255,255,0.12); border-radius:8px; padding:10px; color:#cbd5e1; line-height: 150%; }}

    #NavButton {{ text-align:left; padding:10px 12px; border-radius:7px; border:1px solid transparent; background:transparent; color:#cbd5e1; font-weight:650; }}
    #NavButton:hover {{ background: rgba(255,255,255,0.08); color:#ffffff; }}
    #NavButton:checked {{ background:#ffffff; color:{C['accent']}; border:1px solid rgba(255,255,255,0.2); }}

    #PageTitle {{ font-size: 22px; font-weight: 850; color:{C['text']}; }}
    #CardTitle {{ font-size: 14px; font-weight: 800; color: {C['text']}; padding-bottom: 4px; }}
    #Card QLabel#Hint, #Card QLabel {{ line-height: 145%; }}

    #Card, #SummaryPanel, #CardStaff, #CardShift, #CardRest, #CardRules, #CardOptimize, #CardHalf {{
        background: {C['card']};
        border: 1px solid {C['line_soft']};
        border-radius: 8px;
    }}
    #CardStaff {{ border-top: 3px solid {C['accent']}; }}
    #CardShift {{ border-top: 3px solid {C['cyan']}; }}
    #CardRest {{ border-top: 3px solid {C['green']}; }}
    #CardRules {{ border-top: 3px solid #475569; }}
    #CardOptimize {{ border-top: 3px solid {C['orange']}; }}
    #CardHalf {{ border-top: 3px solid #7c3aed; }}
    #CardJson {{ background: #1e1e2e; border: 1px solid #313244; border-radius: 10px; padding: 12px; }}

    #FormLabel {{ color: #475569; font-weight: 650; padding: 2px 0; }}
    #SectionTitle {{ font-size: 13px; font-weight: 800; color: {C['accent_dark']}; padding: 4px 0 2px 0; }}
    #SectionDesc {{ color: {C['muted']}; font-size: 11px; padding: 2px 0 6px 0; }}

    #ImpactNone {{ color: {C['muted']}; font-weight: 500; }}
    #ImpactLight {{ color: #b45309; font-weight: 600; }}
    #ImpactMedium {{ color: #d97706; font-weight: 700; }}
    #ImpactHigh {{ color: #dc2626; font-weight: 800; }}

    QPushButton {{ border:1px solid {C['line']}; background:{C['card']}; min-height:28px; padding:5px 11px; border-radius:6px; font-weight:650; }}
    QPushButton:hover {{ background: #f8fafc; border-color:#b8c7da; }}
    QPushButton:pressed {{ background:#eef2f7; }}
    QPushButton:disabled {{ color:#a7b0bd; background:#eef2f7; border-color:#dde5ef; }}
    #Primary {{ background:{C['accent']}; color:white; border:1px solid {C['accent']}; font-weight:800; }}
    #Primary:hover {{ background: {C['accent_dark']}; border-color:{C['accent_dark']}; }}
    #Success {{ background:{C['green_soft']}; color:#166534; border:1px solid #bbf7d0; }}
    #Success:hover {{ background: #c7f5d8; }}
    #Warn {{ background:{C['orange_soft']}; color:#9a3412; border:1px solid #fed7aa; }}
    #Warn:hover {{ background: #ffedd5; }}
    #Danger {{ background:{C['red_soft']}; color:#b91c1c; border:1px solid #fecaca; }}
    #Danger:hover {{ background: #fee2e2; }}
    #ToolButton {{ background:#f8fafc; color:#334155; }}
    #ToolButton:hover {{ background:#eef4fb; }}

    QTableWidget {{ background: {C['card']}; alternate-background-color:#f8fafc; border:1px solid {C['line']}; gridline-color: {C['line_soft']}; border-radius:6px; }}
    QTableWidget::item {{ padding:4px; border: 0; }}
    QTableWidget::item:selected {{ background:{C['accent_soft']}; color:{C['text']}; }}
    QHeaderView::section {{ background: #eef2f7; padding:6px 4px; border:none; border-right:1px solid {C['line']}; border-bottom:1px solid {C['line']}; font-weight:750; color:#334155; }}
    QLineEdit, QTextEdit, QSpinBox, QComboBox {{ background:{C['card']}; border:1px solid {C['line']}; border-radius:6px; padding:5px 7px; }}
    QComboBox::item {{ text-align: center; background: {C['card']}; color: {C['text']}; }}
    QComboBox::item:selected {{ background: {C['accent_soft']}; color: {C['accent_dark']}; }}
    QComboBox QAbstractItemView {{ show-decoration-selected: 0; }}
    QComboBox::indicator {{ width: 0px; height: 0px; }}
    QComboBox QAbstractItemView::indicator {{ width: 0px; height: 0px; }}
    QLineEdit:focus, QTextEdit:focus, QSpinBox:focus, QComboBox:focus {{ border-color: {C['accent']}; }}
    QTextEdit {{ selection-background-color:{C['accent_soft']}; }}
    #AdviceBox {{ background: #fffdf5; border:1px solid #fde68a; }}
    QProgressBar {{ border:none; background: #e2e8f0; border-radius:5px; text-align:center; font-size:10px; height:16px; color:{C['muted']}; }}
    QProgressBar::chunk {{ border-radius:5px; background: {C['accent']}; }}
    QTabWidget {{ background: transparent; }}
    QTabWidget::pane {{ border:1px solid {C['line']}; border-radius:8px; background:{C['card']}; top:-1px; }}
    QTabWidget::tab-bar {{ left: 0; background: transparent; }}
    QTabBar {{ background: {C['bg']}; border: 0; }}
    #ConfigTabs {{ background: {C['bg']}; }}
    #ConfigTabs::pane {{ border:1px solid {C['line']}; border-radius:8px; background:{C['card']}; top:-1px; }}
    #ConfigTabs::tab-bar {{ background: {C['bg']}; }}
    #ConfigTabs QTabBar {{ background: {C['bg']}; border:0; }}
    QTabBar::tab {{
        background:#eef2f7;
        border:1px solid {C['line']};
        border-bottom:0;
        border-top-left-radius:6px;
        border-top-right-radius:6px;
        padding:8px 16px;
        margin-right:3px;
        font-weight:650;
        color:{C['muted']};
    }}
    QTabBar::tab:hover {{ background:#f8fafc; color:{C['text']}; }}
    QTabBar::tab:selected {{
        background: {C['card']};
        color:{C['accent_dark']};
        border-top:2px solid {C['accent']};
        padding-top:7px;
    }}
    QSplitter::handle {{ background: {C['line_soft']}; height: 3px; }}
    QScrollBar:vertical {{ background:{C['bg']}; width:8px; border-radius:4px; }}
    QScrollBar::handle:vertical {{ background:#c5d0df; border-radius:4px; min-height:20px; }}
    QScrollBar::handle:vertical:hover {{ background:#98a8bc; }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height:0; }}
    QScrollBar:horizontal {{ background:{C['bg']}; height:8px; border-radius:4px; }}
    QScrollBar::handle:horizontal {{ background:#c5d0df; border-radius:4px; min-width:20px; }}
    QScrollBar::handle:horizontal:hover {{ background:#98a8bc; }}
    QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width:0; }}

    #MetricSm, #Metric {{ font-size: 22px; font-weight: 850; color: {C['text']}; }}
    #MetricLabel {{ color:{C['muted']}; font-size: 12px; }}
    """


def main():
    app = QApplication(sys.argv)
    app.setStyleSheet(build_stylesheet())
    win = MainWindow()
    win.show()
    sys.exit(app.exec())


if __name__ == '__main__':
    main()
