# -*- coding: utf-8 -*-
"""Validation, statistics, and intelligent conflict advice."""
from __future__ import annotations

from collections import Counter
from typing import Any, Dict, List

from scheduler.config import (
    PDD_SHIFT_SET, SHIFT_OPTIONS, _safe_int, all_staff, days_to_text,
    get_consecutive_work_days, get_previous_shift, has_fixed_consecutive_rest,
    is_early_shift, is_late_shift, month_days, normalize_config, rest_blocks,
    rule_enabled, rule_level, unique_messages, weekday_cn,
)
from scheduler.rules import (
    desired_no_rest_days, max_consecutive_allowed_for_staff,
    pdd_shift_fits_rotation, shift_category,
)


def validate_schedule(cfg: Dict[str, Any],
                       schedule: Dict[str, Dict[str, str]]) -> Dict[str, List[str]]:
    cfg = normalize_config(cfg)
    y, m = int(cfg["year"]), int(cfg["month"])
    md = month_days(y, m)
    pdd = cfg.get("pdd_staff", [])
    tmall = cfg.get("tmall_staff", [])
    staff = pdd + tmall
    supervisor = cfg.get("supervisor_name", "客服主管")
    errors: List[str] = []
    warnings: List[str] = []
    infos: List[str] = []

    for n in staff:
        row = schedule.get(n, {})
        missing_days = [d for d in range(1, md + 1) if row.get(str(d), "") not in SHIFT_OPTIONS]
        if missing_days:
            errors.append(f"{n} 存在未排班日期：{days_to_text(missing_days)}")
        rests = [d for d in range(1, md + 1) if row.get(str(d)) == "休"]
        if len(rests) != int(cfg.get("monthly_rest_days", 4)):
            errors.append(f"{n} 休息天数应为{cfg.get('monthly_rest_days')}天，当前{len(rests)}天")
        for d in cfg.get("fixed_rest", {}).get(n, []):
            if row.get(str(d)) != "休":
                errors.append(f"{n} {d}号指定休息未保留")
        max_streak = 0
        prev_shift = get_previous_shift(cfg, n)
        streak = get_consecutive_work_days(cfg, n) if prev_shift != "休" else 0
        max_streak = max(max_streak, streak)
        for d in range(1, md + 1):
            sh = row.get(str(d), "") or "休"
            if sh == "休":
                streak = 0
            else:
                streak += 1
                max_streak = max(max_streak, streak)
        base_allowed = _safe_int(cfg.get("max_consecutive_work"), 7, 5, 7)
        allowed = max_consecutive_allowed_for_staff(cfg, n)
        abs_allowed = _safe_int(cfg.get("max_consecutive_absolute_limit"), 9, allowed, 14)
        if max_streak > abs_allowed:
            errors.append(f"{n} 连续上班最高{max_streak}天，超过绝对上限{abs_allowed}天")
        elif max_streak > allowed:
            warnings.append(f"{n} 连续上班最高{max_streak}天，轻微超出目标{allowed}天")
        elif has_fixed_consecutive_rest(cfg, n) and max_streak > base_allowed:
            warnings.append(f"{n} 因指定连休，连续上班放宽到{max_streak}天（基础目标{base_allowed}天）")
        blocks = rest_blocks(rests)
        for (a1, b1), (a2, b2) in zip(blocks, blocks[1:]):
            gap = a2 - b1
            min_gap = int(cfg.get("rest_gap_min", 5))
            if gap < min_gap:
                errors.append(f"{n} 休息间隔 {b1}->{a2} 为{gap}天，小于强制最小间隔{min_gap}天")
            elif gap > int(cfg.get("rest_gap_max", 7)):
                abs_gap = _safe_int(cfg.get("rest_gap_absolute_limit"), 9,
                                    int(cfg.get("rest_gap_max", 7)), md)
                if gap > abs_gap:
                    errors.append(f"{n} 休息间隔 {b1}->{a2} 为{gap}天，超过绝对上限{abs_gap}天")
                else:
                    warnings.append(f"{n} 休息间隔 {b1}->{a2} 为{gap}天，轻微超出可接受")

    if rule_enabled(cfg, "forbid_late_to_early"):
        for n in staff:
            prev = get_previous_shift(cfg, n)
            for d in range(1, md + 1):
                sh = schedule.get(n, {}).get(str(d), "") or "休"
                if is_late_shift(prev) and is_early_shift(sh):
                    errors.append(f"{n} {d}号禁止晚转白：{prev} → {sh}")
                prev = sh

    pdd_structure = cfg.get("pdd_shift_structure", {"4": ["白", "白", "晚", "晚"], "3": ["白", "中", "晚"]})
    for d in range(1, md + 1):
        unassigned = [n for n in staff if schedule.get(n, {}).get(str(d), "") not in SHIFT_OPTIONS]
        if unassigned:
            errors.append(f"{d}号未排完整：" + "、".join(unassigned))
        tw = [n for n, row in schedule.items() if row.get(str(d)) == "天猫白"]
        tl = [n for n, row in schedule.items() if row.get(str(d)) == "天猫晚"]
        if len(tw) != 1 or len(tl) != 1:
            errors.append(f"{d}号天猫应为1白1晚，当前{len(tw)}白{len(tl)}晚")
        if supervisor in schedule and schedule[supervisor].get(str(d)):
            if schedule[supervisor].get(str(d)) != "天猫白":
                errors.append(f"{d}号主管只能顶天猫白")
        pdd_shifts = [schedule.get(n, {}).get(str(d), "")
                      for n in pdd if schedule.get(n, {}).get(str(d), "") in PDD_SHIFT_SET]
        c = Counter(pdd_shifts)
        str_key = str(len(pdd_shifts))
        expected = pdd_structure.get(str_key)
        if expected:
            exp_c = Counter(expected)
            if c != exp_c:
                errors.append(f"{d}号拼多多{len(pdd_shifts)}人在岗应为{' '.join(expected)}，"
                              f"当前白{c['白']}中{c['中']}晚{c['晚']}")
        else:
            errors.append(f"{d}号拼多多在岗人数{len(pdd_shifts)}，缺少对应的班次结构配置")

    if rule_enabled(cfg, "no_rest_weekend"):
        actual_zero = []
        for d in range(1, md + 1):
            if sum(1 for n in staff if schedule.get(n, {}).get(str(d)) == "休") == 0:
                actual_zero.append(d)
        target = desired_no_rest_days(cfg)
        infos.append("无人休息日：" + (
            "、".join(f"{d}号({weekday_cn(y, m, d)})" for d in actual_zero) or "无"))
        missed = [d for d in target if d not in actual_zero]
        if missed:
            warnings.append("无人休息日周末目标未完全满足：" +
                            "、".join(f"{d}号({weekday_cn(y, m, d)})" for d in missed))

    if rule_enabled(cfg, "pdd_half_rotation"):
        total = fit = 0
        detail = []
        examples = []
        for n in pdd:
            nt = nf = 0
            for d in range(1, md + 1):
                sh = schedule.get(n, {}).get(str(d), "")
                if sh in PDD_SHIFT_SET:
                    nt += 1
                    total += 1
                    if pdd_shift_fits_rotation(cfg, n, sh, d):
                        nf += 1
                        fit += 1
                    elif len(examples) < 8:
                        examples.append(f"{d}号{n}{sh}")
            detail.append(f"{n}{round(nf * 100 / max(1, nt))}%")
        infos.append("拼多多半月调班符合率：" +
                      "，".join(detail) + f"；整体{round(fit * 100 / max(1, total))}%")
        if examples and "严格" in rule_level(cfg, "pdd_half_rotation", ""):
            errors.append("拼多多半月调班严格模式破例：" + "；".join(examples))
        elif examples:
            warnings.append("拼多多半月调班存在合理破例：" + "；".join(examples))

    if rule_enabled(cfg, "middle_target"):
        for n in pdd:
            mid = sum(1 for d in range(1, md + 1) if schedule.get(n, {}).get(str(d)) == "中")
            if mid < int(cfg.get("middle_min", 5)) or mid > int(cfg.get("middle_max", 8)):
                warnings.append(f"{n} 中班次数{mid}，目标{cfg.get('middle_min')}~{cfg.get('middle_max')}")

    if rule_enabled(cfg, "shift_balance") and pdd:
        vals = {}
        for sh in ["白", "中", "晚"]:
            xs = [sum(1 for d in range(1, md + 1) if schedule.get(n, {}).get(str(d)) == sh)
                  for n in pdd]
            vals[sh] = (min(xs), max(xs)) if xs else (0, 0)
        infos.append(f"白/中/晚均衡：白{vals['白'][0]}~{vals['白'][1]}，"
                      f"中{vals['中'][0]}~{vals['中'][1]}，晚{vals['晚'][0]}~{vals['晚'][1]}")

    custom = [r for r in cfg.get("rule_priority", [])
              if r.get("enabled") and r.get("engine") == "custom_note"]
    for r in custom:
        infos.append(f"自定义规则：{r.get('name')} - {r.get('description', '')}")

    if not errors:
        infos.insert(0, "硬规则校验通过")
    return {"errors": unique_messages(errors), "warnings": unique_messages(warnings),
            "infos": unique_messages(infos)}


def summarize_schedule(cfg: Dict[str, Any],
                        schedule: Dict[str, Dict[str, str]]) -> List[Dict[str, Any]]:
    cfg = normalize_config(cfg)
    md = month_days(int(cfg["year"]), int(cfg["month"]))
    names = all_staff(cfg) + (
        [cfg.get("supervisor_name", "客服主管")]
        if cfg.get("supervisor_name", "客服主管") in schedule else [])
    rows = []
    for n in names:
        row = schedule.get(n, {})
        c = Counter(row.get(str(d), "") for d in range(1, md + 1))
        prev = get_previous_shift(cfg, n)
        switches = 0
        for d in range(1, md + 1):
            sh = row.get(str(d), "") or "休"
            if prev != "休" and sh != "休" and shift_category(prev) != shift_category(sh):
                switches += 1
            prev = sh
        rows.append({
            "姓名": n, "休": c.get("休", 0), "白": c.get("白", 0),
            "中": c.get("中", 0), "晚": c.get("晚", 0),
            "天猫白": c.get("天猫白", 0), "天猫晚": c.get("天猫晚", 0),
            "转班次数": switches,
        })
    return rows


def build_conflict_advice(cfg: Dict[str, Any],
                           validation: Dict[str, List[str]]) -> List[str]:
    errors = validation.get("errors", [])
    warnings = validation.get("warnings", [])
    all_msgs = errors + warnings
    advice: List[str] = []

    tmall = cfg.get("tmall_staff", [])
    cover = cfg.get("tmall_cover_staff", [])
    pdd = cfg.get("pdd_staff", [])
    rest_gap_min = int(cfg.get("rest_gap_min", 5))
    switch_day = int(cfg.get("switch_day", 16))

    has_late_to_early = False
    has_tmall = False
    has_pdd_struct = False
    has_rest_gap = False
    has_consecutive = False
    has_fixed_rest_missing = False

    for msg in all_msgs:
        msg_str = str(msg)
        if "禁止晚转白" in msg_str or "晚转白" in msg_str:
            has_late_to_early = True
        if "天猫" in msg_str:
            has_tmall = True
        if "拼多多" in msg_str:
            has_pdd_struct = True
        if "休息间隔" in msg_str:
            has_rest_gap = True
        if "连续上班" in msg_str:
            has_consecutive = True
        if "指定休息未保留" in msg_str:
            has_fixed_rest_missing = True

    for msg in errors:
        msg_str = str(msg)
        if "禁止晚转白" in msg_str:
            parts = msg_str.split()
            if len(parts) >= 2:
                name = parts[0].strip()
                day_part = parts[1] if len(parts) > 1 else ""
                day_str = ""
                for ch in str(day_part):
                    if ch.isdigit():
                        day_str += ch
                day = int(day_str) if day_str else 0
                if day > 0:
                    advice.append(
                        f"晚转白修复：{name} 在第{day}号从晚班转到白班被禁止。"
                        f"建议在第{day - 1}号安排休息日作为过渡，"
                        f"或调整{name}的休息计划使第{day}号为休息/中班。"
                    )
        if "休息间隔" in msg_str and "->" in msg_str:
            parts = msg_str.split()
            name = parts[0].strip() if parts else ""
            try:
                arrow_idx = next(i for i, p in enumerate(parts) if "->" in p)
                gap_vals = str(parts[arrow_idx]).split("->")
                b1 = int(gap_vals[0]) if gap_vals else 0
                a2 = int(gap_vals[1]) if len(gap_vals) > 1 else 0
                gap = a2 - b1
                if gap < rest_gap_min and a2 > 0:
                    advice.append(
                        f"休息间隔修复：{name} 在{b1}号休息结束后，{a2}号再次休息，"
                        f"中间仅工作{gap}天，不足最低{rest_gap_min}天。"
                        f"建议将{b1}号的休息推迟到{b1 + rest_gap_min - gap}号之后，"
                        f"或将{a2}号的休息延后。"
                    )
            except (StopIteration, ValueError, IndexError):
                pass
        if "连续上班" in msg_str:
            if "超过绝对上限" in msg_str:
                advice.append(
                    f"连续上班超限：{msg_str.split('连续上班')[0].strip() if msg_str else msg_str}。"
                    f"建议增加休息日或调整休息分布，避免连续工作超过{cfg.get('max_consecutive_absolute_limit', 9)}天。"
                )
        if "指定休息未保留" in msg_str:
            advice.append(
                f"指定休息冲突：{msg_str}。"
                f"请确认指定休息未被自动排班覆盖，或取消该指定休息。"
            )

    if has_late_to_early:
        sw = switch_day
        advice.append(
            f"通用建议：半月调班期（第{sw}号前后）容易出现晚转白冲突。"
            f"可在切换日增加顺延天数（当前{cfg.get('tmall_switch_delay_max', 2)}天），"
            f"或在第{sw - 1}~{sw + 1}号之间安排更多休息日。"
        )
    if has_tmall:
        if cover:
            advice.append(
                f"天猫补班提示：当前可支援天猫的人员有 {', '.join(cover)}。"
                f"请检查这些人员的休息日是否与{', '.join(tmall)}的休息日重叠，"
                f"避免同一天无人可顶天猫班次。"
            )
    if has_pdd_struct:
        advice.append(
            "拼多多结构修复：4人在岗需2白2晚、3人在岗需1白1中1晚。"
            "请检查当天是否有天猫补班从拼多多抽调人员导致3人模式，"
            "或检查指定休息是否造成拼多多人员不足。"
        )
    if has_rest_gap or has_consecutive:
        advice.append(
            f"节奏调整：休息间隔最少{rest_gap_min}天是硬规则。"
            f"如果经常出现节奏违规，可考虑将每月休息天数从{cfg.get('monthly_rest_days', 4)}天适当调整。"
        )

    advice.append(
        "规则优先级页面已彻底重构：删除/关闭/移动规则会真实影响求解器；锁定硬规则不可删除。"
    )
    return unique_messages(advice, 8)
