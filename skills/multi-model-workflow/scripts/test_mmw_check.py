#!/usr/bin/env python3
"""mmw-check.py 的测试：每条对应流程中的一个检查目的。运行：python3 test_mmw_check.py"""
import os
import subprocess
import sys
import tempfile
import unittest

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "mmw-check.py")


def sh(cwd, *args):
    subprocess.run(args, cwd=cwd, check=True, capture_output=True)


class MmwCheck(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = os.path.join(self.tmp.name, "repo")
        os.makedirs(os.path.join(self.repo, "src"))
        sh(self.repo, "git", "init", "-q", "-b", "main")
        sh(self.repo, "git", "config", "user.email", "t@example.invalid")
        sh(self.repo, "git", "config", "user.name", "t")
        self.write("src/api.py", "a = 1\n")
        self.write("web/page.html", "<p>hi</p>\n")
        self.write("README.md", "readme\n")
        sh(self.repo, "git", "add", "-A")
        sh(self.repo, "git", "commit", "-qm", "base")
        self.snapfile = os.path.join(self.tmp.name, "state", "s.json")
        self.allow = os.path.join(self.tmp.name, "allow.txt")

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, rel, text):
        path = os.path.join(self.repo, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)

    def run_check(self, *args):
        got = subprocess.run([sys.executable, SCRIPT, *args], capture_output=True, text=True)
        return got.returncode, got.stdout + got.stderr

    def snap(self, *extra):
        return self.run_check("snap", self.repo, self.snapfile, *extra)

    def verify(self, allow_lines=None):
        if allow_lines is None:
            return self.run_check("verify", self.repo, self.snapfile)
        with open(self.allow, "w", encoding="utf-8") as f:
            f.write("\n".join(allow_lines) + "\n")
        return self.run_check("verify", self.repo, self.snapfile, "--allow", self.allow)

    # 只读阶段：没有改动时通过，任何写入都要被发现
    def test_readonly_no_change_passes(self):
        self.assertEqual(self.snap()[0], 0)
        code, out = self.verify()
        self.assertEqual(code, 0, out)

    def test_readonly_catches_edit_and_new_file(self):
        self.snap()
        self.write("src/api.py", "a = 2  # changed\n")
        self.write("notes.txt", "x\n")
        code, out = self.verify()
        self.assertEqual(code, 3, out)
        self.assertIn("src/api.py", out)
        self.assertIn("notes.txt", out)

    # 方案阶段在主仓库运行，主仓库可能已经有未提交的改动：已有的不算，再被改动要算
    def test_readonly_on_dirty_repo_ignores_existing_but_catches_retouch(self):
        self.write("README.md", "user edit\n")
        self.snap()
        code, out = self.verify()
        self.assertEqual(code, 0, out)
        self.write("README.md", "user edit, then agent edit\n")
        code, out = self.verify()
        self.assertEqual(code, 3, out)
        self.assertIn("README.md", out)

    def test_readonly_catches_revert_of_dirty_file(self):
        self.write("README.md", "user edit\n")
        self.snap()
        sh(self.repo, "git", "checkout", "--", "README.md")
        code, out = self.verify()
        self.assertEqual(code, 3, out)

    # 实现者的 worktree 必须干净
    def test_require_clean_refuses_dirty_and_writes_no_snapshot(self):
        self.write("src/api.py", "dirty\n")
        code, out = self.snap("--require-clean")
        self.assertEqual(code, 3, out)
        self.assertFalse(os.path.exists(self.snapfile))

    # 读写阶段：清单内的改动通过，并列出新建文件
    def test_write_stage_allowed_changes_pass_and_list_new_files(self):
        self.snap("--require-clean")
        self.write("src/api.py", "a = 2\n")
        self.write("src/新 文件.py", "b = 1\n")
        code, out = self.verify(["src/api.py", "src/新 文件.py"])
        self.assertEqual(code, 0, out)
        self.assertIn("新建文件", out)
        self.assertIn("src/新 文件.py", out)

    def test_write_stage_directory_entry(self):
        self.snap("--require-clean")
        self.write("src/deep/x.py", "x\n")
        code, out = self.verify(["# backend", "src/"])
        self.assertEqual(code, 0, out)

    def test_write_stage_catches_file_outside_list(self):
        self.snap("--require-clean")
        self.write("src/api.py", "a = 2\n")
        self.write("web/page.html", "<p>changed</p>\n")
        code, out = self.verify(["src/api.py"])
        self.assertEqual(code, 3, out)
        self.assertIn("清单外", out)
        self.assertIn("web/page.html", out)

    def test_write_stage_catches_deleted_file_outside_list(self):
        self.snap("--require-clean")
        os.remove(os.path.join(self.repo, "README.md"))
        code, out = self.verify(["src/"])
        self.assertEqual(code, 3, out)
        self.assertIn("README.md", out)

    # 实现者自己提交后 git status 是干净的；HEAD 检查要发现它
    def test_commit_by_implementer_is_caught(self):
        self.snap("--require-clean")
        self.write("src/api.py", "a = 3\n")
        sh(self.repo, "git", "commit", "-qam", "sneaky")
        code, out = self.verify(["src/api.py"])
        self.assertEqual(code, 3, out)
        self.assertIn("HEAD 变了", out)
        self.assertIn("sneaky", out)
        self.assertIn("src/api.py", out)

    def test_branch_switch_is_caught(self):
        self.snap()
        sh(self.repo, "git", "checkout", "-qb", "other")
        code, out = self.verify()
        self.assertEqual(code, 3, out)

    # 前端 worktree 先合并后端分支，再做快照：合并本身不算越界
    def test_snapshot_after_merge_has_no_false_positive(self):
        sh(self.repo, "git", "checkout", "-qb", "backend")
        self.write("src/api.py", "a = 9\n")
        sh(self.repo, "git", "commit", "-qam", "backend work")
        sh(self.repo, "git", "checkout", "-q", "main")
        sh(self.repo, "git", "merge", "-q", "backend")
        self.snap("--require-clean")
        self.write("web/page.html", "<p>new</p>\n")
        code, out = self.verify(["web/"])
        self.assertEqual(code, 0, out)

    def test_wrong_directory_and_missing_snapshot_are_usage_errors(self):
        self.assertEqual(self.run_check("verify", self.repo, self.snapfile)[0], 1)
        self.snap()
        other = os.path.join(self.tmp.name, "other")
        os.makedirs(other)
        sh(other, "git", "init", "-q")
        self.assertEqual(self.run_check("verify", other, self.snapfile)[0], 1)
        self.assertEqual(self.run_check("snap", self.tmp.name, self.snapfile)[0], 1)


if __name__ == "__main__":
    unittest.main()
