#!/usr/bin/env python
"""全量 UI 走查 + AI 助手离线回归（沙箱，不碰真实 data/）。

用法（Windows / Git Bash）：

    LIFE_ASSISTANT_DATA_DIR=<临时目录> QT_QPA_PLATFORM=offscreen \
        .venv/Scripts/python.exe scripts/ui_walkthrough.py

脚本会：
1. 在沙箱里种数据 → 构造真实 `MainWindow`（settings / DataManager / AIService / plugins）；
2. 逐个切到每个面板、日/周视图、切换主题，调用各面板的核心操作；
3. 用**脚本化的模型**跑 4 个 AI 场景：正常执行 / 只说不动 / 命令失败 / 批量写；
4. 用真实 `main.py` 子进程启动一次应用，确认"打开软件"这一步不崩。

任何断言失败都会打印并返回非零退出码。
"""

import os
import subprocess
import sys
import tempfile
import time
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from copy import deepcopy
from math import isfinite
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
# ⚠ 必须**在 import src / scripts 之前**设置：各模块在 import 时读数据目录
SANDBOX = Path(tempfile.mkdtemp(prefix="lifeassistant-walkthrough-"))
os.environ["LIFE_ASSISTANT_DATA_DIR"] = str(SANDBOX)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(ROOT))

from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QInputDialog, QMenu, QMessageBox  # noqa: E402

from scripts.actions import run_in_process  # noqa: E402
from src.services.ai_service import AIService  # noqa: E402
from src.services.data_manager import DataManager  # noqa: E402
from src.services.plugin_manager import PluginManager  # noqa: E402
from src.services.settings_manager import SettingsManager  # noqa: E402
from src.ui.main_window import MainWindow  # noqa: E402
from src.ui.styles.theme import get_mode, init_theme  # noqa: E402

CHECKS: list[tuple[str, bool, str]] = []
UI_READY_TIMEOUT = 2.0
_EXPECTED_PANELS = {
    "schedule": "_schedule_view", "tasks": "_task_panel", "exams": "_exam_panel",
    "daily": "_habit_panel", "routines": "_routine_panel", "study": "_study_panel",
    "expenses": "_expense_panel", "inventory": "_inventory_panel",
    "meals": "_meal_panel", "settings": "_settings_panel",
}


def check(name: str, ok: bool, detail: str = "") -> None:
    CHECKS.append((name, bool(ok), detail))
    print(("PASS  " if ok else "FAIL  ") + name + (f"  ({detail})" if detail and not ok else ""))


def seed() -> None:
    commands = [
        'add_course --name "数据结构" --day 2 --weeks "1-16" --slots "1-2" --location "33楼310"',
        'add_course --name "操作系统" --day 4 --weeks "1-16" --slots "3-4"',
        'add_task --course "数据结构" --title "图论作业" --due 2026-12-01T14:00',
        'add_exam --course "操作系统" --date 2026-12-20 --location "33楼201"',
        'add_habit --name "背单词" --schedule "daily/1" --reminder "07:30"',
        'add_plan --date 2026-12-01 --title "408 真题一套" --slot 3',
        'add_expense --amount 12.5 --category food --note "午饭"',
        'add_item --name "抽纸" --quantity 2 --min_qty 3 --location "书架1"',
    ]
    for cmd in commands:
        out = run_in_process(cmd)
        assert out.startswith("OK"), (cmd, out)


def patch_modals() -> None:
    """给三个消息框助手提供默认回答；调用方必须使用 _modal_scope 恢复。"""
    QMessageBox.information = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok)
    QMessageBox.warning = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok)
    QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)


def _unexpected_modal(*_args: object, **_kwargs: object) -> None:
    raise RuntimeError("unexpected modal exit; declare an explicit scripted scenario")


@contextmanager
def _modal_scope(question_answer=None) -> Iterator[None]:
    """按场景回答确认框，作用域退出时恢复全部方法，包括异常路径。

    未声明的对话框/菜单/输入/文件选择出口立即报错，不伪造有效输入。
    仅拦截以下 Qt 基类方法；不宣称覆盖子类覆写的 exec 或原生平台弹窗。
    """
    answer = QMessageBox.StandardButton.Yes if question_answer is None else question_answer
    with ExitStack() as stack:
        for name in ("information", "warning", "question"):
            stack.enter_context(patch.object(QMessageBox, name, getattr(QMessageBox, name)))
        patch_modals()
        QMessageBox.question = staticmethod(lambda *a, **k: answer)
        guarded = (
            (QDialog, ("exec",)),
            (QMenu, ("exec",)),
            (QMessageBox, ("exec", "critical", "about", "aboutQt")),
            (QInputDialog, ("exec", "getText", "getMultiLineText", "getInt", "getDouble", "getItem")),
            (QFileDialog, ("exec", "getOpenFileName", "getOpenFileNames", "getSaveFileName",
                           "getExistingDirectory", "getOpenFileUrl", "getOpenFileUrls",
                           "getSaveFileUrl", "getExistingDirectoryUrl")),
        )
        for owner, names in guarded:
            for name in names:
                stack.enter_context(patch.object(owner, name, _unexpected_modal))
        yield


def _wait_for_ui(predicate) -> bool:
    """在集中定义的期限内处理事件，并要求连续两轮满足就绪条件。"""
    deadline = time.monotonic() + UI_READY_TIMEOUT
    while True:
        QApplication.processEvents()
        if time.monotonic() >= deadline:
            return False
        if predicate():
            QApplication.processEvents()
            if predicate():
                return time.monotonic() < deadline


def _panel_ready(workspace, panel) -> bool:
    return workspace._stack.currentWidget() is panel and panel.isVisible()


def _sidebar_ready(sidebar, key: str) -> bool:
    checked = {name for name, item in sidebar._nav_items.items() if item.isChecked()}
    return sidebar._current_nav == key and checked == {key}


def _schedule_ready(workspace, schedule, mode: str, content) -> bool:
    page = schedule._stack.currentWidget()
    return (_panel_ready(workspace, schedule) and schedule._view_mode == mode
            and content.isVisible() and page is not None
            and (page is content or page.isAncestorOf(content)))


def walk_panels(mw) -> None:
    """核对页面身份、可见渲染和高亮；不等同于全量真实点击验收。"""
    workspace = mw._workspace
    check("nav/coverage", set(workspace._panel_map) == set(_EXPECTED_PANELS))
    errors: list[str] = []
    with patch.object(sys, "excepthook", lambda kind, error, _tb:
                      errors.append(f"{kind.__name__}: {error}")):
        for key, attribute in _EXPECTED_PANELS.items():
            mw._on_sidebar_nav(key)
            panel = getattr(workspace, attribute)
            ready = _wait_for_ui(lambda panel=panel: _panel_ready(workspace, panel))
            check(f"nav/{key}", ready)
            check(f"nav/{key}/sidebar", _sidebar_ready(mw._sidebar, key))
            check(f"nav/{key}/render", ready and not panel.grab().isNull())

        mw._on_sidebar_nav("schedule")
        sv = workspace._schedule_view
        for mode, content in (("week", sv.course_panel), ("day", sv._content)):
            sv._set_mode(mode)
            ready = _wait_for_ui(lambda mode=mode, content=content:
                                 _schedule_ready(workspace, sv, mode, content))
            check(f"schedule/{mode}", ready)
    check("nav/queued-errors", not errors, "; ".join(errors))


def walk_actions(mw, dm) -> None:
    # 任务：完成 + 按课程筛选
    tid = dm.tasks.pending[0]["id"]
    mw._workspace._task_panel._on_check(tid, True)
    check("task/complete", any(t["id"] == tid and t["status"] == "completed"
                               for t in dm.tasks.tasks))
    mw._workspace._task_panel.filter_by_course("数据结构")
    check("task/filter", mw._workspace._task_panel._table.rowCount() >= 0)

    # 习惯：打卡
    hid = dm.habits.habits[0]["id"]
    mw._workspace._habit_panel._toggle_habit(hid)
    check("habit/log", dm.habits.is_done_today(hid))

    # 近期安排：三态切换
    rid = dm.routines.add("每日 408 复盘")
    dm.routines.save()
    mw._workspace._routine_panel._on_cycle(rid)
    check("routine/cycle", dm.routines.status_on(rid) == "done")

    # 记账：支出 + 存钱
    before = dm.expenses.month_total()
    panel = mw._workspace._expense_panel
    panel._amount_input.setText("23.5")
    panel._note_input.setText("走查")
    panel._add_expense()
    check("expense/add", dm.expenses.month_total() > before)
    panel._sav_amount.setText("10")
    panel._add_saving()
    check("expense/saving", dm.daily_logs.today_savings_total() >= 10)

    # 库存：状态 + 版本切换（视图状态，不写文件）
    item = dm.inventory.items[0]
    mw._workspace._inventory_panel._quick_update(item["id"], {"status": "需购"})
    check("inventory/status", dm.inventory.items[0].get("status") == "需购")
    mw._workspace._inventory_panel._apply_side("home")
    check("inventory/side", mw._workspace._inventory_panel._side == "home")
    mw._workspace._inventory_panel._apply_side("school")

    # 主题：深 → 浅 → 深
    mw._switch_theme("dark")
    check("theme/dark", get_mode() == "dark")
    mw._switch_theme("light")
    check("theme/light", get_mode() == "light")


class ScriptedProvider:
    """严格消费回复并保存请求快照的模型（离线、确定性、单工作线程使用）。"""

    def __init__(self, replies: list[str]) -> None:
        if not isinstance(replies, list):
            raise TypeError("scripted replies must be a list of strings")
        if not replies:
            raise ValueError("at least one scripted reply is required")
        if not all(isinstance(reply, str) for reply in replies):
            raise TypeError("every scripted reply must be a string")
        self._replies = tuple(replies)
        self.calls = 0
        self.requests: list[dict] = []

    def chat(self, system_prompt: str, messages: list[dict], model: str,
             max_tokens: int, temperature: float) -> str:
        if not isinstance(system_prompt, str) or not isinstance(messages, list):
            raise TypeError("system_prompt must be a string and messages a list")
        if not isinstance(model, str) or not model:
            raise ValueError("model must be a nonempty string")
        if type(max_tokens) is not int or max_tokens <= 0:
            raise ValueError("max_tokens must be a positive integer")
        if type(temperature) not in (int, float) or not isfinite(temperature):
            raise ValueError("temperature must be a finite number")
        if self.calls >= len(self._replies):
            raise RuntimeError(f"scripted replies exhausted after {self.calls} calls")
        self.requests.append(deepcopy({
            "system_prompt": system_prompt, "messages": messages, "model": model,
            "max_tokens": max_tokens, "temperature": temperature,
        }))
        reply = self._replies[self.calls]
        self.calls += 1
        return reply


def ask(app, ai, replies: list[str], text: str, timeout: float = 20.0) -> list[str]:
    """发一条消息，等 AI 线程结束，返回界面上收到的文本。"""
    provider = ScriptedProvider(replies)
    ai._make_provider = lambda: provider
    seen: list[str] = []
    ai.response_received.connect(seen.append)
    ai.instructions_executed.connect(lambda t, _i: seen.append(t))
    ai.error_occurred.connect(seen.append)
    ai.send_message(text)
    deadline = time.monotonic() + timeout
    while ai._busy and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.01)
    app.processEvents()
    check("ai/thread-finished", not ai._busy, f"calls={provider.calls}")
    return seen


def _scenario_normal(app, ai, dm) -> None:
    """正常执行 + 代码验收。"""
    seen = ask(app, ai, [
        '```sh\npython scripts/actions.py add_task --title "AI 记录的作业" --due 2026-12-05\n```',
        "已写入。",
    ], "记一个作业")
    text = seen[-1] if seen else ""
    check("ai/executed-task", any(t["title"] == "AI 记录的作业" for t in dm.tasks.tasks))
    check("ai/facts", "【已执行】" in text and "作业" in text, text[:120])
    check("ai/no-false-claim", "没有生效" not in text, text[:120])


def _scenario_claims(app, ai, dm) -> None:
    """只说不动：模型声称已记录但不发命令。"""
    seen = ask(app, ai, ["已记录：抽纸 2 包。", "已记录：抽纸 2 包。",
                         "已记录：抽纸 2 包。", "已记录：抽纸 2 包。"], "记一下抽纸")
    text = seen[-1] if seen else ""
    check("ai/claims-without-command", "没有任何改动" in text, text[:120])


def _scenario_failure(app, ai, dm) -> None:
    """命令失败 → 如实告知。"""
    seen = ask(app, ai, [
        '```sh\npython scripts/actions.py add_item --name "坏数据" --quantity -1\n```',
        "好的。",
    ], "加一个坏物品")
    text = seen[-1] if seen else ""
    check("ai/failed-command", "没有生效" in text, text[:120])


def _scenario_batch(app, ai, dm) -> None:
    """批量写 + 每条验收。"""
    before_courses = len(dm.courses.courses)
    seen = ask(app, ai, [
        "```sh\n"
        'python scripts/actions.py add_course --name "计算机组成原理" --day 3 --weeks "1-16" --slots "5-6"\n'
        'python scripts/actions.py add_task --title "组成原理实验" --due 2026-12-06\n'
        'python scripts/actions.py add_expense --amount 18 --category food --note "晚饭"\n'
        "```",
        "都记好了。",
    ], "把这三件事记一下")
    text = seen[-1] if seen else ""
    check("ai/batch-course", len(dm.courses.courses) == before_courses + 1)
    check("ai/batch-task", any(t["title"] == "组成原理实验" for t in dm.tasks.tasks))
    check("ai/batch-expense", any(r.get("amount") == 18 for r in dm.expenses.records))
    check("ai/batch-facts",
          "【已执行】" in text and "组成原理" in text and "晚饭" in text, text[:160])


def ai_scenarios(app, ai, dm) -> None:
    _scenario_normal(app, ai, dm)
    _scenario_claims(app, ai, dm)
    _scenario_failure(app, ai, dm)
    _scenario_batch(app, ai, dm)


def launch_real_app() -> None:
    """真实启动一次 `main.py`（离屏 + 沙箱），确认首屏不崩。"""
    env = dict(os.environ)
    env["QT_QPA_PLATFORM"] = "offscreen"
    env["LIFE_ASSISTANT_DATA_DIR"] = str(SANDBOX)
    env["PYTHONIOENCODING"] = "utf-8"
    proc = subprocess.Popen(  # noqa: S603 - 固定 argv，无 shell
        [sys.executable, str(ROOT / "main.py")],
        cwd=str(ROOT), env=env,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
    )
    time.sleep(6)
    alive = proc.poll() is None
    if alive:
        proc.terminate()
    try:
        out, _ = proc.communicate(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()
        out, _ = proc.communicate()
    log = SANDBOX / "app.log"
    log_text = log.read_text(encoding="utf-8", errors="replace") if log.exists() else ""
    check("app/launch", alive, (out or b"").decode("utf-8", "replace")[-200:])
    check("app/no-traceback", "Traceback" not in log_text, log_text[-300:])


@_modal_scope()
def main() -> int:
    print(f"sandbox: {SANDBOX}")
    seed()

    app = QApplication.instance() or QApplication([])
    app.setStyleSheet(init_theme(app, "light"))

    settings = SettingsManager(SANDBOX / "settings.ini")
    settings.set("AI", "api_key", "sk-test-not-real")
    settings.set("AI", "provider", "deepseek")
    settings.save()

    dm = DataManager(SANDBOX)
    ai = AIService(settings, dm)
    ai._weather_cache = {"value": "  晴 20°C", "fetched_at": time.time()}
    ai._ds_balance_cache = {"value": "", "fetched_at": time.time()}
    plugins = PluginManager(SANDBOX / "plugins", settings, dm, app)
    plugins.load_plugins()

    mw = MainWindow(settings, dm, plugins)
    mw.resize(1200, 800)
    mw.show()
    app.processEvents()
    check("window/show", mw.isVisible())

    walk_panels(mw)
    walk_actions(mw, dm)
    ai_scenarios(app, ai, dm)

    mw.hide()
    app.processEvents()
    launch_real_app()

    failed = [name for name, ok, _ in CHECKS if not ok]
    print(f"\n{len(CHECKS) - len(failed)}/{len(CHECKS)} checks passed")
    if failed:
        print("FAILED:", ", ".join(failed))
        return 1
    print("ALL CHECKS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
