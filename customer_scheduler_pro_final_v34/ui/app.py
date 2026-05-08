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

from PySide6.QtCore import Qt, QTimer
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
    "bg": "#fffaf6",
    "sidebar1": "#fff0f7",
    "sidebar2": "#effaf4",
    "card": "#ffffff",
    "line": "#eadff4",
    "text": "#24364b",
    "muted": "#78879a",
    "purple": "#b99cff",
    "purple_light": "#f5f3ff",
    "green": "#84e6aa",
    "green_light": "#d7fbe8",
    "orange": "#ffb76b",
    "orange_light": "#fff0a6",
    "blue": "#9bd5ff",
    "accent": "#8b5cf6",
    "shadow": "rgba(0,0,0,0.04)",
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
        self.setMinimumSize(880, 480)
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
        self.sidebar.setMinimumWidth(120)
        self.sidebar.setMaximumWidth(240)
        self.sidebar.resize(180, 1)
        sl = QVBoxLayout(self.sidebar)
        sl.setContentsMargins(12, 14, 12, 10)
        sl.setSpacing(8)
        title = QLabel("客服排班系统")
        title.setObjectName("AppTitle")
        sub = QLabel("排班工作台 v35")
        sub.setObjectName("SubTitle")
        sl.addWidget(title)
        sl.addWidget(sub)
        sl.addSpacing(8)
        self.nav_buttons = []
        for text in ["排班总览", "核心配置", "规则优先级", "统计导出"]:
            btn = QPushButton(text)
            btn.setCheckable(True)
            btn.setObjectName("NavButton")
            btn.clicked.connect(lambda _, t=text: self.switch_page(t))
            sl.addWidget(btn)
            self.nav_buttons.append(btn)
        sl.addStretch()
        self.user_box = QLabel("当前用户：管理员\n配置：本地保存")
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
        idx = mapping[text]
        self.pages.setCurrentIndex(idx)
        for i, b in enumerate(self.nav_buttons):
            b.setChecked(i == idx)
        self.refresh_all()

    def refresh_all(self):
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

    def collect_from_ui(self):
        self.cfg['year'] = self.overview_page.year_spin.value()
        self.cfg['month'] = self.overview_page.month_spin.value()
        self.cfg = self.config_page.collect(self.cfg)
        self.cfg = normalize_config(self.cfg)
        self.cfg['rule_priority'] = self.rules_page.table_rules()
        self.cfg = normalize_config(self.cfg)
        splitter = getattr(self.overview_page, 'splitter', None)
        if splitter:
            sizes = splitter.sizes()
            if sizes and len(sizes) == 2 and sizes[0] > 0 and sizes[1] > 0:
                self.cfg['_splitter_sizes'] = sizes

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
        self.worker.start()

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
    * {{ font-family: 'PingFang SC','Microsoft YaHei','Segoe UI',Arial,sans-serif; font-size: 12px; }}
    QWidget {{ background: {C['bg']}; color: {C['text']}; }}

    #Sidebar {{ background: qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 {C['sidebar1']}, stop:1 {C['sidebar2']}); border-right: 1px solid {C['line']}; }}
    #AppTitle {{ font-size: 18px; font-weight: 800; }}
    #SubTitle, #Hint, #PageDesc {{ color: {C['muted']}; }}
    #UserBox {{ background: rgba(255,255,255,0.65); border:1px solid {C['line']}; border-radius:10px; padding:8px; color:{C['accent']}; }}

    #NavButton {{ text-align:left; padding:8px 10px; border-radius:10px; border:none; background:rgba(255,255,255,0.35); font-weight:600; }}
    #NavButton:hover {{ background: rgba(255,255,255,0.7); }}
    #NavButton:checked {{ background:#ffffff; color:{C['accent']}; border:1px solid #e9d5ff; }}

    #PageTitle {{ font-size: 20px; font-weight: 900; }}
    #CardTitle {{ font-size: 14px; font-weight: 800; color: {C['text']}; padding-bottom: 2px; }}

    #Card {{ background: {C['card']}; border: 1px solid {C['line']}; border-radius: 12px; padding: 12px; }}
    #SummaryPanel {{ background: {C['card']}; border: 1px solid {C['line']}; border-radius: 12px; }}

    #CardStaff {{ background: {C['card']}; border-left: 3px solid {C['purple']}; border-top: 1px solid {C['line']}; border-right: 1px solid {C['line']}; border-bottom: 1px solid {C['line']}; border-radius: 10px; padding: 12px; }}
    #CardShift {{ background: {C['card']}; border-left: 3px solid {C['blue']}; border-top: 1px solid {C['line']}; border-right: 1px solid {C['line']}; border-bottom: 1px solid {C['line']}; border-radius: 10px; padding: 12px; }}
    #CardRest {{ background: {C['card']}; border-left: 3px solid {C['green']}; border-top: 1px solid {C['line']}; border-right: 1px solid {C['line']}; border-bottom: 1px solid {C['line']}; border-radius: 10px; padding: 12px; }}
    #CardRules {{ background: {C['card']}; border-left: 3px solid {C['accent']}; border-top: 1px solid {C['line']}; border-right: 1px solid {C['line']}; border-bottom: 1px solid {C['line']}; border-radius: 10px; padding: 12px; }}
    #CardOptimize {{ background: {C['card']}; border-left: 3px solid {C['orange']}; border-top: 1px solid {C['line']}; border-right: 1px solid {C['line']}; border-bottom: 1px solid {C['line']}; border-radius: 10px; padding: 12px; }}
    #CardHalf {{ background: {C['card']}; border-left: 3px solid #a78bfa; border-top: 1px solid {C['line']}; border-right: 1px solid {C['line']}; border-bottom: 1px solid {C['line']}; border-radius: 10px; padding: 12px; }}
    #CardJson {{ background: #1e1e2e; border: 1px solid #313244; border-radius: 10px; padding: 12px; }}

    #FormLabel {{ color: #4a5568; font-weight: 600; padding: 2px 0; }}
    #SectionTitle {{ font-size: 13px; font-weight: 800; color: {C['accent']}; padding: 4px 0 2px 0; }}
    #SectionDesc {{ color: {C['muted']}; font-size: 11px; padding: 2px 0 6px 0; }}

    #ImpactNone {{ color: {C['muted']}; font-weight: 500; }}
    #ImpactLight {{ color: #b45309; font-weight: 600; }}
    #ImpactMedium {{ color: #d97706; font-weight: 700; }}
    #ImpactHigh {{ color: #dc2626; font-weight: 800; }}

    QPushButton {{ border:1px solid {C['line']}; background:{C['card']}; min-height:24px; padding:4px 8px; border-radius:4px; font-weight:600; }}
    QPushButton:hover {{ background: #f5f8fc; border-color:#b8c7da; }}
    QPushButton:disabled {{ color:#a7b0bd; background:#f1f4f8; border-color:#e1e7f0; }}
    #Primary {{ background:{C['blue']}; color:white; border:1px solid {C['blue']}; font-weight:800; }}
    #Primary:hover {{ background: #1d4ed8; border-color:#1d4ed8; }}
    #Success {{ background:{C['green_light']}; color:#086347; border:1px solid #a8dec8; }}
    #Success:hover {{ background: #d8f0e5; }}
    #Warn {{ background:{C['orange_light']}; color:#8a4b00; border:1px solid #f0c66a; }}
    #Warn:hover {{ background: #ffedbd; }}
    #Danger {{ background:#fff1f1; color:#b42318; border:1px solid #f3b4b4; }}
    #Danger:hover {{ background: #ffe1e1; }}
    #ToolButton {{ background:#f8fafc; color:#344054; }}
    #ToolButton:hover {{ background:#eef4fb; }}

    QTableWidget {{ background: {C['card']}; alternate-background-color:#f8fafc; border:1px solid {C['line']}; gridline-color: #e4ebf5; border-radius:4px; }}
    QTableWidget::item {{ padding:2px; }}
    QTableWidget::item:selected {{ background:{C['purple_light']}; color:{C['text']}; }}
    QHeaderView::section {{ background: #f2f5f9; padding:4px 3px; border:none; border-right:1px solid {C['line']}; border-bottom:1px solid {C['line']}; font-weight:750; color:{C['text']}; }}
    QLineEdit, QTextEdit, QSpinBox, QComboBox {{ background:{C['card']}; border:1px solid {C['line']}; border-radius:4px; padding:3px 5px; }}
    QComboBox::item {{ text-align: center; background: {C['card']}; color: {C['text']}; }}
    QComboBox::item:selected {{ background: {C['purple_light']}; color: {C['accent']}; }}
    QComboBox QAbstractItemView {{ show-decoration-selected: 0; }}
    QComboBox::indicator {{ width: 0px; height: 0px; }}
    QComboBox QAbstractItemView::indicator {{ width: 0px; height: 0px; }}
    QLineEdit:focus, QTextEdit:focus, QSpinBox:focus, QComboBox:focus {{ border-color: {C['blue']}; }}
    QTextEdit {{ selection-background-color:{C['purple_light']}; }}
    #AdviceBox {{ background: #fffbeb; border:1px solid #f2d489; }}
    QProgressBar {{ border:none; background: #e7edf6; border-radius:4px; text-align:center; font-size:10px; height:16px; color:{C['muted']}; }}
    QProgressBar::chunk {{ border-radius:4px; background: {C['green']}; }}
    QTabWidget::pane {{ border:1px solid {C['line']}; border-radius:8px; background:{C['card']}; top:-1px; }}
    QTabBar::tab {{ background:#f8fafc; border:1px solid {C['line']}; border-bottom:0; border-top-left-radius:4px; border-top-right-radius:4px; padding:6px 10px; margin-right:2px; font-weight:600; color:{C['muted']}; }}
    QTabBar::tab:selected {{ background: {C['card']}; color:{C['accent']}; }}
    QSplitter::handle {{ background: {C['line']}; height: 2px; }}
    QScrollBar:vertical {{ background:{C['bg']}; width:8px; border-radius:4px; }}
    QScrollBar::handle:vertical {{ background:#c5d0df; border-radius:4px; min-height:20px; }}
    QScrollBar::handle:vertical:hover {{ background:#98a8bc; }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height:0; }}
    QScrollBar:horizontal {{ background:{C['bg']}; height:8px; border-radius:4px; }}
    QScrollBar::handle:horizontal {{ background:#c5d0df; border-radius:4px; min-width:20px; }}
    QScrollBar::handle:horizontal:hover {{ background:#98a8bc; }}
    QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width:0; }}

    #MetricSm, #Metric {{ font-size: 20px; font-weight: 900; color: {C['text']}; }}
    #MetricLabel {{ color:{C['muted']}; font-size: 11px; }}
    """


def main():
    app = QApplication(sys.argv)
    app.setStyleSheet(build_stylesheet())
    win = MainWindow()
    win.show()
    sys.exit(app.exec())


if __name__ == '__main__':
    main()
