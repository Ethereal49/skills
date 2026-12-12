#!/usr/bin/env python3
"""multi-model-workflow 的机械检查：派发前记录目录状态，代理完成后核对它改了什么。

  mmw-check.py snap   <目录> <快照文件> [--require-clean]
  mmw-check.py verify <目录> <快照文件> [--allow <清单文件>]

snap    记录 HEAD、当前分支，以及每个有改动或未跟踪文件的状态、大小和修改时间。
        --require-clean：目录有未提交的改动时不写快照，列出这些文件（实现者的 worktree 必须干净）。
verify  和快照比较。
        不带 --allow：只读阶段。任何文件变化、提交或换分支都算越界。
        带 --allow：读写阶段。提交或换分支算越界（实现者不提交）；清单外的文件变化算越界；
        列出新建文件，因为 git diff 不显示它们，要单独读。

清单文件：一行一个路径，相对于仓库根目录；以 / 结尾表示整个目录；空行和 # 开头的行忽略。
退出码：0 通过；3 越界（或 --require-clean 时目录不干净）；1 用法错误、不是 git 仓库或快照不存在。
局限：只看 git 能看到的文件。.gitignore 忽略的路径（node_modules、缓存等）中的变化查不到。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from typing import Optional

Entry = list  # [status, size or None, mtime_ns or None]


class Usage(Exception):
    pass


def git(top: str, *args: str) -> subprocess.CompletedProcess:
    # --no-optional-locks: a plain `git status` may rewrite the index, which would itself count as a change
    return subprocess.run(
        ["git", "--no-optional-locks", "-C", top, "-c", "core.quotePath=false", *args],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )


def toplevel(folder: str) -> str:
    got = git(folder, "rev-parse", "--show-toplevel")
    if got.returncode != 0:
        raise Usage(f"不是 git 仓库：{folder}")
    return got.stdout.strip()


def state(top: str) -> dict:
    head = git(top, "rev-parse", "--verify", "-q", "HEAD").stdout.strip()
    branch = git(top, "symbolic-ref", "-q", "--short", "HEAD").stdout.strip()
    listed = git(top, "status", "--porcelain=v1", "-z", "-uall", "--no-renames")
    if listed.returncode != 0:
        raise Usage(f"git status 失败：{listed.stderr.strip()}")
    entries: dict[str, Entry] = {}
    for item in listed.stdout.split("\0"):
        if len(item) < 4:
            continue
        status, rel = item[:2], item[3:]
        try:
            st = os.stat(os.path.join(top, rel))
            entries[rel] = [status, st.st_size, st.st_mtime_ns]
        except OSError:
            entries[rel] = [status, None, None]
    return {"top": top, "head": head, "branch": branch, "entries": entries}


def load_allow(path: str) -> list[str]:
    try:
        with open(path, encoding="utf-8") as f:
            lines = [ln.strip() for ln in f]
    except OSError as err:
        raise Usage(f"读不了清单文件：{err}")
    allow = []
    for ln in lines:
        if not ln or ln.startswith("#"):
            continue
        allow.append(ln[2:] if ln.startswith("./") else ln)
    return allow


def allowed(path: str, allow: list[str]) -> bool:
    return any(path == a or (a.endswith("/") and path.startswith(a)) for a in allow)


def snap(folder: str, snapfile: str, require_clean: bool) -> int:
    now = state(toplevel(folder))
    if require_clean and now["entries"]:
        print(f"目录不干净，没有写快照。未提交的改动（{len(now['entries'])} 个）：")
        for rel, (status, _, _) in sorted(now["entries"].items()):
            print(f"  {status} {rel}")
        return 3
    os.makedirs(os.path.dirname(os.path.abspath(snapfile)), exist_ok=True)
    with open(snapfile, "w", encoding="utf-8") as f:
        json.dump(now, f, ensure_ascii=False, indent=1)
    dirty = f"，已有 {len(now['entries'])} 个未提交的改动" if now["entries"] else "，目录干净"
    print(f"已记录 {now['top']}：HEAD {now['head'][:8] or '（无提交）'}，分支 {now['branch'] or '（游离）'}{dirty}")
    return 0


def verify(folder: str, snapfile: str, allow_file: Optional[str]) -> int:
    try:
        with open(snapfile, encoding="utf-8") as f:
            before = json.load(f)
    except (OSError, ValueError) as err:
        raise Usage(f"读不了快照 {snapfile}：{err}")
    top = toplevel(folder)
    if os.path.realpath(top) != os.path.realpath(before["top"]):
        raise Usage(f"快照记录的是 {before['top']}，不是 {top}")
    after = state(top)
    allow = load_allow(allow_file) if allow_file else None
    problems: list[str] = []

    if after["head"] != before["head"] or after["branch"] != before["branch"]:
        line = f"HEAD 变了：{before['head'][:8] or '（无）'}（{before['branch'] or '游离'}）→ {after['head'][:8] or '（无）'}（{after['branch'] or '游离'}）"
        commits = git(top, "log", "--oneline", f"{before['head']}..{after['head']}").stdout.strip() if before["head"] and after["head"] else ""
        files = git(top, "diff", "--name-only", before["head"], after["head"]).stdout.split() if before["head"] and after["head"] else []
        if commits:
            line += "\n  新提交：\n" + "\n".join("    " + c for c in commits.splitlines())
        if files:
            line += "\n  提交中改的文件：" + "、".join(files)
        problems.append(line)

    b, a = before["entries"], after["entries"]
    changed = sorted(p for p in set(b) | set(a) if b.get(p) != a.get(p))
    created = [p for p in changed if p in a and a[p][0] == "??" and p not in b]

    if allow is None:
        if changed:
            problems.append("只读阶段有文件变了：\n" + "\n".join(f"  {a.get(p, ['  '])[0]} {p}" for p in changed))
    else:
        outside = [p for p in changed if not allowed(p, allow)]
        if outside:
            problems.append("清单外的文件变了：\n" + "\n".join(f"  {a.get(p, ['  '])[0]} {p}" for p in outside))

    if changed:
        print(f"变化的文件（{len(changed)} 个）：")
        for p in changed:
            print(f"  {a[p][0] if p in a else '已恢复'} {p}")
    else:
        print("没有文件变化。")
    if created:
        print("新建文件（git diff 不显示，要单独读）：")
        for p in created:
            print(f"  {p}")
    if problems:
        print("\n越界：")
        for line in problems:
            print("- " + line)
        return 3
    print("\n通过。")
    return 0


def main(argv: list[str]) -> int:
    try:
        if len(argv) >= 3 and argv[0] == "snap":
            extra = argv[3:]
            if extra not in ([], ["--require-clean"]):
                raise Usage("snap 只接受 --require-clean")
            return snap(argv[1], argv[2], bool(extra))
        if len(argv) >= 3 and argv[0] == "verify":
            extra = argv[3:]
            if extra and (len(extra) != 2 or extra[0] != "--allow"):
                raise Usage("verify 只接受 --allow <清单文件>")
            return verify(argv[1], argv[2], extra[1] if extra else None)
        raise Usage("用法见下")
    except Usage as err:
        print(f"错误：{err}\n\n{(__doc__ or '').strip()}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
