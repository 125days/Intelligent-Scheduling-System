# -*- coding: utf-8 -*-
"""Top-level scheduling engine entry point."""
from __future__ import annotations

import time
from typing import Any, Callable, Dict, List, Optional

from scheduler.config import normalize_config, unique_messages
from scheduler.rest import generate_rest_plans, quick_evaluate_rest_plans, select_rest_plans_for_optimization
from scheduler.shift import assign_shifts
from scheduler.validate import build_conflict_advice, validate_schedule


def generate_schedule(cfg: Dict[str, Any],
                       progress_callback: Optional[Callable[[int, str, int], None]] = None,
                       cancel_callback: Optional[Callable[[], bool]] = None
                       ) -> Dict[str, Any]:
    cfg = normalize_config(cfg)
    start = time.time()
    limit = float(cfg.get("solver_time_limit_seconds", 75))
    max_eval = int(cfg.get("max_evaluated_rest_plans", 200))
    quick_batch = int(cfg.get("quick_eval_batch_size", 500))

    def canceled() -> bool:
        try:
            return bool(cancel_callback and cancel_callback())
        except Exception:
            return False

    def report(p: int, msg: str):
        if progress_callback:
            try:
                progress_callback(int(max(0, min(100, p))), msg,
                                  max(0, int(limit - (time.time() - start))))
            except Exception:
                pass

    report(2, "生成休息候选池")
    if canceled():
        return {"ok": False, "canceled": True, "schedule": {},
                "validation": {"errors": [], "warnings": [], "infos": ["用户已取消生成"]},
                "score": None, "stats": {"canceled": True}, "messages": ["用户已取消生成"]}

    rest_plans, rest_messages, rest_stats = generate_rest_plans(
        cfg, cancel_callback=cancel_callback)
    if not rest_plans:
        errors = unique_messages(rest_messages, 8) or ["未找到可行休息方案"]
        return {"ok": False, "schedule": {},
                "validation": {"errors": errors, "warnings": [],
                               "infos": build_conflict_advice(cfg, {"errors": errors, "warnings": []})},
                "score": None, "stats": rest_stats, "messages": errors}

    report(10, "快速评估休息方案")
    total_plans = len(rest_plans)
    if total_plans > max_eval:
        rest_plans = quick_evaluate_rest_plans(cfg, rest_plans,
                                               1 if rest_plans[0].get("day_counts",
                                                                      {}) else math_capacity(cfg))

    best = None
    best_validation = None
    best_score = 1e18
    best_notes: List[str] = []
    tried_rest = 0
    examined_shift_options = 0
    max_rounds = min(len(rest_plans), max_eval)
    eval_plans = select_rest_plans_for_optimization(rest_plans, max_rounds)
    report(12, f"休息候选 {total_plans} 个（过滤后{len(rest_plans)}），"
              f"采用广度抽样比较 {len(eval_plans)} 个方案")

    for idx, plan in enumerate(eval_plans, 1):
        time.sleep(0)
        if canceled():
            report(100, "已取消")
            return {"ok": False, "canceled": True, "schedule": {},
                    "validation": {"errors": [], "warnings": [], "infos": ["用户已取消生成"]},
                    "score": None, "stats": {"rest_plans": total_plans,
                                             "selected_rest_plans": len(eval_plans),
                                             "tried_rest_plans": tried_rest,
                                             "shift_options_examined": examined_shift_options,
                                             "canceled": True},
                    "messages": ["用户已取消生成"]}
        if time.time() - start > limit:
            break
        tried_rest += 1
        if idx == 1 or idx % max(1, max_rounds // 20) == 0:
            pct = 12 + int(84 * idx / max(1, len(eval_plans)))
            report(pct, f"正在比较第 {idx}/{len(eval_plans)} 个候选")

        schedule, shift_score, notes, stats = assign_shifts(
            cfg, plan, deadline=start + limit, cancel_callback=cancel_callback)
        examined_shift_options += int(stats.get("day_options_examined", 0))
        if schedule is None:
            best_notes.extend(notes[:4])
            best_notes = unique_messages(best_notes, 20)
            continue
        validation = validate_schedule(cfg, schedule)
        hard_errors = validation.get("errors", [])
        score = float(plan.get("score", 0.0)) + shift_score + len(hard_errors) * 1000000
        if score < best_score:
            best = schedule
            best_score = score
            best_validation = validation
            best_notes = unique_messages(notes + plan.get("global_notes", []), 20)

    if best is None:
        errors = unique_messages(best_notes, 8) or ["未找到可行班次方案"]
        report(100, "未找到可行排班")
        return {"ok": False, "schedule": {},
                "validation": {"errors": errors, "warnings": [],
                               "infos": build_conflict_advice(cfg, {"errors": errors, "warnings": []})},
                "score": None, "stats": {"rest_plans": total_plans,
                                         "selected_rest_plans": len(eval_plans),
                                         "tried_rest_plans": tried_rest,
                                         "shift_options_examined": examined_shift_options},
                "messages": errors}

    report(100, f"完成：比较 {tried_rest} 个休息方案 / {examined_shift_options} 个班次选项")
    return {
        "ok": not bool(best_validation.get("errors")),
        "schedule": best,
        "validation": best_validation,
        "score": best_score,
        "messages": best_notes,
        "stats": {"rest_plans": total_plans, "selected_rest_plans": len(eval_plans),
                  "tried_rest_plans": tried_rest,
                  "shift_options_examined": examined_shift_options, **rest_stats},
    }


def math_capacity(cfg: Dict[str, Any]) -> int:
    import math
    from scheduler.config import all_staff, month_days
    y, m = int(cfg["year"]), int(cfg["month"])
    total_rest = int(cfg.get("monthly_rest_days", 4)) * len(all_staff(cfg))
    md = month_days(y, m)
    return 1 if total_rest <= md else math.ceil(total_rest / md)
