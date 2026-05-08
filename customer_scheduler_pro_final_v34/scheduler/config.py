# -*- coding: utf-8 -*-
"""Configuration: defaults, normalization, and rule helpers."""
from __future__ import annotations

import calendar
import copy
import time
from typing import Any, Dict, List, Optional, Tuple

LEVELS = ["必须满足", "定性要求", "尽量满足", "优化", "提示"]
CATEGORIES = ["基础硬规则", "业务主规则", "业务偏好", "健康节奏", "统计优化", "自定义"]
SHIFT_OPTIONS = ["休", "白", "中", "晚", "天猫白", "天猫晚"]

PDD_SHIFT_SET = {"白", "中", "晚"}
EARLY_SHIFTS = {"白", "天猫白"}
LATE_SHIFTS = {"晚", "天猫晚"}

RULE_DEFINITIONS: List[Dict[str, Any]] = [
    {
        "id": "fixed_rest_keep", "name": "指定休息必须保留", "category": "基础硬规则",
        "enabled": True, "strength": 100, "level": "必须满足", "locked": True,
        "engine": "fixed_rest", "description": "指定休息日期必须保留，自动排班不得移动。",
    },
    {
        "id": "monthly_rest_fixed", "name": "每人月休天数固定", "category": "基础硬规则",
        "enabled": True, "strength": 100, "level": "必须满足", "locked": True,
        "engine": "monthly_rest_days", "description": "每个人当月休息天数固定，不自动补休。",
    },
    {
        "id": "tmall_daily_coverage", "name": "天猫每天 1 白 1 晚", "category": "基础硬规则",
        "enabled": True, "strength": 100, "level": "必须满足", "locked": True,
        "engine": "tmall_coverage", "description": "每天必须有 1 个天猫白和 1 个天猫晚。",
    },
    {
        "id": "pdd_daily_structure", "name": "拼多多每日结构", "category": "基础硬规则",
        "enabled": True, "strength": 100, "level": "必须满足", "locked": True,
        "engine": "pdd_structure", "description": "拼多多 4 人在岗=2 白 2 晚；3 人在岗=1 白 1 中 1 晚。",
    },
    {
        "id": "forbid_late_to_early", "name": "禁止晚转白", "category": "基础硬规则",
        "enabled": True, "strength": 100, "level": "必须满足", "locked": True,
        "engine": "forbid_late_to_early", "description": "晚/天猫晚后不能直接接白/天猫白。半月调班也不能覆盖。",
    },
    {
        "id": "pdd_half_rotation", "name": "拼多多半个月一转班", "category": "业务主规则",
        "enabled": True, "strength": 96, "level": "定性要求", "locked": False,
        "engine": "pdd_half_rotation", "description": "拼多多排班主轴。上半月 A 组白/中、B 组晚/中；下半月反转，排不开可顺延1~2天。",
    },
    {
        "id": "tmall_half_rotation", "name": "天猫半月固定换班", "category": "业务主规则",
        "enabled": True, "strength": 88, "level": "定性要求", "locked": False,
        "engine": "tmall_rotation", "description": "两个天猫客服半月互换白晚，可按设置顺延。",
    },
    {
        "id": "no_rest_weekend", "name": "无人休息日优先周六/周日", "category": "业务偏好",
        "enabled": True, "strength": 76, "level": "尽量满足", "locked": False,
        "engine": "prefer_no_rest_weekend", "description": "总休息天数小于当月天数时，无人休息日优先周六，其次周日。",
    },
    {
        "id": "work_rest_rhythm", "name": "休息节奏", "category": "健康节奏",
        "enabled": True, "strength": 60, "level": "尽量满足", "locked": False,
        "engine": "work_rest_rhythm", "description": "统一管理休息间隔和最大连续上班；轻微超出只提示，但连续/间隔不得大于9天。",
    },
    {
        "id": "shift_smoothness", "name": "减少转班与连块", "category": "健康节奏",
        "enabled": True, "strength": 50, "level": "优化", "locked": False,
        "engine": "shift_smoothness", "description": "尽量减少白/晚来回切换，白班和中班、晚班和中班尽量连在一起。",
    },
    {
        "id": "shift_balance", "name": "白/中/晚数量均衡", "category": "统计优化",
        "enabled": True, "strength": 45, "level": "优化", "locked": False,
        "engine": "shift_balance", "description": "在不破坏主规则的前提下，让白班、中班、晚班次数更均衡。",
    },
    {
        "id": "middle_target", "name": "中班次数目标", "category": "统计优化",
        "enabled": True, "strength": 35, "level": "提示", "locked": False,
        "engine": "middle_target", "description": "中班次数尽量落在设置范围；默认不阻止排班，只提示。",
    },
]

BUILTIN_RULES = {r["id"]: r for r in RULE_DEFINITIONS}
LOCKED_RULE_IDS = {r["id"] for r in RULE_DEFINITIONS if r.get("locked")}


DEFAULT_CONFIG: Dict[str, Any] = {
    "app_version": "v4.6.0-final-v35",
    "year": 2025,
    "month": 6,
    "pdd_staff": ["文朝阳", "杨琪", "余江龙", "杜慧娟"],
    "tmall_staff": ["罗慧", "舒文浩"],
    "supervisor_name": "客服主管",
    "tmall_cover_staff": ["文朝阳", "杨琪"],
    "previous_last_day_shift": {
        "文朝阳": "天猫晚", "杨琪": "白", "余江龙": "中", "杜慧娟": "晚", "罗慧": "休", "舒文浩": "白",
    },
    "previous_month_context": {},
    "fixed_rest": {},
    "schedule": {},
    "rule_priority": [],
    "_overview_splitter_sizes": [],
    "_splitter_sizes": [],

    "monthly_rest_days": 4,
    "max_consecutive_work": 7,
    "max_consecutive_flex_if_consecutive_rest": 2,
    "max_consecutive_absolute_limit": 9,
    "rest_gap_absolute_limit": 9,
    "strict_max_work_without_consecutive_rest": False,
    "rest_gap_min": 5,
    "rest_gap_max": 7,
    "middle_min": 5,
    "middle_max": 8,
    "white_late_diff_limit": 4,

    "switch_day": 16,
    "first_half_prefer_white": ["文朝阳", "杨琪"],
    "tmall_switch_delay_max": 2,
    "pdd_switch_delay_max": 2,

    "pdd_shift_structure": {
        "4": ["白", "白", "晚", "晚"],
        "3": ["白", "中", "晚"],
    },

    "solver_time_limit_seconds": 75,
    "optimization_rounds": 1200,
    "rest_pool_size": 900,
    "shift_beam_width": 1,
    "random_seed": 202505,
    "max_evaluated_rest_plans": 200,
    "quick_eval_batch_size": 500,

    "shift_beam_diversity_pct": 0.15,
    "shift_random_restarts": 3,
}


def _safe_int(value: Any, default: int, lo: Optional[int] = None, hi: Optional[int] = None) -> int:
    try:
        n = int(value)
    except Exception:
        n = int(default)
    if lo is not None:
        n = max(lo, n)
    if hi is not None:
        n = min(hi, n)
    return n


def default_rule_priorities() -> List[Dict[str, Any]]:
    out = []
    for i, r in enumerate(RULE_DEFINITIONS, 1):
        item = copy.deepcopy(r)
        item["priority"] = i * 10
        out.append(item)
    return out


def normalize_rule_priorities(items: Optional[List[Dict[str, Any]]], *, initial: bool = False) -> List[Dict[str, Any]]:
    if items is None:
        return default_rule_priorities()
    clean: List[Dict[str, Any]] = []
    seen = set()
    for idx, raw in enumerate(items or []):
        if not isinstance(raw, dict):
            continue
        rid = str(raw.get("id", "")).strip()
        if not rid:
            rid = f"custom_{idx+1}_{int(time.time())}"
        if rid in seen:
            continue
        seen.add(rid)
        if rid in BUILTIN_RULES:
            base = copy.deepcopy(BUILTIN_RULES[rid])
            for key in ["name", "category", "enabled", "strength", "level", "description", "priority"]:
                if key in raw:
                    base[key] = raw[key]
            base["locked"] = bool(BUILTIN_RULES[rid].get("locked"))
            base["engine"] = BUILTIN_RULES[rid].get("engine")
            if base["locked"]:
                base["enabled"] = True
                base["level"] = "必须满足"
            item = base
        else:
            item = {
                "id": rid,
                "name": str(raw.get("name", "自定义规则")).strip() or "自定义规则",
                "category": str(raw.get("category", "自定义")).strip() or "自定义",
                "enabled": bool(raw.get("enabled", True)),
                "strength": _safe_int(raw.get("strength", 50), 50, 0, 100),
                "level": str(raw.get("level", "提示")).strip() or "提示",
                "locked": False,
                "engine": str(raw.get("engine", "custom_note")).strip() or "custom_note",
                "description": str(raw.get("description", "")).strip(),
                "priority": _safe_int(raw.get("priority", (idx + 1) * 10), (idx + 1) * 10),
            }
        if item.get("level") not in LEVELS:
            item["level"] = "提示" if item.get("engine") == "custom_note" else "尽量满足"
        item["strength"] = _safe_int(item.get("strength", 50), 50, 0, 100)
        item["priority"] = _safe_int(item.get("priority", (idx + 1) * 10), (idx + 1) * 10)
        clean.append(item)
    existing = {r["id"] for r in clean}
    for rid in LOCKED_RULE_IDS:
        if rid not in existing:
            base = copy.deepcopy(BUILTIN_RULES[rid])
            base["priority"] = 1
            base["enabled"] = True
            base["level"] = "必须满足"
            clean.insert(0, base)
    clean.sort(key=lambda x: (_safe_int(x.get("priority"), 9999), str(x.get("name", ""))))
    for i, item in enumerate(clean, 1):
        item["priority"] = i * 10
    return clean


def rule_candidates(cfg: Dict[str, Any], key: str) -> List[Dict[str, Any]]:
    rows = []
    for r in cfg.get("rule_priority", []) or []:
        if not isinstance(r, dict):
            continue
        if r.get("id") == key or r.get("engine") == key:
            rows.append(r)
    rows.sort(key=lambda r: _safe_int(r.get("priority", 9999), 9999))
    return rows


def rule_enabled(cfg: Dict[str, Any], rid: str) -> bool:
    rows = rule_candidates(cfg, rid)
    return any(bool(r.get("enabled", True)) for r in rows)


def rule_level(cfg: Dict[str, Any], rid: str, default: str = "提示") -> str:
    enabled = [r for r in rule_candidates(cfg, rid) if r.get("enabled", True)]
    if not enabled:
        return default
    order = {v: i for i, v in enumerate(LEVELS)}
    enabled.sort(key=lambda r: (order.get(str(r.get("level", default)), 999), _safe_int(r.get("priority", 9999), 9999)))
    return str(enabled[0].get("level", default))


def rule_strength(cfg: Dict[str, Any], rid: str, default: int = 0) -> int:
    enabled = [r for r in rule_candidates(cfg, rid) if r.get("enabled", True)]
    if not enabled:
        return default
    return max(_safe_int(r.get("strength", default), default, 0, 100) for r in enabled)


def rule_rank_factor(cfg: Dict[str, Any], rid: str) -> float:
    rules = [r for r in cfg.get("rule_priority", []) if r.get("enabled", True)]
    matches = [i for i, r in enumerate(rules) if r.get("id") == rid or r.get("engine") == rid]
    if not matches:
        return 0.0
    n = max(1, len(rules))
    rank = min(matches) + 1
    return 1.0 + ((n - rank) / n) * 1.4


def level_factor(level: str) -> float:
    if "必须" in level:
        return 1000.0
    if "定性" in level:
        return 7.0
    if "尽量" in level:
        return 2.5
    if "优化" in level:
        return 1.2
    return 0.35


def rule_weight(cfg: Dict[str, Any], rid: str, base: float) -> float:
    if not rule_enabled(cfg, rid):
        return 0.0
    strength = rule_strength(cfg, rid, 50) / 50.0
    return base * strength * rule_rank_factor(cfg, rid) * level_factor(rule_level(cfg, rid, "提示"))


def rule_is_hard(cfg: Dict[str, Any], rid: str) -> bool:
    return rule_enabled(cfg, rid) and "必须" in rule_level(cfg, rid, "")


def month_days(year: int, month: int) -> int:
    return calendar.monthrange(year, month)[1]


def weekday_index(year: int, month: int, day: int) -> int:
    from datetime import datetime
    return datetime(year, month, day).weekday()


def weekday_cn(year: int, month: int, day: int) -> str:
    return "一二三四五六日"[weekday_index(year, month, day)]


def is_rest(shift: str) -> bool:
    return not shift or shift == "休"


def is_late_shift(shift: str) -> bool:
    return shift in LATE_SHIFTS


def is_early_shift(shift: str) -> bool:
    return shift in EARLY_SHIFTS


def shift_category(shift: str) -> str:
    if shift in EARLY_SHIFTS:
        return "early"
    if shift == "中":
        return "middle"
    if shift in LATE_SHIFTS:
        return "late"
    return "rest"


def all_staff(cfg: Dict[str, Any]) -> List[str]:
    return list(cfg.get("pdd_staff", [])) + list(cfg.get("tmall_staff", []))


def unique_messages(messages, limit: Optional[int] = None) -> List[str]:
    from typing import Iterable
    seen = set()
    out = []
    for msg in messages or []:
        txt = str(msg).strip()
        if txt and txt not in seen:
            out.append(txt)
            seen.add(txt)
            if limit and len(out) >= limit:
                break
    return out


def rest_blocks(rest_days) -> List[Tuple[int, int]]:
    from typing import Iterable
    days = sorted(set(int(d) for d in rest_days))
    if not days:
        return []
    blocks = []
    start = prev = days[0]
    for d in days[1:]:
        if d == prev + 1:
            prev = d
        else:
            blocks.append((start, prev))
            start = prev = d
    blocks.append((start, prev))
    return blocks


def has_fixed_consecutive_rest(cfg: Dict[str, Any], name: str) -> bool:
    return any(b > a for a, b in rest_blocks(cfg.get("fixed_rest", {}).get(name, [])))


def parse_days_text(text: str, max_day: int) -> List[int]:
    result: List[int] = []
    if not text:
        return result
    text = str(text).replace("，", ",").replace("、", ",").replace(" ", "")
    for part in text.split(","):
        if not part:
            continue
        if "-" in part:
            try:
                a, b = [int(x) for x in part.split("-", 1)]
            except Exception:
                continue
            if a > b:
                a, b = b, a
            result.extend(d for d in range(a, b + 1) if 1 <= d <= max_day)
        else:
            try:
                d = int(part)
                if 1 <= d <= max_day:
                    result.append(d)
            except Exception:
                continue
    return sorted(set(result))


def days_to_text(days) -> str:
    from typing import Iterable
    days = sorted(set(int(d) for d in days))
    if not days:
        return ""
    parts = []
    a = b = days[0]
    for d in days[1:]:
        if d == b + 1:
            b = d
        else:
            parts.append(str(a) if a == b else f"{a}-{b}")
            a = b = d
    parts.append(str(a) if a == b else f"{a}-{b}")
    return ",".join(parts)


def deep_merge(defaults: Dict[str, Any], data: Dict[str, Any]) -> Dict[str, Any]:
    merged = copy.deepcopy(defaults)
    for k, v in (data or {}).items():
        if isinstance(v, dict) and isinstance(merged.get(k), dict):
            merged[k].update(v)
        else:
            merged[k] = v
    return merged


def get_previous_shift(cfg: Dict[str, Any], name: str) -> str:
    ctx = cfg.get("previous_month_context", {}).get(name, {})
    if ctx and isinstance(ctx, dict):
        return str(ctx.get("last_shift", "休")) or "休"
    return cfg.get("previous_last_day_shift", {}).get(name, "休")


def get_consecutive_work_days(cfg: Dict[str, Any], name: str) -> int:
    ctx = cfg.get("previous_month_context", {}).get(name, {})
    if ctx and isinstance(ctx, dict):
        return _safe_int(ctx.get("consecutive_work_days"), 0, 0, 31)
    return 0


def get_last_rest_day(cfg: Dict[str, Any], name: str) -> Optional[int]:
    ctx = cfg.get("previous_month_context", {}).get(name, {})
    if ctx and isinstance(ctx, dict):
        val = ctx.get("last_rest_day")
        if val is not None:
            return _safe_int(val, 0)
    return None


def normalize_config(config: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    raw = config or {}
    cfg = deep_merge(DEFAULT_CONFIG, raw)
    cfg["rule_priority"] = normalize_rule_priorities(
        raw.get("rule_priority") if "rule_priority" in raw else None
    )
    cfg["pdd_staff"] = [str(x).strip() for x in cfg.get("pdd_staff", []) if str(x).strip()]
    cfg["tmall_staff"] = [str(x).strip() for x in cfg.get("tmall_staff", []) if str(x).strip()]
    cfg["tmall_cover_staff"] = [str(x).strip() for x in cfg.get("tmall_cover_staff", []) if str(x).strip()]
    all_names = all_staff(cfg)
    prev = cfg.setdefault("previous_last_day_shift", {})
    for n in all_names:
        prev.setdefault(n, "休")
    y = _safe_int(cfg.get("year"), 2025, 2000, 2100)
    m = _safe_int(cfg.get("month"), 6, 1, 12)
    cfg["year"], cfg["month"] = y, m
    md = month_days(y, m)
    fixed = {}
    for n, days in (cfg.get("fixed_rest", {}) or {}).items():
        if n not in all_names:
            continue
        clean = []
        for d in days:
            d = _safe_int(d, 0)
            if 1 <= d <= md:
                clean.append(d)
        if clean:
            fixed[n] = sorted(set(clean))
    cfg["fixed_rest"] = fixed
    cfg["monthly_rest_days"] = _safe_int(cfg.get("monthly_rest_days"), 4, 0, md)
    cfg["max_consecutive_work"] = _safe_int(cfg.get("max_consecutive_work"), 7, 5, 7)
    cfg["max_consecutive_flex_if_consecutive_rest"] = _safe_int(cfg.get("max_consecutive_flex_if_consecutive_rest"), 2, 0, 2)
    cfg["max_consecutive_absolute_limit"] = _safe_int(cfg.get("max_consecutive_absolute_limit"), 9, 8, 14)
    cfg["rest_gap_absolute_limit"] = _safe_int(cfg.get("rest_gap_absolute_limit"), 9, cfg.get("rest_gap_max", 7), md)
    cfg["strict_max_work_without_consecutive_rest"] = bool(cfg.get("strict_max_work_without_consecutive_rest", False))
    cfg["rest_gap_min"] = _safe_int(cfg.get("rest_gap_min"), 5, 5, md)
    cfg["rest_gap_max"] = _safe_int(cfg.get("rest_gap_max"), 7, max(5, cfg["rest_gap_min"]), md)
    cfg["middle_min"] = _safe_int(cfg.get("middle_min"), 5, 0, md)
    cfg["middle_max"] = _safe_int(cfg.get("middle_max"), 8, cfg["middle_min"], md)
    cfg["white_late_diff_limit"] = _safe_int(cfg.get("white_late_diff_limit"), 4, 0, md)
    cfg["switch_day"] = _safe_int(cfg.get("switch_day"), 16, 2, md)
    cfg["tmall_switch_delay_max"] = _safe_int(cfg.get("tmall_switch_delay_max"), 2, 0, 5)
    cfg["pdd_switch_delay_max"] = _safe_int(cfg.get("pdd_switch_delay_max"), 2, 0, 5)
    cfg["solver_time_limit_seconds"] = _safe_int(cfg.get("solver_time_limit_seconds"), 75, 10, 300)
    cfg["optimization_rounds"] = _safe_int(cfg.get("optimization_rounds"), 1200, 100, 100000)
    cfg["rest_pool_size"] = _safe_int(cfg.get("rest_pool_size"), 900, 50, 50000)
    cfg["shift_beam_width"] = _safe_int(cfg.get("shift_beam_width"), 1, 1, 3000)
    cfg["max_evaluated_rest_plans"] = _safe_int(cfg.get("max_evaluated_rest_plans"), 200, 10, 5000)
    cfg["quick_eval_batch_size"] = _safe_int(cfg.get("quick_eval_batch_size"), 500, 100, 5000)
    cfg["shift_beam_diversity_pct"] = max(0.0, min(0.5, float(cfg.get("shift_beam_diversity_pct", 0.15))))
    cfg["shift_random_restarts"] = _safe_int(cfg.get("shift_random_restarts"), 3, 0, 20)
    if not cfg.get("first_half_prefer_white"):
        half = max(1, len(cfg["pdd_staff"]) // 2)
        cfg["first_half_prefer_white"] = cfg["pdd_staff"][:half]
    else:
        cfg["first_half_prefer_white"] = [n for n in cfg.get("first_half_prefer_white", []) if n in cfg.get("pdd_staff", [])]
    default_structure = {"4": ["白", "白", "晚", "晚"], "3": ["白", "中", "晚"]}
    raw_structure = cfg.setdefault("pdd_shift_structure", default_structure)
    if not isinstance(raw_structure, dict):
        raw_structure = default_structure
    for k in ["4", "3"]:
        if k not in raw_structure or not isinstance(raw_structure.get(k), list):
            raw_structure[k] = list(default_structure[k])
    prev_ctx = cfg.setdefault("previous_month_context", {})
    if not isinstance(prev_ctx, dict):
        prev_ctx = {}
        cfg["previous_month_context"] = prev_ctx
    return cfg
