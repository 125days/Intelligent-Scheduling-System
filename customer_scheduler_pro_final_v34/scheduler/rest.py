# -*- coding: utf-8 -*-
"""Rest plan generation: candidate sets, scoring, DFS + stochastic sampling."""
from __future__ import annotations

import itertools
import math
import random
import time
from collections import Counter
from copy import deepcopy
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

from scheduler.config import (
    _safe_int, all_staff, days_to_text, has_fixed_consecutive_rest,
    month_days, normalize_config, rest_blocks, rule_enabled, rule_weight,
    weekday_index, get_previous_shift, get_consecutive_work_days,
    get_last_rest_day,
)
from scheduler.rules import (
    desired_no_rest_days, is_late_shift, max_consecutive_allowed_for_staff,
    max_work_streak_from_rest, pdd_rotation_active, pdd_role,
)


def rest_set_score(cfg: Dict[str, Any], name: str, days: Iterable[int]) -> Tuple[float, List[str]]:
    y, m = int(cfg["year"]), int(cfg["month"])
    md = month_days(y, m)
    days = sorted(set(int(d) for d in days))
    fixed = set(cfg.get("fixed_rest", {}).get(name, []))
    notes: List[str] = []
    score = 0.0
    rhythm_w = rule_weight(cfg, "work_rest_rhythm", 1.0)
    has_fixed_consec = has_fixed_consecutive_rest(cfg, name)

    fixed_blocks_days = set()
    for a, b in rest_blocks(fixed):
        fixed_blocks_days.update(range(a, b + 1))
    for a, b in rest_blocks(days):
        if b > a and not set(range(a, b + 1)).issubset(fixed_blocks_days):
            score += 40 * (b - a) * max(1.0, rhythm_w)
            notes.append(f"自动连休 {a}-{b}")

    min_gap = int(cfg.get("rest_gap_min", 5))
    max_gap = int(cfg.get("rest_gap_max", 7))
    for (a1, b1), (a2, b2) in zip(rest_blocks(days), rest_blocks(days)[1:]):
        gap = a2 - b1
        if gap < min_gap:
            score += 1_000_000 + (min_gap - gap) * 500 * max(1.0, rhythm_w)
            notes.append(f"休息间隔硬性不足：{b1}->{a2} 相差{gap}天，必须至少{min_gap}天")
        elif gap > max_gap:
            abs_gap = _safe_int(cfg.get("rest_gap_absolute_limit"), 9, max_gap, md)
            if gap > abs_gap:
                score += (gap - abs_gap) * 260 * max(1.0, rhythm_w) + 900
                notes.append(f"休息间隔严重偏长：{b1}->{a2} 相差{gap}天，不能大于{abs_gap}天")
            else:
                factor = 4 if has_fixed_consec else 10
                score += (gap - max_gap) * factor * max(0.3, rhythm_w)
                notes.append(f"休息间隔轻微偏长：{b1}->{a2} 相差{gap}天")

    base_streak = _safe_int(cfg.get("max_consecutive_work"), 7, 5, 7)
    max_streak = max_consecutive_allowed_for_staff(cfg, name)
    abs_limit = _safe_int(cfg.get("max_consecutive_absolute_limit"), 9, max_streak, 14)
    prev_shift = get_previous_shift(cfg, name)
    prev_streak = get_consecutive_work_days(cfg, name)
    streak = max_work_streak_from_rest(days, md, prev_shift, prev_streak)
    if streak > abs_limit:
        notes.append(f"连续上班严重偏长：最高{streak}天，不能大于{abs_limit}天")
        score += (streak - abs_limit) * 350 * max(1.0, rhythm_w) + 1200
    elif streak > max_streak:
        if has_fixed_consec:
            notes.append(f"指定连休后连续上班轻微放宽：最高{streak}天，目标{max_streak}天")
            score += (streak - max_streak) * 8 * max(0.4, rhythm_w)
        else:
            notes.append(f"连续上班轻微超出：最高{streak}天，目标≤{base_streak}天")
            score += (streak - max_streak) * 22 * max(0.6, rhythm_w)
    elif has_fixed_consec and streak > base_streak:
        notes.append(f"指定连休人员连续上班放宽：最高{streak}天，基础目标{base_streak}天")
        score += (streak - base_streak) * 1.2

    weekend_w = rule_weight(cfg, "no_rest_weekend", 1.0)
    target_zero = set(desired_no_rest_days(cfg))
    for d in days:
        wd = weekday_index(y, m, d)
        if d in target_zero:
            score += (70 if wd == 5 else 40) * max(1.0, weekend_w)
        elif wd == 5:
            score += 8 * max(0.4, weekend_w)
        elif wd == 6:
            score += 3 * max(0.3, weekend_w)

    if rule_enabled(cfg, "forbid_late_to_early") and name in cfg.get("pdd_staff", []) and pdd_rotation_active(cfg):
        prev0 = get_previous_shift(cfg, name)
        if is_late_shift(prev0) and pdd_role(cfg, name, 1) == "early" and 1 not in set(days):
            score += 150
        sw = int(cfg.get("switch_day", 16))
        if pdd_role(cfg, name, sw - 1 if sw > 1 else 1) == "late" and pdd_role(cfg, name, sw) == "early":
            if not (set(days) & {sw - 1, sw}):
                score += 120
    if rule_enabled(cfg, "forbid_late_to_early") and rule_enabled(cfg, "tmall_half_rotation"):
        tmall = cfg.get("tmall_staff", [])
        if len(tmall) >= 2 and name == tmall[1]:
            sw = int(cfg.get("switch_day", 16))
            if not (set(days) & {d for d in (sw - 1, sw, sw + 1) if 1 <= d <= md}):
                score += 120
    return score, notes


def random_rest_set(cfg: Dict[str, Any], name: str, rnd: random.Random, attempt: int) -> Optional[List[int]]:
    y, m = int(cfg["year"]), int(cfg["month"])
    md = month_days(y, m)
    count = int(cfg.get("monthly_rest_days", 4))
    fixed = sorted(set(cfg.get("fixed_rest", {}).get(name, [])))
    if len(fixed) > count:
        return None
    need = count - len(fixed)
    if need == 0:
        return fixed
    target_zero = set(desired_no_rest_days(cfg))
    fixed_set = set(fixed)
    candidates = [d for d in range(1, md + 1) if d not in fixed_set]
    ideal_positions = [(i + 1) * (md + 1) / (count + 1) for i in range(count)]
    chosen = list(fixed)
    for k in range(need):
        remaining = [d for d in candidates if d not in chosen]
        if not remaining:
            return None
        weights = []
        for d in remaining:
            w = 1.0
            if d in target_zero:
                w *= 0.08
            elif weekday_index(y, m, d) == 5:
                w *= 0.35
            elif weekday_index(y, m, d) == 6:
                w *= 0.55
            idx = min(len(chosen), len(ideal_positions) - 1)
            dist = min(abs(d - pos) for pos in ideal_positions)
            w *= 1.0 / (1.0 + dist * 0.22)
            if any(abs(d - x) == 1 for x in chosen) and not any(d == x + 1 or d == x - 1 for x in fixed):
                w *= 0.20
            w *= 0.6 + rnd.random() * 0.8
            weights.append(w)
        total = sum(weights)
        if total <= 0:
            d = rnd.choice(remaining)
        else:
            r = rnd.random() * total
            acc = 0.0
            d = remaining[-1]
            for day, w in zip(remaining, weights):
                acc += w
                if acc >= r:
                    d = day
                    break
        chosen.append(d)
    return sorted(chosen)


def deterministic_rest_sets(cfg: Dict[str, Any], name: str) -> List[List[int]]:
    y, m = int(cfg["year"]), int(cfg["month"])
    md = month_days(y, m)
    count = int(cfg.get("monthly_rest_days", 4))
    fixed = sorted(set(cfg.get("fixed_rest", {}).get(name, [])))
    if len(fixed) > count:
        return []
    target_zero = set(desired_no_rest_days(cfg))
    out = []
    for offset in range(0, max(1, math.ceil(md / max(1, count)))):
        days = set(fixed)
        for i in range(count - len(days)):
            d = round((i + 1) * (md + 1) / (count + 1) + offset - 2)
            d = max(1, min(md, d))
            if d in target_zero:
                for step in range(1, 5):
                    opts = [d - step, d + step]
                    moved = next((x for x in opts if 1 <= x <= md and x not in target_zero and x not in days), d)
                    if moved != d:
                        d = moved
                        break
            while d in days and d < md:
                d += 1
            while d in days and d > 1:
                d -= 1
            days.add(d)
        if len(days) < count:
            for d in range(1, md + 1):
                if d not in days and d not in target_zero:
                    days.add(d)
                    if len(days) == count:
                        break
        if len(days) == count:
            out.append(sorted(days))
    sw = int(cfg.get("switch_day", 16))
    important = [1, sw - 1, sw, sw + 1]
    for d0 in important:
        if not (1 <= d0 <= md):
            continue
        days = set(fixed)
        if d0 not in target_zero:
            days.add(d0)
        for d in range(1, md + 1):
            if len(days) >= count:
                break
            if d not in days and d not in target_zero:
                if all(abs(d - x) >= 5 for x in days):
                    days.add(d)
        for d in range(1, md + 1):
            if len(days) >= count:
                break
            if d not in days:
                days.add(d)
        if len(days) == count:
            out.append(sorted(days))
    unique = []
    seen = set()
    for days in out:
        t = tuple(days)
        if t not in seen:
            seen.add(t)
            unique.append(days)
    return unique


def violates_hard_min_rest_gap(cfg: Dict[str, Any], rest_days: Iterable[int]) -> bool:
    blocks = rest_blocks(rest_days)
    min_gap = int(cfg.get("rest_gap_min", 5))
    for (a1, b1), (a2, b2) in zip(blocks, blocks[1:]):
        if a2 - b1 < min_gap:
            return True
    return False


def generate_candidate_rest_sets(cfg: Dict[str, Any], name: str, rnd: random.Random,
                                  max_sets: int) -> List[Dict[str, Any]]:
    seen = set()
    rows = []
    for days in deterministic_rest_sets(cfg, name):
        if violates_hard_min_rest_gap(cfg, days):
            continue
        t = tuple(days)
        if t not in seen:
            score, notes = rest_set_score(cfg, name, days)
            rows.append({"days": list(days), "score": score, "notes": notes})
            seen.add(t)
    attempts = max(max_sets * 6, 500)
    for i in range(attempts):
        days = random_rest_set(cfg, name, rnd, i)
        if not days:
            continue
        if violates_hard_min_rest_gap(cfg, days):
            continue
        t = tuple(days)
        if t in seen:
            continue
        score, notes = rest_set_score(cfg, name, days)
        rows.append({"days": list(days), "score": score, "notes": notes})
        seen.add(t)
        if len(rows) >= max_sets * 3:
            break
    rows.sort(key=lambda x: x["score"])
    return rows[:max_sets]


def global_rest_plan_score(cfg: Dict[str, Any], rests: Dict[str, List[int]],
                           capacity: int) -> Tuple[float, List[str]]:
    y, m = int(cfg["year"]), int(cfg["month"])
    md = month_days(y, m)
    target_zero = set(desired_no_rest_days(cfg))
    weekend_w = rule_weight(cfg, "no_rest_weekend", 1.0)
    counts = Counter()
    for days in rests.values():
        for d in days:
            counts[int(d)] += 1
    score = 0.0
    notes = []
    for d in range(1, md + 1):
        c = counts[d]
        if c > capacity:
            score += 100000 * (c - capacity)
            notes.append(f"{d}号休息人数超过容量")
        if d in target_zero:
            if c == 0:
                score -= 40 * max(1.0, weekend_w)
            else:
                score += 90 * max(1.0, weekend_w)
        elif c == 0 and target_zero:
            score += 16 * max(1.0, weekend_w)
    pdd = cfg.get("pdd_staff", [])
    a_group = set(cfg.get("first_half_prefer_white", []))
    for half_start, half_end in [(1, int(cfg.get("switch_day", 16)) - 1),
                                  (int(cfg.get("switch_day", 16)), md)]:
        a_rests = sum(1 for n in pdd if n in a_group
                      for d in rests.get(n, []) if half_start <= d <= half_end)
        b_rests = sum(1 for n in pdd if n not in a_group
                      for d in rests.get(n, []) if half_start <= d <= half_end)
        score += abs(a_rests - b_rests) * 6
    return score, notes


def quick_evaluate_rest_plans(cfg: Dict[str, Any], plans: List[Dict[str, Any]],
                              capacity: int) -> List[Dict[str, Any]]:
    for plan in plans:
        gs, gnotes = global_rest_plan_score(cfg, plan["rests"], capacity)
        plan["quick_score"] = plan.get("score", 0.0) + gs
        plan["global_notes"] = gnotes
    return sorted(plans, key=lambda p: p.get("quick_score", 1e18))


def generate_rest_plans(cfg: Dict[str, Any],
                         progress: Optional[Callable[[str], None]] = None,
                         cancel_callback: Optional[Callable[[], bool]] = None
                         ) -> Tuple[List[Dict[str, Any]], List[str], Dict[str, Any]]:
    cfg = normalize_config(cfg)
    y, m = int(cfg["year"]), int(cfg["month"])
    md = month_days(y, m)
    staff = all_staff(cfg)
    rest_count = int(cfg.get("monthly_rest_days", 4))
    total_rest = rest_count * len(staff)
    capacity = 1 if total_rest <= md else math.ceil(total_rest / md)
    rnd = random.Random(_safe_int(cfg.get("random_seed"), 202505) + y * 100 + m)
    messages: List[str] = []

    def canceled() -> bool:
        try:
            return bool(cancel_callback and cancel_callback())
        except Exception:
            return False

    if canceled():
        return [], ["用户已取消生成"], {"generated": 0, "canceled": True}

    for n in staff:
        if len(set(cfg.get("fixed_rest", {}).get(n, []))) > rest_count:
            return [], [f"{n} 指定休息超过每月休息天数"], {"generated": 0}

    fixed_by_day = Counter()
    for n in staff:
        for d in cfg.get("fixed_rest", {}).get(n, []):
            fixed_by_day[d] += 1
    bad_days = [d for d, c in fixed_by_day.items() if c > capacity]
    if bad_days:
        return [], [f"指定休息冲突：{days_to_text(bad_days)} 号休息人数超过当天容量 {capacity}"], {"generated": 0}

    per_staff_limit = max(160, min(2000, int(cfg.get("rest_pool_size", 3000)) // max(1, len(staff)) * 3))
    by_staff: Dict[str, List[Dict[str, Any]]] = {}
    for n in staff:
        if canceled():
            return [], ["用户已取消生成"], {"generated": 0, "canceled": True}
        by_staff[n] = generate_candidate_rest_sets(cfg, n, rnd, per_staff_limit)
        if not by_staff[n]:
            return [], [f"{n} 无法生成休息候选"], {"generated": 0}

    target_plans = max(100, int(cfg.get("optimization_rounds", 8000)))
    max_keep = max(100, int(cfg.get("rest_pool_size", 3000)))
    max_eval = int(cfg.get("max_evaluated_rest_plans", 200))
    quick_batch = int(cfg.get("quick_eval_batch_size", 500))
    plans: List[Dict[str, Any]] = []
    seen = set()
    attempts = 0
    order = sorted(staff, key=lambda n: len(by_staff[n]))

    if capacity == 1:
        start_t = time.time()
        time_budget = min(35.0, max(10.0, float(cfg.get("solver_time_limit_seconds", 75)) * 0.33))
        cand_limit = min(900, max(160, per_staff_limit))
        limited = {n: by_staff[n][:cand_limit] for n in staff}
        collect_limit = max(max_keep * 3, 1200)

        def future_possible(next_i: int, used: set) -> bool:
            for fn in order[next_i:]:
                ok_any = False
                for c in limited[fn][:min(len(limited[fn]), 160)]:
                    if not any(d in used for d in c["days"]):
                        ok_any = True
                        break
                if not ok_any:
                    return False
            return True

        def dfs(i: int, used: set, rests: Dict[str, List[int]],
                notes: Dict[str, List[str]], score: float):
            nonlocal attempts
            if canceled():
                return
            if len(plans) >= collect_limit:
                return
            if time.time() - start_t > time_budget:
                return
            if i >= len(order):
                attempts += 1
                key = tuple((n, tuple(rests[n])) for n in sorted(rests))
                if key in seen:
                    return
                seen.add(key)
                gs, gnotes = global_rest_plan_score(cfg, rests, capacity)
                counts = Counter()
                for ds in rests.values():
                    for d in ds:
                        counts[d] += 1
                plans.append({
                    "rests": {k: list(v) for k, v in rests.items()},
                    "score": score + gs,
                    "notes": {k: list(v) for k, v in notes.items()},
                    "global_notes": gnotes,
                    "allow_supervisor": total_rest > md,
                    "day_counts": dict(counts),
                })
                return
            n = order[i]
            tried = 0
            pool = limited[n]
            if len(pool) > 260:
                stride_items = pool[260::max(1, len(pool) // 160)]
                pool_iter = pool[:260] + stride_items[:160]
            else:
                pool_iter = pool
            for cand in pool_iter:
                ds = cand["days"]
                if any(d in used for d in ds):
                    continue
                new_used = used | set(ds)
                if i + 1 < len(order) and tried > 40 and not future_possible(i + 1, new_used):
                    continue
                rests[n] = list(ds)
                notes[n] = list(cand.get("notes", []))
                dfs(i + 1, new_used, rests, notes, score + float(cand.get("score", 0.0)))
                rests.pop(n, None)
                notes.pop(n, None)
                tried += 1
                if tried >= 900 and plans:
                    break

        dfs(0, set(), {}, {}, 0.0)

        stochastic_attempts = 0
        stochastic_limit = max(target_plans * 5, max_keep * 6)
        while len(plans) < max_keep * 2 and stochastic_attempts < stochastic_limit:
            if canceled() or time.time() - start_t > time_budget:
                break
            stochastic_attempts += 1
            local_order = order[:]
            rnd.shuffle(local_order)
            used2 = set()
            rests2: Dict[str, List[int]] = {}
            notes2: Dict[str, List[str]] = {}
            score2 = 0.0
            ok = True
            base_window = min(cand_limit, 80 + stochastic_attempts // 3)
            for n2 in local_order:
                pool2 = limited[n2]
                if not pool2:
                    ok = False
                    break
                window = min(len(pool2), base_window)
                sample_pool = pool2[:window]
                if len(pool2) > window and rnd.random() < 0.35:
                    extra_end = min(len(pool2), window + 240)
                    sample_pool = sample_pool + rnd.sample(pool2[window:extra_end],
                                                           min(30, extra_end - window))
                feasible = [c for c in sample_pool if not any(d in used2 for d in c["days"])]
                if not feasible:
                    feasible = [c for c in pool2[:min(len(pool2), cand_limit)]
                                if not any(d in used2 for d in c["days"])]
                if not feasible:
                    ok = False
                    break
                top = feasible[:min(len(feasible), 50)]
                if rnd.random() < 0.75:
                    cand2 = min(top, key=lambda c: float(c.get("score", 0.0)) + rnd.random() * 30.0)
                else:
                    cand2 = rnd.choice(top)
                rests2[n2] = list(cand2["days"])
                notes2[n2] = list(cand2.get("notes", []))
                score2 += float(cand2.get("score", 0.0))
                used2.update(cand2["days"])
            if not ok:
                continue
            key = tuple((n, tuple(rests2[n])) for n in sorted(rests2))
            if key in seen:
                continue
            seen.add(key)
            gs, gnotes = global_rest_plan_score(cfg, rests2, capacity)
            counts = Counter()
            for ds in rests2.values():
                for d in ds:
                    counts[d] += 1
            plans.append({
                "rests": {k: list(v) for k, v in rests2.items()},
                "score": score2 + gs,
                "notes": {k: list(v) for k, v in notes2.items()},
                "global_notes": gnotes,
                "allow_supervisor": total_rest > md,
                "day_counts": dict(counts),
            })
    else:
        while attempts < target_plans * 6 and len(plans) < max_keep * 2:
            if canceled():
                return plans, ["用户已取消生成"], {
                    "generated": len(plans), "attempts": attempts, "canceled": True}
            attempts += 1
            rests: Dict[str, List[int]] = {}
            notes: Dict[str, List[str]] = {}
            score = 0.0
            counts = Counter()
            ok = True
            for n in order:
                pool = by_staff[n]
                window = min(len(pool), 35 + attempts // 20)
                sample_candidates = rnd.sample(pool[:window], min(window, len(pool)))
                chosen = None
                for cand in sample_candidates:
                    if all(counts[d] < capacity for d in cand["days"]):
                        chosen = cand
                        break
                if chosen is None:
                    ok = False
                    break
                rests[n] = list(chosen["days"])
                notes[n] = list(chosen.get("notes", []))
                score += float(chosen.get("score", 0.0))
                for d in chosen["days"]:
                    counts[d] += 1
            if not ok:
                continue
            key = tuple((n, tuple(rests[n])) for n in sorted(rests))
            if key in seen:
                continue
            seen.add(key)
            gs, gnotes = global_rest_plan_score(cfg, rests, capacity)
            plans.append({
                "rests": rests, "score": score + gs, "notes": notes,
                "global_notes": gnotes, "allow_supervisor": total_rest > md,
                "day_counts": dict(counts),
            })

    if not plans:
        return [], ["无法组合出满足每天休息容量的休息方案；建议检查指定休息或放宽休息节奏"], {
            "generated": 0, "attempts": attempts}
    plans.sort(key=lambda p: p["score"])
    return plans[:max_keep], messages, {
        "generated": len(plans), "attempts": attempts,
        "target_no_rest_days": desired_no_rest_days(cfg)}


def select_rest_plans_for_optimization(plans: List[Dict[str, Any]],
                                        max_rounds: int) -> List[Dict[str, Any]]:
    if not plans or max_rounds <= 0:
        return []
    if len(plans) <= max_rounds:
        return list(plans)
    chosen: List[Dict[str, Any]] = []
    seen = set()

    def add(i: int):
        if i < 0 or i >= len(plans):
            return
        p = plans[i]
        key = tuple((n, tuple(p.get("rests", {}).get(n, [])))
                    for n in sorted(p.get("rests", {})))
        if key not in seen:
            seen.add(key)
            chosen.append(p)

    top_n = min(len(plans), max(30, max_rounds // 2))
    for i in range(top_n):
        add(i)
    stride_slots = max_rounds - len(chosen)
    if stride_slots > 0:
        for k in range(stride_slots * 4):
            if len(chosen) >= max_rounds:
                break
            ratio = (k + 0.5) / max(1, stride_slots * 4)
            idx = int(ratio * (len(plans) - 1))
            add(idx)
            if len(chosen) < max_rounds:
                add(min(len(plans) - 1, idx + (k % 9) + 1))
    return chosen[:max_rounds]
