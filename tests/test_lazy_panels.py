# ruff: noqa: ANN202, F401, F811, SIM300
"""方案 A-1：首屏延迟构建面板（`MD-files/PERFORMANCE_WORKFLOW.md` §3.1-1）。

**验收口径**（手册 §4.1：先写回归测试再动代码）：

1. **首屏只构造必要面板** —— 启动后立刻可用的面板（日程）必须已就绪；
   非首屏面板（作业 / 考试 / 习惯 / 记账 / 库存 / 备考）在首次进入前**不构造**；
2. **首次切页后行为不变** —— 切过去就有正确数据，`_refresh` 被真的调用过；
3. **事件不丢** —— 面板建好之前到达的 `data_changed`，建好后必须补刷一次
   （否则切过去看到的是建面板那一刻的旧数据）；
4. **属性访问兼容** —— `workspace._task_panel`、`_panel_map`、`switch_to` 全部照旧，
   已有测试与菜单入口不用改；
5. **可回退** —— `LAZY_PANELS=0` 时退回"全构造"，两种模式对外表现一致。
"""


from datetime import datetime, timedelta

import pytest

from src.models.course import PERIOD_TIMES
from src.services.data_manager import DataManager
from src.services.settings_manager import SettingsManager
from src.ui.components import panel_factory
from src.ui.components.main_workspace import (
    ALL_PANELS,
    ATTR_TO_KEY,
    KEY_TO_DOMAIN,
    MainWorkspace,
)
from src.ui.panels.task_cells import TITLE_COL
from src.ui.widgets import schedule_focus


class _PluginManager:
    """插件管理器替身（真实实现会扫目录并加载插件代码）。"""

    def list_plugins(self) -> list:
        return []

    def is_enabled(self, _name: str) -> bool:
        return False

    def toggle(self, _name: str, _enabled: bool) -> None:
        return None


def _workspace(tmp_path, monkeypatch, *, lazy: bool) -> MainWorkspace:
    monkeypatch.setattr(panel_factory, "LAZY_PANELS", lazy)
    settings = SettingsManager(tmp_path / "settings.ini")
    settings.load()
    dm = DataManager(tmp_path)
    return MainWorkspace(settings, dm, _PluginManager())


PANEL_DOMAINS = ("task", "habit", "routine", "exam", "expense", "inventory", "study")
EXPECTED_KEY_TO_DOMAIN = {
    "tasks": "task",
    "exams": "exam",
    "daily": "habit",
    "routines": "routine",
    "study": "study",
    "expenses": "expense",
    "inventory": "inventory",
}


def test_first_screen_is_ready_and_the_rest_is_deferred(tmp_path, qapp, monkeypatch) -> None:
    """⭐ 首屏面板已就绪；其余面板在首次进入前**没有构造**。

    这里用 `_panel_of(key)`（不触发构造的内部接口）判断 —— 直接读 `_task_panel`
    会按设计**立即构造**，那就测不到"延迟"了。设置页直接查实例字典，
    避免属性读取触发构造后让断言误通过。
    """
    ws = _workspace(tmp_path, monkeypatch, lazy=True)

    assert ws.schedule_view is not None, "日程是首屏，必须已构造"
    assert vars(ws).get("_settings_panel") is not None, "设置页由菜单直达，保持立即构造"
    for key in ATTR_TO_KEY.values():
        assert ws._panel_of(key) is None, f"{key} 不该在启动时构造"


def test_first_switch_builds_the_panel_and_shows_data(sandbox, qapp, monkeypatch) -> None:
    """首次切页自身完成构建，并显示正确面板与任务标题。"""
    ws = _workspace(sandbox, monkeypatch, lazy=True)
    ws._dm.tasks.add({"title": "算法实验"})
    assert ws._dm.tasks.save()
    assert ws._panel_of("tasks") is None, "首次切页前不应构造作业面板"

    ws.switch_to("tasks")

    panel = ws._panel_of("tasks")
    assert panel is not None, "switch_to 必须自行构造面板，不能靠断言读取属性补建"
    assert ws._stack.currentIndex() == ws._panel_map["tasks"]
    assert ws._stack.currentWidget() is panel
    assert panel._table.rowCount() == 1
    title_item = panel._table.item(0, TITLE_COL)
    assert title_item is not None
    assert title_item.text() == "算法实验"


def test_event_before_construction_is_replayed(tmp_path, qapp, monkeypatch) -> None:
    """待刷新事件必须在构造后恰好消费一次，不能靠构造或切页刷新蒙混过关。"""
    ws = _workspace(tmp_path, monkeypatch, lazy=True)
    slot = ws._slots["tasks"]
    assert ws._panel_of("tasks") is None
    assert not slot.built
    assert slot._pending == []

    refresh_calls = []
    build_panel = slot._build

    def build_with_refresh_spy():
        panel = build_panel()
        refresh = panel._refresh

        def record_refresh():
            refresh_calls.append(panel)
            refresh()

        # 构造函数可以自行读取最新模型；这里只计构造完成后的真正刷新。
        monkeypatch.setattr(panel, "_refresh", record_refresh)
        return panel

    monkeypatch.setattr(slot, "_build", build_with_refresh_spy)
    ws._dm.data_changed.emit("task")
    assert slot._pending == ["task"]
    assert ws._panel_of("tasks") is None
    assert not slot.built
    assert refresh_calls == []
    ws._dm.tasks.add({"title": "后来的作业"})

    panel = slot.panel()

    assert panel is ws._panel_of("tasks")
    assert slot.built
    assert slot._pending == []
    assert refresh_calls == [panel], "构造后必须实际回放一次，构造时读到新数据不算"
    assert panel._table.rowCount() == 1, "回放应刷新到最新数据"
    title_item = panel._table.item(0, TITLE_COL)
    assert title_item is not None
    assert title_item.text() == "后来的作业"

    assert slot.panel() is panel
    assert slot._pending == []
    assert refresh_calls == [panel], "再次取面板不能重复消费已回放事件"
    ws.switch_to("tasks", refresh=False)
    assert ws._stack.currentWidget() is panel
    assert refresh_calls == [panel], "禁用切页刷新后，不应掩盖或重复pending回放"


def test_every_nav_key_still_resolves(tmp_path, qapp, monkeypatch) -> None:
    """导航键集固定为这 10 项，索引须一一覆盖整个堆栈；新增键需显式更新契约。"""
    ws = _workspace(tmp_path, monkeypatch, lazy=True)
    expected_keys = (
        "schedule", "tasks", "exams", "daily", "routines",
        "study", "expenses", "inventory", "meals", "settings",
    )

    assert set(ws._panel_map) == set(expected_keys)
    assert ws._stack.count() == len(expected_keys)
    assert set(ws._panel_map.values()) == set(range(len(expected_keys)))

    for key in expected_keys:
        ws.switch_to(key)
        assert ws._stack.currentIndex() == ws._panel_map[key]


def test_attribute_access_builds_on_demand(tmp_path, qapp, monkeypatch) -> None:
    """属性首次访问才构造，再次访问复用实例；未知属性仍抛 AttributeError。"""
    ws = _workspace(tmp_path, monkeypatch, lazy=True)
    assert ws._panel_of("tasks") is None

    with pytest.raises(AttributeError):
        _ = ws._task_panel_typo
    assert ws._panel_of("tasks") is None, "未知属性不能触发面板构造"

    panel = ws._task_panel

    assert panel is not None and hasattr(panel, "_refresh")
    assert ws._panel_of("tasks") is panel
    assert ws._task_panel is panel, "重复属性访问必须复用首次构造的面板"

    with pytest.raises(AttributeError):
        _ = ws._task_panel_typo
    assert ws._panel_of("tasks") is panel, "未知属性不能替换已构造面板"


def test_eager_mode_behaves_the_same_outwardly(tmp_path, qapp, monkeypatch) -> None:
    """回退开关：`LAZY_PANELS=0` 全构造，对外行为一致。"""
    ws = _workspace(tmp_path, monkeypatch, lazy=False)

    for key in ATTR_TO_KEY.values():
        assert ws._built.get(key) is not None, f"{key} 非延迟模式启动即构造"
    panel = ws._built["tasks"]
    assert ws._task_panel is panel, "兼容属性必须复用启动时构造的面板"
    ws.switch_to("tasks")
    assert ws._stack.currentIndex() == ws._panel_map["tasks"]
    assert ws._stack.currentWidget() is panel


def test_event_mapping_is_unchanged(tmp_path, qapp, monkeypatch) -> None:
    """`EVENT_PANELS` 的语义不能被延迟构建改坏（域名映射仍全覆盖）。"""
    ws = _workspace(tmp_path, monkeypatch, lazy=True)
    for key in PANEL_DOMAINS:
        assert key in ALL_PANELS, key
    assert ws is not None


def test_every_lazy_key_translates_to_a_registered_domain() -> None:
    """⭐ 导航键 → 事件域名**必须**能翻译，且域名已在 `EVENT_PANELS` 登记。

    这条守卫来自一个**真实 bug**：`_refresh_by_panel` 曾直接拿导航键（`tasks`）
    去比对域名集合（`task`），单复数不符 → 事件静默不刷；只有 `inventory`
    恰好同名才正常工作。靠人眼看不出来，必须逐键核对。
    """
    from src.ui.components.main_workspace import EVENT_PANELS, KEY_TO_DOMAIN

    assert ATTR_TO_KEY
    assert KEY_TO_DOMAIN
    assert EVENT_PANELS
    assert set(ATTR_TO_KEY.values()) == set(EXPECTED_KEY_TO_DOMAIN)
    assert KEY_TO_DOMAIN == EXPECTED_KEY_TO_DOMAIN
    assert ALL_PANELS == frozenset(EXPECTED_KEY_TO_DOMAIN.values())
    for domain in EXPECTED_KEY_TO_DOMAIN.values():
        assert EVENT_PANELS.get(domain) == frozenset({domain})

    for attr, key in ATTR_TO_KEY.items():
        assert key in KEY_TO_DOMAIN, f"{attr} → {key} 没有域名翻译"
        domain = KEY_TO_DOMAIN[key]
        assert domain in ALL_PANELS, f"{key} → {domain} 不在 ALL_PANELS"
        # 每个域名都要能被"自己的域名事件"刷到
        assert domain in EVENT_PANELS.get(domain, frozenset()), \
            f"{domain} 的自身事件不能刷新它"


@pytest.mark.parametrize("lazy", [False, True])
def test_each_domain_refreshes_its_own_panel(sandbox, qapp, monkeypatch, lazy) -> None:
    """逐键验证：每个域名的事件都真的能刷到对应面板（不是只有 inventory）。"""
    ws = _workspace(sandbox, monkeypatch, lazy=lazy)
    hits: dict[str, int] = {}
    for _attr, key in ATTR_TO_KEY.items():
        ws.switch_to(key)                    # 构造出来
        panel = ws._built[key]
        # 默认参数把 key 绑在**当前**这一轮（闭包晚绑定会全记到最后一个键上）
        monkeypatch.setattr(panel, "_refresh",
                            lambda *a, _k=key, **k: hits.__setitem__(
                                _k, hits.get(_k, 0) + 1))

    for _attr, key in ATTR_TO_KEY.items():
        hits.clear()
        ws._dm.data_changed.emit(EXPECTED_KEY_TO_DOMAIN[key])
        ws._coalescer.flush()                # 合并器走事件循环，这里直接执行
        assert hits.get(key, 0) >= 1, f"{key} 没有被自己的域名事件刷到"
        assert hits == {key: 1}, f"{key} 的事件刷新了错误面板或重复刷新：{hits}"


def test_home_focus_follows_semester_switch_and_habit_completion(sandbox, qapp, monkeypatch) -> None:
    class FixedClock(datetime):
        @classmethod
        def now(cls, tz=None) -> datetime:
            return cls(2026, 11, 23, 8, tzinfo=tz)

    monkeypatch.setattr(schedule_focus, "datetime", FixedClock)
    ws = _workspace(sandbox, monkeypatch, lazy=True)
    dm = ws._dm
    today = FixedClock.now().date()
    semester = dm.create_semester("Classes", today)
    dm.courses.add_course({"name": "Algorithms", "day_of_week": today.isoweekday(),
                           "time_slots": [{"start": 1, "end": 1, "location": "A101"}]})
    assert dm.courses.save()
    habit = dm.habits.add_habit({"name": "Read", "schedule": {"type": "daily"}})
    assert dm.habits.save()
    dm.data_changed.emit("course")
    focus = ws.schedule_view.focus_summary
    assert "Algorithms" in focus.details.text()

    blank = dm.create_semester("Empty", today)
    assert dm.switch_semester(blank)
    assert focus.details.text() == "Read"
    dm.habits.log(habit, True)
    assert dm.habits.save()
    dm.data_changed.emit("habit")
    assert focus.isHidden()
    assert dm.switch_semester(semester)
    assert "Algorithms" in focus.details.text()


@pytest.mark.parametrize("lazy", [False, True])
def test_home_focus_falls_back_to_habits_after_last_course(
        sandbox, qapp, monkeypatch, lazy) -> None:
    ws = _workspace(sandbox, monkeypatch, lazy=lazy)
    dm = ws._dm
    today = datetime(2026, 11, 23).date()
    dm.create_semester("Last class", today)
    last_period = len(PERIOD_TIMES)
    dm.courses.add_course({
        "name": "Algorithms", "day_of_week": today.isoweekday(),
        "time_slots": [{"start": last_period, "end": last_period, "location": "A101"}],
    })
    assert dm.courses.save()
    dm.habits.add_habit({"name": "Read", "schedule": {"type": "daily"}})
    assert dm.habits.save()
    focus = ws.schedule_view.focus_summary
    start, end = PERIOD_TIMES[-1]
    before_class = datetime.fromisoformat(f"{today}T{start}") - timedelta(minutes=1)
    class_end = datetime.fromisoformat(f"{today}T{end}")

    focus.refresh(before_class)
    assert "Algorithms" in focus.details.text()
    assert not focus.isHidden()
    for now in (class_end, class_end + timedelta(minutes=1)):
        focus.refresh(now)
        assert focus.details.text() == "Read"
        assert not focus.isHidden()
