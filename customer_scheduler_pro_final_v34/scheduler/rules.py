# -*- coding: utf-8 -*-
"""Rule-specific scoring and transition helpers."""
from __future__ import annotations

from collections import Counter
from typing import Any, Dict, List, Optional, Tuple

from scheduler.config import (
    PDD_SHIFT_SET, EARLY_SHIFTS, LATE_SHIFTS,
    _safe_int, all_staff, has_fixed_consecutive_rest, is_early_shift,
    is_late_shift, is_rest, month_days, rule_enabled, rule_is_hard,
    rule_level, rule_weight, shift_category, weekday_index,
)


def desired_no_rest_days(cfg: Dict[str, Any]) -> List[int]:
    if not rule_enabled(cfg, "no_rest_weekend"):
        return []
    y, m = int(cfg["year"]), int(cfg["month"])
    md = month_days(y, m)
    total_rest = int(cfg.get("monthly_rest_days", 4)) * len(all_staff(cfg))
    need = max(0, md - total_rest)
    if need <= 0:
        return []
    fixed_days = set()
    for days in cfg.get("fixed_rest", {}).values():
        fixed_days.update(int(d) for d in days)
    saturdays = [d for d in range(1, md + 1) if weekday_index(y, m, d) == 5 and d not in fixed_days]
    sundays = [d for d in range(1, md + 1) if weekday_index(y, m, d) == 6 and d not in fixed_days]
    weekdays = [d for d in range(1, md + 1) if weekday_index(y, m, d) not in (5, 6) and d not in fixed_days]
    return (saturdays + sundays + weekdays)[:need]


def max_work_streak_from_rest(rest_days, days_count: int, previous_shift: str = "休",
                              previous_streak: int = 0) -> int:
    rests = set(rest_days)
    streak = previous_streak if previous_shift and previous_shift != "休" else 0
    best = streak
    for d in range(1, days_count + 1):
        if d in rests:
            streak = 0
        else:
            streak += 1
            best = max(best, streak)
    return best


def max_consecutive_allowed_for_staff(cfg: Dict[str, Any], name: str) -> int:
    base = _safe_int(cfg.get("max_consecutive_work"), 7, 5, 7)
    if has_fixed_consecutive_rest(cfg, name):
        return min(month_days(int(cfg["year"]), int(cfg["month"])),
                   base + _safe_int(cfg.get("max_consecutive_flex_if_consecutive_rest"), 2, 0, 2))
    return base


def pdd_rotation_active(cfg: Dict[str, Any]) -> bool:
    return rule_enabled(cfg, "pdd_half_rotation")


def pdd_rotation_strict(cfg: Dict[str, Any]) -> bool:
    return pdd_rotation_active(cfg) and "严格" in rule_level(cfg, "pdd_half_rotation", "")


def pdd_role(cfg: Dict[str, Any], name: str, day: int, *,
             effective_switch: Optional[int] = None) -> str:
    sw = int(effective_switch or cfg.get("switch_day", 16))
    a_group = set(cfg.get("first_half_prefer_white", []))
    first_half = day < sw
    if (name in a_group and first_half) or (name not in a_group and not first_half):
        return "early"
    return "late"


def pdd_role_options(cfg: Dict[str, Any], name: str, day: int) -> List[str]:
    sw = int(cfg.get("switch_day", 16))
    delay = int(cfg.get("pdd_switch_delay_max", cfg.get("tmall_switch_delay_max", 2)))
    md = month_days(int(cfg["year"]), int(cfg["month"]))
    if sw <= day <= min(md, sw + delay):
        old_role = pdd_role(cfg, name, day, effective_switch=sw + delay + 1)
        new_role = pdd_role(cfg, name, day, effective_switch=sw)
        return list(dict.fromkeys([new_role, old_role]))
    return [pdd_role(cfg, name, day)]


def _shift_fits_role(shift: str, role: str) -> bool:
    return shift in ({"白", "中"} if role == "early" else {"晚", "中"})


def pdd_shift_fits_rotation(cfg: Dict[str, Any], name: str, shift: str, day: int) -> bool:
    if shift not in PDD_SHIFT_SET or not pdd_rotation_active(cfg):
        return True
    return any(_shift_fits_role(shift, role) for role in pdd_role_options(cfg, name, day))


def pdd_rotation_cost(cfg: Dict[str, Any], name: str, shift: str, day: int) -> float:
    if shift not in PDD_SHIFT_SET or not pdd_rotation_active(cfg):
        return 0.0
    roles = pdd_role_options(cfg, name, day)
    costs = []
    for idx, role in enumerate(roles):
        delay_cost = 0.8 * idx
        if role == "early":
            if shift == "白":
                costs.append(delay_cost)
            elif shift == "中":
                costs.append(0.5 + delay_cost)
            else:
                costs.append(rule_weight(cfg, "pdd_half_rotation", 16.0) + delay_cost)
        else:
            if shift == "晚":
                costs.append(delay_cost)
            elif shift == "中":
                costs.append(0.5 + delay_cost)
            else:
                costs.append(rule_weight(cfg, "pdd_half_rotation", 16.0) + delay_cost)
    return min(costs) if costs else rule_weight(cfg, "pdd_half_rotation", 16.0)


def transition_cost(cfg: Dict[str, Any], prev: str, shift: str) -> Tuple[float, bool]:
    if is_rest(shift):
        return 0.0, True
    if rule_enabled(cfg, "forbid_late_to_early") and is_late_shift(prev) and is_early_shift(shift):
        if rule_is_hard(cfg, "forbid_late_to_early"):
            return 1e9, False
        return rule_weight(cfg, "forbid_late_to_early", 80.0), True
    if is_rest(prev) or not prev:
        return 0.0, True
    if prev == shift:
        return 0.0, True
    if not rule_enabled(cfg, "shift_smoothness"):
        return 0.3, True
    a, b = shift_category(prev), shift_category(shift)
    base = 0.8
    if a == b:
        base = 0.5
    elif {a, b} == {"early", "middle"}:
        base = 1.0
    elif {a, b} == {"middle", "late"}:
        base = 1.3
    elif {a, b} == {"early", "late"}:
        base = 7.0
    return rule_weight(cfg, "shift_smoothness", base), True


def tmall_desired_shift(cfg: Dict[str, Any], name: str, day: int, effective_switch: int) -> str:
    tmall = cfg.get("tmall_staff", [])
    if len(tmall) < 2:
        return ""
    t1, t2 = tmall[0], tmall[1]
    if not rule_enabled(cfg, "tmall_half_rotation"):
        return "天猫白" if name == t1 else "天猫晚"
    if day < effective_switch:
        return "天猫白" if name == t1 else "天猫晚"
    return "天猫晚" if name == t1 else "天猫白"
