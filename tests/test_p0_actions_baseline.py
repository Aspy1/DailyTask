"""P0：actions_core 的载入基准按线程隔离，不跨请求共享。"""

import json
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import scripts.actions_core as core


def test_two_threads_do_not_share_loaded_baseline(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(core, "DATA", tmp_path)
    path = tmp_path / "habits.json"
    path.write_text(json.dumps({"_version": 1, "habits": [{"id": "base"}]}),
                    encoding="utf-8")
    both_loaded = Barrier(2)
    second_saved = Barrier(2)
    errors: list[str] = []

    def first() -> None:
        document = core.load("habits.json")
        both_loaded.wait(timeout=5)
        second_saved.wait(timeout=5)
        document["habits"] = [{"id": "from-first"}]
        try:
            core.save("habits.json", document)
        except core.ActionError as exc:
            errors.append(str(exc))

    def second() -> None:
        document = core.load("habits.json")
        both_loaded.wait(timeout=5)
        document["habits"] = [{"id": "from-second"}]
        core.save("habits.json", document)
        second_saved.wait(timeout=5)

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(first), pool.submit(second)]
        for future in futures:
            future.result(timeout=10)

    assert errors and "被其它程序改动" in errors[0]
    stored = json.loads(path.read_text(encoding="utf-8"))
    assert stored["habits"] == [{"id": "from-second"}], "第一线程覆盖了第二线程的提交"
