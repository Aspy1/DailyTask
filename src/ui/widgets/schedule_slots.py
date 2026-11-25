"""把课程 / 计划 / 习惯归入 1–6 时段（从 `schedule_view` 搬出来）。

搬出来的原因：`schedule_view.py` 的 `ScheduleView` 类贴着 400/800 行上限，
而这三段是**纯映射逻辑**（数据 → 时段桶），跟界面无关，最好读也最好测。

⚠ `add_habit_to_slots` 需要 `dm`（判断习惯今天是否活跃）—— 显式传进来。
"""

from src.models.course import PERIOD_TIMES


def add_course_to_slots(slot_data: dict[int, list[dict]], course: dict) -> None:
    """把单门课程写入其占用的每个时段。

    ⚠ 教室存在 `time_slots[].location`（AI 导入与课程弹窗都写在这里），
    旧实现只读 `course["location"]` → **日视图永远不显示教室**。
    """
    for slot in course.get("time_slots", []):
        location = str(slot.get("location") or course.get("location") or "")
        try:
            start = int(slot.get("start") or 0)
            end = int(slot.get("end") or 0)
        except (TypeError, ValueError):
            continue            # 脏节次：跳过这一节，别让整页日程崩（复盘 401）
        if start < 1:
            continue            # 缺 start 也不能从 0 开始铺（会落到第 1 节）
        for s in range(start, end + 1):
            if 1 <= s <= len(slot_data):
                slot_data[s].append({
                    "type": "course",
                    "course": course,
                    "name": course.get("name", ""),
                    "location": location,
                })

def add_plan_to_slots(slot_data: dict[int, list[dict]], plan: dict) -> None:
    """把单条计划写入其时段。"""
    ts = plan.get("time_slot", 0)
    # ⚠ 脏数据（None / "3" / 3.7）会让范围比较抛 TypeError，整页刷新失败
    # （2026-11-25 复盘 2002）。这里统一折成 int：字符串数字可用，其余按 0 丢弃。
    try:
        ts = int(ts) if not isinstance(ts, bool) else 0
    except (TypeError, ValueError):
        ts = 0
    if 1 <= ts <= len(slot_data):
        slot_data[ts].append({
            "type": "plan",
            "plan": plan,
            "plan_type": plan.get("type", "custom"),
            "title": plan.get("title", ""),
            "course_name": plan.get("course_name", ""),
            "note": plan.get("note", ""),
            "done": bool(plan.get("done")),
        })

def slot_for_minutes(minutes: int, period_count: int | None = None) -> int | None:
    """把「当天分钟数」映射到节次（1 起）；不在任何时段返回 None。"""
    periods = PERIOD_TIMES if period_count is None else PERIOD_TIMES[:period_count]
    for i, (start_s, end_s) in enumerate(periods):
        s = int(start_s[:2]) * 60 + int(start_s[3:])
        e = int(end_s[:2]) * 60 + int(end_s[3:])
        if s <= minutes <= e:
            return i + 1
    return None


def add_habit_to_slots(slot_data: dict[int, list[dict]], h: dict, dm) -> None:
    """把单个当日活跃习惯按提醒时间归入时段（`dm` 用来判断今天是否活跃）。"""
    if not dm.habits.is_active_today(h["id"]):
        return
    rt = h.get("reminder_time", "").strip()
    h_min = 0
    if rt:
        try:
            hh, mm = rt.split(":")
            h_min = int(hh) * 60 + int(mm)
        except ValueError:
            h_min = 0
    slot = slot_for_minutes(h_min) or 1
    if 1 <= slot <= len(slot_data):
        slot_data[slot].append({
            "type": "habit",
            "habit": h,
            "name": h.get("name", ""),
            "duration": h.get("duration_minutes", 30),
            "reminder_time": rt,
            # 完成状态必须进入 item：`_content_hash()` 拿它判断"这个时段要不要重建"，
            # 否则打卡后卡片仍显示 ○（内容指纹没变 → 跳过重建）。
            "done": dm.habits.is_done_today(h["id"]),
        })
