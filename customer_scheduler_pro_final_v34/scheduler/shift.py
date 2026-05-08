# -*- coding: utf-8 -*-
"""Shift assignment: beam search with diversity and random restarts."""
from __future__ import annotations

import itertools
import random
import time
from collections import Counter
from copy import deepcopy
from typing import Any, Callable, Dict, List, Optional, Tuple

from scheduler.config import (
    PDD_SHIFT_SET, SHIFT_OPTIONS, _safe_int, all_staff, month_days,
    get_previous_shift, normalize_config, rule_enabled, rule_weight,
    unique_messages,
)
from scheduler.rules import (
    is_early_shift, is_late_shift, is_rest, pdd_rotation_active,
    pdd_rotation_cost, pdd_rotation_strict, pdd_shift_fits_rotation,
    shift_category, tmall_desired_shift, transition_cost,
)


def unique_permutations(items: List[str]) -> List[Tuple[str, ...]]:
    return sorted(set(itertools.permutations(items, len(items))))


def next_day_cover_pressure(cfg: Dict[str, Any], day: int, name: str) -> float:
    if name not in cfg.get("tmall_cover_staff", []):
        return 0.0
    return 1.5


def enumerate_day_options(cfg: Dict[str, Any], day: int, rests_today: set,
                           prev: Dict[str, str], counts: Dict[str, Counter],
                           allow_supervisor: bool, effective_switch: int
                           ) -> List[Tuple[Dict[str, str], float, List[str]]]:
    pdd = cfg.get("pdd_staff", [])
    tmall = cfg.get("tmall_staff", [])
    supervisor = cfg.get("supervisor_name", "客服主管")
    options: List[Tuple[Dict[str, str], float, List[str]]] = []
    if len(tmall) < 2:
        return []

    required_tmall = ["天猫白", "天猫晚"]
    cover_staff = [n for n in cfg.get("tmall_cover_staff", []) if n in pdd]
    eligible_by_shift = {"天猫白": [], "天猫晚": []}
    for sh in required_tmall:
        for n in tmall + cover_staff:
            if n in rests_today:
                continue
            c, ok = transition_cost(cfg, prev.get(n, "休"), sh)
            if not ok:
                continue
            cost = c
            if n in tmall:
                desired = tmall_desired_shift(cfg, n, day, effective_switch)
                if sh != desired:
                    cost += rule_weight(cfg, "tmall_half_rotation", 8.0)
            else:
                cost += 22.0
            eligible_by_shift[sh].append((n, cost))
        if sh == "天猫白" and allow_supervisor:
            eligible_by_shift[sh].append((supervisor, 120.0))

    for white_worker, wc in eligible_by_shift["天猫白"]:
        for late_worker, lc in eligible_by_shift["天猫晚"]:
            if white_worker == late_worker:
                continue
            assign: Dict[str, str] = {white_worker: "天猫白", late_worker: "天猫晚"}
            assigned = set(assign)
            if late_worker == supervisor:
                continue

            tmall_available = [n for n in tmall if n not in rests_today]
            if any(n not in assigned for n in tmall_available):
                continue

            pdd_available = [n for n in pdd if n not in rests_today and n not in assigned]

            pdd_structure = cfg.get("pdd_shift_structure", {"4": ["白", "白", "晚", "晚"], "3": ["白", "中", "晚"]})
            str_key = str(len(pdd_available))
            required_pdd = pdd_structure.get(str_key)
            if not required_pdd:
                continue

            for perm in unique_permutations(required_pdd):
                day_assign = dict(assign)
                cost = wc + lc
                notes = []
                ok_flag = True
                for n, sh in zip(pdd_available, perm):
                    c, trans_ok = transition_cost(cfg, prev.get(n, "休"), sh)
                    if not trans_ok:
                        ok_flag = False
                        break
                    if not pdd_shift_fits_rotation(cfg, n, sh, day):
                        if pdd_rotation_strict(cfg):
                            ok_flag = False
                            break
                        cost += pdd_rotation_cost(cfg, n, sh, day)
                        notes.append(f"{day}号{n}半月方向破例：{sh}")
                    else:
                        cost += pdd_rotation_cost(cfg, n, sh, day)
                    if rule_enabled(cfg, "shift_balance"):
                        same_counter = counts.get(sh, Counter())
                        avg = sum(same_counter[x] for x in pdd) / max(1, len(pdd))
                        cost += rule_weight(cfg, "shift_balance",
                                            max(0.0, same_counter[n] - avg + 0.5) * 0.7)
                        if sh in {"白", "晚"}:
                            after_w = counts["白"][n] + (1 if sh == "白" else 0)
                            after_l = counts["晚"][n] + (1 if sh == "晚" else 0)
                            diff_limit = int(cfg.get("white_late_diff_limit", 4))
                            cost += rule_weight(cfg, "shift_balance",
                                                max(0, abs(after_w - after_l) - diff_limit) * 1.0)
                    cost += c
                    if n in cfg.get("tmall_cover_staff", []) and sh == "晚":
                        cost += next_day_cover_pressure(cfg, day, n)
                    day_assign[n] = sh
                if not ok_flag:
                    continue
                for n, sh in assign.items():
                    if n == supervisor:
                        continue
                    c, trans_ok = transition_cost(cfg, prev.get(n, "休"), sh)
                    if not trans_ok:
                        ok_flag = False
                        break
                    cost += c
                if not ok_flag:
                    continue
                for n in assign:
                    if n in cover_staff:
                        cost += 15.0
                options.append((day_assign, cost, notes))
    options.sort(key=lambda x: x[1])
    return options[:160]


def assign_shifts_one_pass(cfg: Dict[str, Any], rest_plan: Dict[str, Any],
                            deadline: Optional[float] = None,
                            cancel_callback: Optional[Callable[[], bool]] = None,
                            rnd_seed: int = 0) -> Tuple[Optional[Dict[str, Dict[str, str]]], float, List[str], Dict[str, Any]]:
    y, m = int(cfg["year"]), int(cfg["month"])
    md = month_days(y, m)
    staff = all_staff(cfg)
    pdd = cfg.get("pdd_staff", [])
    rests = rest_plan["rests"]
    allow_supervisor = bool(rest_plan.get("allow_supervisor", False))
    supervisor = cfg.get("supervisor_name", "客服主管")
    sw = int(cfg.get("switch_day", 16))
    delay = int(cfg.get("tmall_switch_delay_max", 2))
    eff_switches = list(range(sw, min(md, sw + delay) + 1))

    def timed_out() -> bool:
        if deadline is not None and time.time() > deadline:
            return True
        try:
            return bool(cancel_callback and cancel_callback())
        except Exception:
            return False

    best_schedule = None
    best_score = 1e18
    best_notes: List[str] = []
    best_stats: Dict[str, Any] = {}
    total_day_options_examined = 0
    diversity_pct = float(cfg.get("shift_beam_diversity_pct", 0.15))

    for eff in eff_switches:
        if timed_out():
            return best_schedule, best_score, unique_messages(
                best_notes + ["班次搜索达到时间上限"], 20), {
                **best_stats, "timeout": True,
                "day_options_examined": total_day_options_examined}

        base_schedule = {n: {str(d): "" for d in range(1, md + 1)} for n in staff}
        if allow_supervisor:
            base_schedule[supervisor] = {str(d): "" for d in range(1, md + 1)}
        for n, ds in rests.items():
            for d in ds:
                base_schedule[n][str(d)] = "休"
        init_prev = {n: get_previous_shift(cfg, n) for n in staff}
        if allow_supervisor:
            init_prev[supervisor] = "休"
        init_counts = {"白": Counter(), "中": Counter(), "晚": Counter(),
                       "天猫白": Counter(), "天猫晚": Counter()}
        beam = [{"schedule": base_schedule, "prev": init_prev, "counts": init_counts,
                 "score": (eff - sw) * 2.0,
                 "notes": [f"天猫实际换班日：{eff}号"]}]
        failed_reasons: List[str] = []
        for day in range(1, md + 1):
            if day % 3 == 0:
                time.sleep(0)
            if timed_out():
                return best_schedule, best_score, unique_messages(
                    best_notes + ["班次搜索达到时间上限"], 20), {
                    **best_stats, "timeout": True,
                    "day_options_examined": total_day_options_examined}
            new_beam = []
            rests_today = {n for n in staff if day in set(rests.get(n, []))}
            for state in beam:
                if timed_out():
                    break
                opts = enumerate_day_options(cfg, day, rests_today, state["prev"],
                                              state["counts"], allow_supervisor, eff)
                total_day_options_examined += len(opts)
                if not opts:
                    continue
                for assign, day_cost, notes in opts[:12]:
                    if timed_out():
                        break
                    sched = deepcopy(state["schedule"])
                    prev = dict(state["prev"])
                    counts = {k: Counter(v) for k, v in state["counts"].items()}
                    for n, sh in assign.items():
                        if n not in sched:
                            sched[n] = {str(d): "" for d in range(1, md + 1)}
                        sched[n][str(day)] = sh
                        if sh in counts:
                            counts[sh][n] += 1
                    for n in list(sched.keys()):
                        sh = sched[n].get(str(day), "") or "休"
                        prev[n] = sh
                    new_beam.append({
                        "schedule": sched, "prev": prev, "counts": counts,
                        "score": state["score"] + day_cost,
                        "notes": state["notes"] + notes,
                    })
            if not new_beam:
                failed_reasons.append(f"{day}号无法满足天猫/拼多多结构和晚转白限制")
                beam = []
                break

            new_beam.sort(key=lambda s: s["score"])
            width = int(cfg.get("shift_beam_width", 220))
            kept = []
            remaining = []
            seen = set()
            elite_count = max(1, int(width * (1.0 - diversity_pct)))
            for s in new_beam:
                key = (tuple(sorted(s["prev"].items())) +
                       tuple((n, s["counts"]["白"][n], s["counts"]["中"][n],
                              s["counts"]["晚"][n]) for n in pdd))
                if key in seen:
                    continue
                seen.add(key)
                if len(kept) < elite_count:
                    kept.append(s)
                else:
                    remaining.append(s)
            if remaining and len(kept) < width:
                rnd_local = random.Random(rnd_seed + day)
                sample_size = min(width - len(kept), len(remaining))
                kept.extend(rnd_local.sample(remaining, sample_size))
            beam = kept

        for state in beam:
            final_score = state["score"] + final_soft_score(cfg, state["schedule"], state["counts"])
            if final_score < best_score:
                best_score = final_score
                best_schedule = state["schedule"]
                best_notes = state["notes"]
                best_stats = {"effective_switch_day": eff,
                              "day_options_examined": total_day_options_examined}
        if failed_reasons and best_schedule is None:
            best_notes.extend(failed_reasons[:3])
    return best_schedule, best_score, unique_messages(best_notes, 20), best_stats


def assign_shifts(cfg: Dict[str, Any], rest_plan: Dict[str, Any],
                   deadline: Optional[float] = None,
                   cancel_callback: Optional[Callable[[], bool]] = None
                   ) -> Tuple[Optional[Dict[str, Dict[str, str]]], float, List[str], Dict[str, Any]]:
    restarts = int(cfg.get("shift_random_restarts", 3))
    best_schedule = None
    best_score = 1e18
    best_notes: List[str] = []
    best_stats: Dict[str, Any] = {}
    total_opts = 0

    for restart_idx in range(restarts + 1):
        time.sleep(0)
        if deadline and time.time() > deadline:
            break
        if cancel_callback and cancel_callback():
            break
        schedule, score, notes, stats = assign_shifts_one_pass(
            cfg, rest_plan, deadline=deadline, cancel_callback=cancel_callback,
            rnd_seed=restart_idx * 100 + int(time.time() * 100) % 10000)
        total_opts += int(stats.get("day_options_examined", 0))
        if schedule is not None and score < best_score:
            best_schedule = schedule
            best_score = score
            best_notes = notes
            best_stats = stats
    best_stats["day_options_examined"] = total_opts
    best_stats["random_restarts"] = restarts
    if best_schedule is None:
        return None, 0.0, unique_messages(best_notes or ["班次分配失败"], 8), best_stats
    return best_schedule, best_score, unique_messages(best_notes, 20), best_stats


def final_soft_score(cfg: Dict[str, Any], schedule: Dict[str, Dict[str, str]],
                     counts: Dict[str, Counter]) -> float:
    pdd = cfg.get("pdd_staff", [])
    md = month_days(int(cfg["year"]), int(cfg["month"]))
    score = 0.0
    if rule_enabled(cfg, "middle_target"):
        for n in pdd:
            mid = sum(1 for d in range(1, md + 1)
                      if schedule.get(n, {}).get(str(d)) == "中")
            if mid < int(cfg.get("middle_min", 5)):
                score += rule_weight(cfg, "middle_target",
                                     (int(cfg.get("middle_min", 5)) - mid) * 2.5)
            elif mid > int(cfg.get("middle_max", 8)):
                score += rule_weight(cfg, "middle_target",
                                     (mid - int(cfg.get("middle_max", 8))) * 3.0)
    if rule_enabled(cfg, "shift_balance") and pdd:
        for sh in ["白", "中", "晚"]:
            vals = [sum(1 for d in range(1, md + 1)
                       if schedule.get(n, {}).get(str(d)) == sh) for n in pdd]
            avg = sum(vals) / len(vals)
            score += rule_weight(cfg, "shift_balance",
                                 sum((v - avg) ** 2 for v in vals) * 0.5)
    return score
