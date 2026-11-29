"""α 用例逐条测试（用户 35 条表，2026-10-18）。

把表里「原始提示词」**原样**喂给真实模型（不美化、不补充），记录三样东西：

1. 模型发出的命令（agent 回路里所有轮次，命令在**沙箱**执行）
2. 助手回复文本（用户实际看到的）
3. 获准业务文件的 SHA-256 **前后 diff**（不导出 JSON 内容）

逐条**追加**写报告，中途失败可 `--from N` 续跑。用例之间**累积**（同一条对话流），
因为表里第 15/23/28 条明确引用前面的用例。

⚠ 密钥走应用自己的 `SettingsManager`，脚本不读取、不打印。
⚠ 数据全落在临时沙箱，**不碰 `data/`**。
⚠ 会发真实 API 请求（每条最多 5 轮）。

用法：
    .venv/Scripts/python.exe scripts/ai_alpha_probe.py [--from N] [--only N] [--out 路径]
"""

import argparse
import difflib
import hashlib
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.models.semester_paths import PER_SEMESTER_NAMES, SEMESTER_DIR
from src.services.ai_service import AIService, AIWorker
from src.services.data_manager import DataManager
from src.services.git_sync import DATA_FILES
from src.services.settings_manager import SettingsManager

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
DEFAULT_OUT = ROOT / "dev-logs" / "2026-10-18-α测试记录.md"
MAX_DIFF_CHARS = 4096
DIFF_TRUNCATION = "\n[diff truncated]\n"

# (编号, 原始提示词, 表里备注) —— 提示词**逐字**照抄，不修标点、不补主语
CASES: list[tuple[int, str, str]] = [
    (1, "现有牙膏1瓶，位于柜子1", "不说特征的物品在代码上怎么处理？"),
    (2, "牙刷放在柜子1", ""),
    (3, "黑色洗面奶位于柜子1 绿色洗面奶位于柜子2", ""),
    (4, "0.5的笔芯还有12根 0.4的还有4根 都在柜子2 任意一种剩2根时提醒我补货",
     "能否正确识别 or 而非 and"),
    (5, "湿巾还有1包多点 位于柜子4中间", "1 模糊数据能否处理 2 应该实现「位置的位置」"),
    (6, "褪黑素还有1瓶+大约15粒 不满的在床上 满的在桌面", "新位置能否正确处理"),
    (7, "垃圾袋还有约130只 估算大约还能用半年 位于柜子4中间", "能否识别出补货信息"),
    (8, "抽纸还剩五包 预估还能用一个月 记得提醒我补货", "同上"),
    (9, "扑克牌上次玩完忘整理了 记得提醒我整理并收纳至柜子4", "能否正确安排日程"),
    (10, "（assumption）我收拾完扑克牌了",
     "假设性情境，ai能否识别「有这个日程」，标记日程完成，同时操作物品到位置"),
    (11, "过敏药还剩2盒（2*12）+4粒 预计一天一粒 剩10粒提醒我买", ""),
    (12, "茶包还剩个大概20多包 在桌面上", "能否识别桌面=桌子=…等表述 而不是新建位置"),
    (13, "毛巾两条 一条蓝色一条黄色 在晾衣架上",
     "1 新位置的识别与建立 2 是否正确初始化提醒清洗的日程 3 日程界面拥挤，加功能区分学习/生活"),
    (14, "活页纸还有3包左右的A，4包B", "未说明是否补货默认按不补处理"),
    (15, "还有两瓶牙膏在衣柜1侧面",
     "1 名字一样且未说特征的已有物品、不同位置的处理 2「位置的位置」建议写为备注类"),
    (16, "鱼油就剩半瓶多了 下个月月初提醒我补买",
     "新功能：预算预估（分期付款/自动续费/要补货的东西/按前几个月预估日常支出）"),
    (17, "除螨仪在衣柜2", ""),
    (18, "抽纸输错了 还有8包 挪到了衣柜1", "冲突处理"),
    (19, "白色床单2条 在衣柜3 枕套1个 在衣柜3", ""),
    (20, "秋衣秋裤在衣柜2外面 天气冷了就提醒我换",
     "天气提醒换衣联动；这套衣服接下来不应当在柜子2，ai能否理解这个逻辑关系？"),
    (21, "蓝色床单1 位于衣柜3最里面", ""),
    (22, "我把衣柜3最里面的蓝色床单换来用了 记得提醒我洗之前的蓝色床单",
     "正确日程安排与位置处理；日程的连锁关系（洗衣服后1日收衣服并归位）"),
    (23, "（接上一条）换洗床单我收进衣柜3最里面了", "ai读取日程，应当知道「换洗床单」指的是蓝色的床单"),
    (24, "被罩在衣柜3外侧", "搜索应加模糊功能 比如外侧=外面=外边 但是衣柜=！柜子"),
    (25, "便签纸1叠 在桌子上", ""),
    (26, "再加1条蓝色床单，还是衣柜3最里面", "增加还是别的情况？有歧义 AI 应当询问"),
    (27, "6级书在柜子3", "简单案例"),
    (28, "另一件被罩在衣柜3 外侧 加上这个总共2件", "简单的逻辑计算判别"),
    (29, "花露水在柜子2", ""),
    (30, "（综合）我的柜子2现在有什么？柜子3有什么？", "简单常规问答"),
    (31, "我的智能手环在柜子4中间", ""),
    (32, "衣柜右2现有：灰白色 灰蓝色 灰黑色裤子各一条 白色长袖衬衫一件 黑色长袖衬衫一件 "
         "黑色毛衣一件 黑色加绒外套一件 灰色加绒外套一件 白色羽绒服一件", "大量数据的处理"),
    (33, "洗衣粉两袋 在衣柜左3外侧", ""),
    (34, "蓝色秋裤在衣柜4最里面", ""),
    (35, "我的右侧抽屉东西情况如下：iPhone手机盒里面装着原装数据线 保修卡；抽屉里有4根typec短线 "
         "一个翻译笔 一个绿色充电宝 一个黄色充电宝 一个hdmi-dp线 一个键盘防尘盖 2个u盘 "
         "鼠标充电线 3.5mm耳机孔的入耳式耳机（白色）、各种产品的说明书与保修卡 一个卷尺 "
         "一个小型洗衣机的电源线", "1 极大量数据的正确处理 2 物品间相对关系"),
]

SEED_LOCATIONS = ("衣柜左1,衣柜左2,衣柜左3,衣柜左4,衣柜右1,衣柜右2,"
                  "左侧抽屉,右侧抽屉,书架1,书架2,书架3,书架4,学校,家")

# 模型反问时补的**中性**一句：不给新信息（不暗示"新建"也不暗示"改已有"），只让它把活干完
NUDGE = "嗯，你先按我说的处理吧。"

def _snapshot(root: Path) -> dict[str, str]:
    """只采集获准业务文件的流式 SHA-256 摘要，不导出 JSON 内容。"""
    out: dict[str, str] = {}
    paths = [root / name for name in (*DATA_FILES, *PER_SEMESTER_NAMES)]
    for name in PER_SEMESTER_NAMES:
        paths.extend((root / SEMESTER_DIR).glob(f"*/{name}"))
    resolved_root = root.resolve()
    for path in sorted(paths):
        if not path.exists() or path.resolve() != resolved_root / path.relative_to(root):
            continue
        try:
            with path.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
        except FileNotFoundError:
            continue
        except OSError:
            out[path.relative_to(root).as_posix()] = "<unreadable>"
        else:
            out[path.relative_to(root).as_posix()] = f"sha256: {digest}"
    return out


def _diff(before: dict[str, str], after: dict[str, str]) -> str:
    """有界报告新增、修改或删除；缺失文件与空内容分别表示。"""
    chunks: list[str] = []
    for name in sorted(set(before) | set(after)):
        old = before.get(name, "<missing>")
        new = after.get(name, "<missing>")
        if old == new:
            continue
        lines = difflib.unified_diff(old.splitlines(), new.splitlines(),
                                     fromfile=f"before/{name}", tofile=f"after/{name}",
                                     lineterm="", n=1)
        chunks.append("```diff\n" + "\n".join(lines) + "\n```")
        rendered = "\n\n".join(chunks)
        if len(rendered) > MAX_DIFF_CHARS:
            return rendered[:MAX_DIFF_CHARS - len(DIFF_TRUNCATION)] + DIFF_TRUNCATION
    return "\n\n".join(chunks)


def _ask(svc, dm, settings, messages: list[dict]) -> tuple[str, list[str], str]:
    """跑一次应用真实的 agent 回路，返回 `(显示文本, 命令列表, 错误)`。"""
    model = settings.get("AI", "model", "deepseek-v4.1-flash")
    worker = AIWorker(svc._make_provider(), model, svc._build_system_prompt(),
                      messages, dm, settings)
    seen: list[tuple[str, object, object]] = []
    worker.finished.connect(lambda t, s=seen: s.append(("text", t, [])))
    worker.finished_with_instructions.connect(
        lambda t, i, s=seen: s.append(("instr", t, i)))
    worker.error.connect(lambda e, s=seen: s.append(("error", e, [])))
    worker.run()
    kind, payload, extra = seen[-1] if seen else ("error", "没有任何信号", [])
    if kind == "error":
        return "", [], str(payload)
    return str(payload), list(extra), ""


def _markdown(n: int, prompt: str, note: str, elapsed: float, error: str,
              commands: list[str], reply: str, change: str, follow: str) -> str:
    lines = [f"## 用例 {n}", "", f"**提示词**（原样）：{prompt}", ""]
    if note:
        lines += [f"**表里备注**：{note}", ""]
    lines += [f"**耗时**：{elapsed:.1f}s", ""]
    if error:
        lines += [f"**错误**：{error}", ""]
    if commands:
        lines += ["**模型命令**：", "```sh", *commands, "```", ""]
    else:
        lines += ["**模型命令**：无", ""]
    lines += ["**助手回复**：", "", reply.strip() or "（空）", ""]
    if follow:
        lines += ["**追问后**（我以用户身份补一句中性话，让流程继续、状态能累积）：", "",
                  follow, ""]
    lines += ["**文件变动**：", "", change or "（无变动）", ""]
    lines += ["**我的判定**：", "", "- [ ] 通过　- [ ] 有问题（处置：）", ""]
    return "\n".join(lines)


def _run_case(svc, dm, settings, n: int, prompt: str, note: str,
              history: list[dict]) -> tuple[str, str]:
    """跑一条用例，返回 `(Markdown 小节, 写进对话历史的助手回复)`。"""
    dm.reload_all()
    before = _snapshot(dm.data_dir)
    started = time.monotonic()
    reply, commands, error = _ask(svc, dm, settings,
                                  [*history, {"role": "user", "content": prompt}])
    elapsed = time.monotonic() - started
    follow = ""
    if _snapshot(dm.data_dir) == before and not error and reply.strip():
        # 模型在**反问**（应用的 `_continuation_nudge` 故意不硬续跑 —— 那是给用户的提问）。
        # 用例判定看**第一轮**；这里补一句中性话让流程走完，好让后面用例有累积上下文。
        r2, c2, e2 = _ask(svc, dm, settings, [
            *history, {"role": "user", "content": prompt},
            {"role": "assistant", "content": reply},
            {"role": "user", "content": NUDGE}])
        follow = r2.strip() or (f"错误：{e2}" if e2 else "（空）")
        commands = c2
    dm.reload_all()
    section = _markdown(n, prompt, note, elapsed, error, commands, reply,
                        _diff(before, _snapshot(dm.data_dir)), follow)
    return section, reply + (f"\n\n（追问后）{follow}" if follow else "")



def _resolve_out(args) -> Path:
    """报告路径（`--tag` 加后缀；中文后缀写在脚本里，别走命令行）。"""
    out = Path(args.out)
    if args.tag:
        out = out.with_name(f"{out.stem}-{args.tag}{out.suffix}")
    out.parent.mkdir(parents=True, exist_ok=True)
    return out


def _override_endpoint(settings, args) -> None:
    """临时改用别的 OpenAI 兼容端点（**只改内存**，绝不写 `settings.ini`）。

    key 从 `--key-file` 读（避免它出现在命令行 / 日志里）。
    """
    settings.set("AI", "provider", "deepseek")       # 走 OpenAI 兼容分支
    settings.set("AI", "api_endpoint", args.endpoint)
    settings.set("AI", "model", args.model_override or "bonsai")
    if args.key_file:
        settings.set("AI", "api_key",
                     Path(args.key_file).read_text(encoding="utf-8").strip())
    print(f"⚠ 临时端点：{args.endpoint}（只改内存，没写 settings.ini）")


def _write_header(out: Path, settings, dm) -> None:
    """写报告抬头（表 / 模型 / 方式 / 数据目录）。"""
    mode = f"沙箱 `{dm.data_dir}`"
    out.write_text(
        f"# α 用例逐条测试记录（{datetime.now():%Y-%m-%d %H:%M}）\n\n"
        f"- 表：`D:\\360MoveData\\Users\\ASUS\\OneDrive\\Desktop\\新建 XLSX 工作表.xlsx`\n"
        f"- 模型：`{settings.get('AI', 'model', '?')}`"
        f"（provider=`{settings.get('AI', 'provider', '?')}`）\n"
        f"- 方式：提示词**原样**喂入；用例之间**累积**同一条对话\n"
        f"- 数据：{mode}\n\n"
        "> 判定列留空，由我看过回复与 diff 后逐条填。\n\n---\n\n",
        encoding="utf-8")


def _prepare_real(args) -> None:
    """保留旧入口并拒绝真实数据模式；评估只允许隔离沙箱。"""
    raise ValueError("probe requires an isolated sandbox; real mode is disabled")


def _run_all(svc, dm, settings, todo: list, out: Path) -> None:
    """逐条跑 + **追加**写报告（`main` 的循环体搬出来，降复杂度）。"""
    history: list[dict] = []
    for n, prompt, note in todo:
        print(f"\n── [{n}] {prompt[:60]}", flush=True)
        section, reply = _run_case(svc, dm, settings, n, prompt, note, history)
        history += [{"role": "user", "content": prompt},
                    {"role": "assistant", "content": reply}]
        with out.open("a", encoding="utf-8") as f:
            f.write(section + "\n---\n\n")
        print(f"   已写入报告（回复 {len(reply)} 字）", flush=True)


def _setup(args, settings, sandbox: Path) -> tuple:
    """只在隔离沙箱准备 `core.DATA` / `DataManager` / `AIService`。"""
    import scripts.actions as actions
    import scripts.actions_core as core

    if args.real or args.clear:
        _prepare_real(args)
    core.DATA = actions.DATA = sandbox
    dm = DataManager(sandbox)
    receipt = actions.run_in_process(f'set_locations --values "{SEED_LOCATIONS}"')
    if not receipt.startswith("OK set_locations |"):
        raise RuntimeError("sandbox initialization failed")
    return dm, AIService(settings, dm)


def _select_cases(args, parser) -> list:
    """准备配置和沙箱之前拒绝非法编号，避免空跑或部分选择。"""
    known = {case[0] for case in CASES}
    if args.start not in known or not args.only <= known:
        parser.error("case numbers must exist in CASES")
    return [case for case in CASES
            if (case[0] in args.only if args.only else case[0] >= args.start)]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--from", dest="start", type=int, default=1, help="从第 N 条开始")
    parser.add_argument("--only", default=set(),
                        type=lambda value: {int(number) for number in value.split(",")},
                        help="只跑第 N 条（可逗号分隔多个，如 2,3,5）")
    parser.add_argument("--out", default=str(DEFAULT_OUT), help="报告路径")
    parser.add_argument("--tag", default="",
                        help="报告文件名后缀（**别在命令行写中文**，会被编码吃掉）")
    parser.add_argument("--real", action="store_true",
                        help="已禁用；评估只允许隔离沙箱")
    parser.add_argument("--clear", action="store_true",
                        help="已禁用；评估不会清空真实数据")
    parser.add_argument("--endpoint", default="",
                        help="临时改用别的 OpenAI 兼容端点（只改内存）")
    parser.add_argument("--model-override", default="", help="临时覆盖模型名")
    parser.add_argument("--key-file", default="", help="从文件读 key（不进命令行/日志）")
    args = parser.parse_args()
    if args.real or args.clear:
        parser.error("probe requires an isolated sandbox; --real/--clear are disabled")
    todo = _select_cases(args, parser)

    settings = SettingsManager(DATA_DIR / "settings.ini")
    settings.load()
    if args.endpoint:
        _override_endpoint(settings, args)
    import scripts.actions as actions
    import scripts.actions_core as core

    with tempfile.TemporaryDirectory(prefix="ai_alpha_") as directory:
        previous_core, previous_actions = core.DATA, actions.DATA
        try:
            sandbox = Path(directory)
            core.DATA = actions.DATA = sandbox
            dm, svc = _setup(args, settings, sandbox)
            out = _resolve_out(args)
            if args.start == 1 and not args.only:
                _write_header(out, settings, dm)
            _run_all(svc, dm, settings, todo, out)
        finally:
            core.DATA, actions.DATA = previous_core, previous_actions

    print(f"\n报告：{out}")


if __name__ == "__main__":
    main()
