"""批次 1：从 actions 回执提取本次创建 ID。"""

from src.services import ai_verify
from src.services.ai_verify_receipt import created_id


def test_created_id_only_accepts_ok_operation_id() -> None:
    assert created_id("add_item", "OK add_item i_012 | 纸巾") == "i_012"
    assert created_id("add_item", "OK add_task t_001") == ""
    assert created_id("add_item", "OKAY add_item i_012") == ""
    assert created_id("add_item", "OK add_item | bad") == ""


def test_check_passes_created_id_to_verifier(tmp_path, monkeypatch) -> None:
    seen: list[dict] = []

    def verifier(_before: dict, args: dict, _data_dir) -> tuple[str, str]:
        seen.append(args)
        return ai_verify.VERIFIED, "ok"

    monkeypatch.setitem(ai_verify._CHECKS, "add_item", verifier)
    ai_verify.check("python scripts/actions.py add_item --name x", {"count": 0},
                    "OK add_item i_001 | x", tmp_path)
    assert seen[0]["_created_id"] == "i_001"
