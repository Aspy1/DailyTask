"""提交信息门禁的标准库纯逻辑测试，不依赖 Qt 或真实用户数据。"""

from __future__ import annotations

import io
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import check_commit_msg


class CommitMessageTests(unittest.TestCase):
    def test_accepts_all_supported_prefixes(self) -> None:
        for prefix in ("fix", "feat", "docs", "chore", "refactor", "test", "perf", "build", "ci"):
            with self.subTest(prefix=prefix):
                self.assertEqual(check_commit_msg.validate_message(f"{prefix}: add checks"), [])

    def test_accepts_exactly_sixty_characters(self) -> None:
        self.assertEqual(check_commit_msg.validate_message("fix: " + "x" * 55), [])

    def test_accepts_git_comments_and_blank_lines(self) -> None:
        message = "\n# Git comment\nfix: preserve hook support\n\n# Another comment\n"
        self.assertEqual(check_commit_msg.validate_message(message), [])

    def test_rejects_invalid_prefix_or_spacing(self) -> None:
        for message in ("bug: add checks", "Fix: add checks", "fix:add checks", "fix:  add checks",
                        "fix : add checks", " fix: add checks", "fix: add checks "):
            with self.subTest(message=message):
                self.assertTrue(check_commit_msg.validate_message(message))

    def test_rejects_sixty_one_characters(self) -> None:
        self.assertTrue(check_commit_msg.validate_message("fix: " + "x" * 56))

    def test_rejects_missing_description_or_multiple_lines(self) -> None:
        for message in ("", "\n", "# comment only\n", "fix: ", "fix: subject\nbody"):
            with self.subTest(message=message):
                self.assertTrue(check_commit_msg.validate_message(message))

    def test_preserves_english_ascii_requirement(self) -> None:
        for message in ("fix: 修复", "fix: add\tchecks"):
            with self.subTest(message=message):
                self.assertTrue(check_commit_msg.validate_message(message))

    def test_main_accepts_msg_without_reading_stdin(self) -> None:
        with patch("sys.stdin", new=io.StringIO("invalid stdin")):
            self.assertEqual(check_commit_msg.main(["--msg", "ci: add checks"]), 0)

    def test_main_rejects_invalid_or_empty_msg(self) -> None:
        for message in ("bad message", "", "fix: " + "x" * 56):
            with self.subTest(message=message), patch("sys.stdout", new_callable=io.StringIO) as output:
                self.assertEqual(check_commit_msg.main(["--msg", message]), 1)
                self.assertTrue(output.getvalue())

    def test_main_reads_stdin(self) -> None:
        for message, expected in (("test: add checks\n", 0), ("bad message\n", 1), ("", 1)):
            with (self.subTest(message=message), patch("sys.stdin", new=io.StringIO(message)),
                  patch("sys.stdout", new_callable=io.StringIO)):
                self.assertEqual(check_commit_msg.main([]), expected)

    def test_main_preserves_message_file_argument(self) -> None:
        with patch.object(Path, "read_text", return_value="build: add checks\n") as read_text:
            self.assertEqual(check_commit_msg.main(["message.txt"]), 0)
            read_text.assert_called_once_with(encoding="utf-8")

    def test_main_reports_file_read_errors(self) -> None:
        for error in (OSError("missing file"), UnicodeError("invalid UTF-8")):
            with (self.subTest(error=error), patch.object(Path, "read_text", side_effect=error),
                  patch("sys.stdout", new_callable=io.StringIO) as output):
                self.assertEqual(check_commit_msg.main(["message.txt"]), 1)
                self.assertIn("Cannot read commit message:", output.getvalue())

    def test_main_reports_stdin_read_errors(self) -> None:
        for error in (OSError("unavailable stdin"), UnicodeError("invalid input encoding")):
            with (self.subTest(error=error), patch("sys.stdin.read", side_effect=error),
                  patch("sys.stdout", new_callable=io.StringIO) as output):
                self.assertEqual(check_commit_msg.main([]), 1)
                self.assertIn("Cannot read commit message:", output.getvalue())

    def test_main_rejects_conflicting_sources(self) -> None:
        with patch("sys.stderr", new_callable=io.StringIO) as output, self.assertRaises(SystemExit) as raised:
            check_commit_msg.main(["message.txt", "--msg", "fix: add checks"])
        self.assertEqual(raised.exception.code, 2)
        self.assertIn("cannot be used together", output.getvalue())


if __name__ == "__main__":
    unittest.main()
