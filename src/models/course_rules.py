"""课程"本周是否上课"与"同一时段两门课"的纯规则（无 Qt / 无 IO）。

**为什么要它**：选修课多 / 有重修时，**同一时段会有两门课**。周视图原来是
`setCellWidget` 直接放块 —— 同一格的第二门课会**静默覆盖**第一门，
课表上看起来"只有一门课"，用户根本不知道撞课了。

冲突判定要同时服务两处，所以抽成纯函数（与 `models/semester.py` 同一套路）：
- 周视图：把冲突格渲染成一个列出**两门课**的块
- 日视图：该时段卡片上加一行"两门课，记得请假"的提示
"""

from src.models.coerce import as_int


def _in_week_range(course: dict, week: int) -> bool:
    """Keep wholly unspecified ranges; validate explicit positive closed ranges."""
    weeks = course.get("weeks")
    if weeks is None or weeks == {}:
        return True
    if not isinstance(weeks, dict):
        raise ValueError("weeks must be an object with positive integer endpoints")
    try:
        w_start, w_end = as_int(weeks.get("start")), as_int(weeks.get("end"))
    except (ValueError, OverflowError) as error:
        raise ValueError("weeks contains an invalid endpoint") from error
    if w_start is None or w_end is None or not 1 <= w_start <= w_end:
        raise ValueError("weeks must be an ordered positive integer range")
    return w_start <= week <= w_end


def _parity_allows(course: dict, week: int) -> bool:
    """缺字段兼容 all；显式非法枚举以字段名诊断。"""
    parity = course.get("week_parity", "all")
    if not isinstance(parity, str):
        raise ValueError("week_parity must be all, odd or even")
    parity = parity.strip().lower()
    if parity not in ("all", "odd", "even"):
        raise ValueError("week_parity must be all, odd or even")
    if parity == "odd":
        return week % 2 == 1
    if parity == "even":
        return week % 2 == 0
    return True


def _excluded_weeks(course: dict) -> set[int]:
    """缺字段或 None 兼容为空；整数文本归一，非法容器/周次报错。"""
    values = course.get("excluded_weeks")
    if values is None:
        return set()
    if not isinstance(values, list):
        raise ValueError("excluded_weeks must be a list of positive integer weeks")
    try:
        weeks = {as_int(value) for value in values}
    except (ValueError, OverflowError) as error:
        raise ValueError("excluded_weeks contains an invalid week") from error
    if None in weeks or any(value < 1 for value in weeks):
        raise ValueError("excluded_weeks contains an invalid week")
    return weeks


def is_active_week(course: dict, week: int) -> bool:
    """该课程在第 `week` 周是否上课（周次范围 / 排除周 / 单双周）。"""
    return (_in_week_range(course, week)
            and week not in _excluded_weeks(course)
            and _parity_allows(course, week))


def slots_of(course: dict) -> list[int]:
    """课程占用的节次列表。

    ⚠ `end` 是**闭区间**：单节连堂写 `{"start": 1, "end": 1}`（真实数据就是这样），
    所以展开是 `range(start, end + 1)`。
    缺字段/None 兼容为空；非法容器或元素抛出含 time_slots 的 ValueError。
    """
    slots: list[int] = []
    time_slots = course.get("time_slots")
    if time_slots is None:
        return slots
    if not isinstance(time_slots, list):
        raise ValueError("time_slots must be a list of objects")
    for slot in time_slots:
        if not isinstance(slot, dict):
            raise ValueError("time_slots must be a list of objects")
        start, end = as_int(slot.get("start")), as_int(slot.get("end"))
        if start is None or end is None or start < 1 or end < start:
            continue
        slots.extend(range(start, end + 1))
    return slots


def courses_by_cell(courses: list[dict], week: int,
                    period_count: int | None = None) -> dict[tuple[int, int], list[dict]]:
    """`{(day_of_week, 节次): [课程, ...]}`（只含本周上课、且在节次范围内的课）。"""
    cells: dict[tuple[int, int], list[dict]] = {}
    for course in courses:
        if not is_active_week(course, week):
            continue
        day = as_int(course.get("day_of_week"))
        if day is None or not (1 <= day <= 7):
            continue
        for slot in slots_of(course):
            if period_count and slot > period_count:
                continue
            cells.setdefault((day, slot), []).append(course)
    return cells


def conflicts_by_cell(courses: list[dict], week: int,
                      period_count: int | None = None) -> dict[tuple[int, int], list[dict]]:
    """只保留**两门及以上**的格子：`{(day, 节次): [课程, ...]}`。"""
    return {key: value
            for key, value in courses_by_cell(courses, week, period_count).items()
            if len(value) > 1}


def find_conflicts(courses: list[dict], week: int,
                   period_count: int | None = None) -> list[dict]:
    """冲突列表（按天/节次排序）：`[{"day": 1, "slot": 3, "courses": [...]}]`。"""
    cells = conflicts_by_cell(courses, week, period_count)
    return [{"day": day, "slot": slot, "courses": value}
            for (day, slot), value in sorted(cells.items())]
