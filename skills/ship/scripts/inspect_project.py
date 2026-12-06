#!/usr/bin/env python3
"""Read-only inspector that profiles a project before Cloudflare shipping."""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any


SECRET_LINE_RE = re.compile(
    r"(?i)(?:cloudflare[_-]?api[_-]?token|api[_-]?key|access[_-]?token|secret[_-]?key|private[_-]?key|database[_-]?url)\s*[:=]\s*['\"]?([A-Za-z0-9_\-/:.@+]{16,})"
)
PLACEHOLDER_RE = re.compile(r"(?i)(?:example|placeholder|changeme|your[_-]|dummy|test[_-]?key|xxxx|123456)")
URL_CREDENTIAL_RE = re.compile(r"(https?://)([^/@\s]+)@")
FRAMEWORK_RULES = (
    ("nextjs-opennext", ("@opennextjs/cloudflare", "@cloudflare/next-on-pages", "next")),
    ("astro", ("astro",)),
    ("sveltekit", ("@sveltejs/kit",)),
    ("nuxt", ("nuxt",)),
    ("react-router", ("react-router", "@remix-run/cloudflare")),
    ("hono", ("hono",)),
    ("vite", ("vite",)),
)
IGNORE_SCAN_DIRS = {".git", "node_modules", ".venv", "venv", "dist", "build", ".next", ".nuxt", ".svelte-kit", ".wrangler", "__pycache__"}


def run_cmd(args: list[str], cwd: Path | None = None, timeout: int = 8) -> tuple[int, str, str]:
    try:
        completed = subprocess.run(
            args,
            cwd=str(cwd) if cwd else None,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        return completed.returncode, completed.stdout.strip(), completed.stderr.strip()
    except (OSError, subprocess.TimeoutExpired) as error:
        return 127, "", str(error)


def strip_jsonc_comments(text: str) -> str:
    """Remove // and /* */ comments and trailing commas for lightweight JSONC parsing."""
    output: list[str] = []
    in_string = False
    quote_char = ""
    escaped = False
    i = 0
    length = len(text)
    while i < length:
        ch = text[i]
        nxt = text[i + 1] if i + 1 < length else ""
        if in_string:
            output.append(ch)
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == quote_char:
                in_string = False
            i += 1
            continue
        if ch in ('"', "'"):
            in_string = True
            quote_char = ch
            output.append(ch)
            i += 1
            continue
        if ch == "/" and nxt == "/":
            i += 2
            while i < length and text[i] != "\n":
                i += 1
            continue
        if ch == "/" and nxt == "*":
            i += 2
            while i + 1 < length and not (text[i] == "*" and text[i + 1] == "/"):
                i += 1
            i += 2
            continue
        output.append(ch)
        i += 1
    cleaned = "".join(output)
    return re.sub(r",(\s*[}\]])", r"\1", cleaned)


def parse_wrangler_config(root: Path) -> dict[str, Any]:
    candidates = ("wrangler.jsonc", "wrangler.json", "wrangler.toml")
    found: Path | None = None
    for name in candidates:
        candidate = root / name
        if candidate.is_file():
            found = candidate
            break
    if found is None:
        return {"found": False}

    raw = found.read_text(encoding="utf-8", errors="replace")
    info: dict[str, Any] = {
        "found": True,
        "file": found.name,
        "bindings": {
            "d1": False,
            "r2": False,
            "kv": False,
            "queues": False,
            "durable_objects": False,
        },
        "has_assets": False,
        "has_main": False,
        "run_worker_first": [],
        "has_routes": False,
        "has_crons": False,
    }
    if found.suffix in {".json", ".jsonc"}:
        try:
            data = json.loads(strip_jsonc_comments(raw))
            if isinstance(data, dict):
                info["name"] = data.get("name")
                info["compatibility_date"] = data.get("compatibility_date")
                info["has_main"] = bool(data.get("main"))
                assets = data.get("assets")
                info["has_assets"] = isinstance(assets, dict)
                if isinstance(assets, dict) and isinstance(assets.get("run_worker_first"), list):
                    info["run_worker_first"] = [str(item) for item in assets["run_worker_first"]]
                info["has_routes"] = bool(data.get("routes") or data.get("route"))
                triggers = data.get("triggers")
                info["has_crons"] = isinstance(triggers, dict) and bool(triggers.get("crons"))
                info["bindings"]["d1"] = bool(data.get("d1_databases"))
                info["bindings"]["r2"] = bool(data.get("r2_buckets"))
                info["bindings"]["kv"] = bool(data.get("kv_namespaces"))
                info["bindings"]["queues"] = bool(data.get("queues"))
                info["bindings"]["durable_objects"] = bool(data.get("durable_objects"))
        except json.JSONDecodeError as error:
            info["parse_error"] = str(error)
    else:
        info["has_main"] = bool(re.search(r"^\s*main\s*=", raw, re.MULTILINE))
        info["has_assets"] = bool(re.search(r"^\s*\[assets\]", raw, re.MULTILINE))
        info["has_routes"] = bool(re.search(r"^\s*(?:routes|\[\[routes\]\]|route\s*=)", raw, re.MULTILINE))
        info["has_crons"] = bool(re.search(r"^\s*crons\s*=", raw, re.MULTILINE))
        info["bindings"]["d1"] = "d1_databases" in raw
        info["bindings"]["r2"] = "r2_buckets" in raw
        info["bindings"]["kv"] = "kv_namespaces" in raw
        info["bindings"]["queues"] = "queues" in raw
        info["bindings"]["durable_objects"] = "durable_objects" in raw
    return info


def inspect_package_json(root: Path) -> dict[str, Any]:
    pkg_path = root / "package.json"
    if not pkg_path.is_file():
        return {"found": False, "frameworks": [], "scripts": []}
    try:
        data = json.loads(pkg_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        return {"found": True, "parse_error": str(error), "frameworks": [], "scripts": []}

    deps = set(data.get("dependencies", {}).keys()) | set(data.get("devDependencies", {}).keys())
    frameworks = [name for name, markers in FRAMEWORK_RULES if any(marker in deps for marker in markers)]
    scripts = sorted(data.get("scripts", {}).keys()) if isinstance(data.get("scripts"), dict) else []
    has_mcp = any("modelcontextprotocol" in dep or "mcp" in dep.lower() for dep in deps)
    return {
        "found": True,
        "name": data.get("name"),
        "frameworks": frameworks,
        "scripts": scripts,
        "has_mcp_dep": has_mcp,
        "has_wrangler_dep": "wrangler" in deps,
    }


def inspect_git(root: Path) -> dict[str, Any]:
    code, top, _ = run_cmd(["git", "rev-parse", "--show-toplevel"], cwd=root)
    if code != 0:
        return {"is_git_repo": False}
    _, branch, _ = run_cmd(["git", "branch", "--show-current"], cwd=root)
    _, status_out, _ = run_cmd(["git", "status", "--porcelain"], cwd=root)
    dirty_lines = [line for line in status_out.splitlines() if line.strip()]
    _, remote_out, _ = run_cmd(["git", "remote", "-v"], cwd=root)
    remotes: dict[str, str] = {}
    for line in remote_out.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[0] not in remotes:
            remotes[parts[0]] = URL_CREDENTIAL_RE.sub(r"\1<redacted>@", parts[1])
    return {
        "is_git_repo": True,
        "repo_root_matches_target": Path(top).resolve() == root.resolve(),
        "branch": branch or "(detached)",
        "dirty_file_count": len(dirty_lines),
        "dirty_sample": dirty_lines[:10],
        "remotes": remotes,
    }


def scan_files_and_risks(root: Path) -> dict[str, Any]:
    found_files: dict[str, list[str]] = {
        "headers": [],
        "robots": [],
        "sitemap": [],
        "not_found": [],
        "workflows": [],
        "env_files": [],
        "index_html": [],
    }
    suspected_secrets: list[str] = []
    monorepo_candidates: list[str] = []

    for sub in ("apps", "packages", "sites", "workers"):
        sub_dir = root / sub
        if sub_dir.is_dir():
            for child in sorted(sub_dir.iterdir()):
                if child.is_dir() and ((child / "package.json").is_file() or (child / "wrangler.jsonc").is_file() or (child / "wrangler.toml").is_file()):
                    monorepo_candidates.append(str(child.relative_to(root)))

    workflow_dir = root / ".github" / "workflows"
    if workflow_dir.is_dir():
        found_files["workflows"] = sorted(
            str(path.relative_to(root)) for path in workflow_dir.iterdir() if path.is_file() and path.suffix in {".yml", ".yaml"}
        )

    for path in sorted(root.rglob("*")):
        rel_parts = path.relative_to(root).parts
        if any(part in IGNORE_SCAN_DIRS for part in rel_parts):
            continue
        if len(rel_parts) > 4 or not path.is_file():
            continue
        rel = str(path.relative_to(root))
        name = path.name
        if name == "_headers":
            found_files["headers"].append(rel)
        elif name == "robots.txt":
            found_files["robots"].append(rel)
        elif name == "sitemap.xml":
            found_files["sitemap"].append(rel)
        elif name == "404.html":
            found_files["not_found"].append(rel)
        elif name == "index.html":
            found_files["index_html"].append(rel)
        elif name == ".env" or (name.startswith(".env.") and not name.endswith((".example", ".sample", ".template"))):
            found_files["env_files"].append(rel)

        if path.suffix.lower() in {".js", ".mjs", ".cjs", ".ts", ".tsx", ".json", ".jsonc", ".toml", ".py", ".yml", ".yaml"}:
            try:
                if path.stat().st_size <= 256 * 1024:
                    text = path.read_text(encoding="utf-8", errors="ignore")
                    for match in SECRET_LINE_RE.finditer(text):
                        if not PLACEHOLDER_RE.search(match.group(1)):
                            suspected_secrets.append(rel)
                            break
            except OSError:
                pass

    gitignore_text = (root / ".gitignore").read_text(encoding="utf-8", errors="ignore") if (root / ".gitignore").is_file() else ""
    unignored_env = [
        env_file for env_file in found_files["env_files"]
        if ".env" not in gitignore_text and env_file not in gitignore_text
    ]

    return {
        "files": found_files,
        "monorepo_candidates": monorepo_candidates,
        "unignored_env_files": unignored_env,
        "suspected_secret_files": suspected_secrets[:10],
    }


def inspect_cli_tools() -> dict[str, Any]:
    tools: dict[str, Any] = {}
    for binary, version_args in (
        ("node", ["node", "--version"]),
        ("wrangler", ["wrangler", "--version"]),
        ("gh", ["gh", "--version"]),
    ):
        found = shutil.which(binary) is not None
        if not found:
            tools[binary] = {"installed": False}
            continue
        code, stdout, stderr = run_cmd(version_args)
        first_line = (stdout or stderr).splitlines()[0] if (stdout or stderr) else ""
        tools[binary] = {"installed": True, "ok": code == 0, "version": first_line}
    return tools


def infer_profile(pkg: dict[str, Any], wrangler: dict[str, Any], files: dict[str, Any]) -> dict[str, Any]:
    frameworks = set(pkg.get("frameworks", []))
    ssr_frameworks = frameworks & {"nextjs-opennext", "astro", "sveltekit", "nuxt", "react-router"}
    has_html = bool(files["files"]["index_html"]) or bool(frameworks & {"vite", "astro", "sveltekit", "nuxt", "nextjs-opennext", "react-router"})
    has_worker = bool(wrangler.get("has_main")) or bool(frameworks & {"hono"}) or bool(pkg.get("has_mcp_dep"))
    has_assets = bool(wrangler.get("has_assets")) or has_html
    bindings = wrangler.get("bindings", {})
    has_stateful = any(bindings.values())

    if ssr_frameworks:
        topology = "fullstack-framework"
    elif has_worker and has_assets:
        topology = "static-plus-worker"
    elif has_worker and not has_assets:
        topology = "api-or-mcp-worker"
    elif has_assets:
        topology = "pure-static"
    else:
        topology = "unknown"

    blockers: list[str] = []
    if files["suspected_secret_files"]:
        blockers.append("检测到疑似硬编码密钥文件，发布前请先审查并移至 Secrets")
    if files["unignored_env_files"]:
        blockers.append("存在未被 .gitignore 忽略的 .env 文件")
    if files["monorepo_candidates"]:
        blockers.append("检测到多个子应用目录，请确认具体要发布的项目目录")

    return {
        "topology": topology,
        "needs_worker_guardrails": topology in {"static-plus-worker", "fullstack-framework", "api-or-mcp-worker"},
        "needs_bot_fight_audit": topology in {"api-or-mcp-worker", "static-plus-worker"} or bool(pkg.get("has_mcp_dep")),
        "needs_seo_and_analytics": topology in {"pure-static", "static-plus-worker", "fullstack-framework"},
        "needs_stateful_backup": has_stateful,
        "recommended_next_checks": {
            "create_wrangler_config": not wrangler.get("found"),
            "add_headers_file": not bool(files["files"]["headers"]),
            "add_monitoring_workflow": not bool(files["files"]["workflows"]),
        },
        "blockers": blockers,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="只读探测目标项目形态与 Cloudflare 上线就绪度")
    parser.add_argument("project_dir", nargs="?", default=".", help="目标项目目录，默认当前目录")
    parser.add_argument("--pretty", action="store_true", help="格式化输出 JSON")
    args = parser.parse_args(argv)

    root = Path(args.project_dir).expanduser().resolve()
    if not root.is_dir():
        print(json.dumps({"error": f"目录不存在：{root}"}, ensure_ascii=False), file=sys.stderr)
        return 2

    pkg = inspect_package_json(root)
    wrangler = parse_wrangler_config(root)
    git_info = inspect_git(root)
    file_scan = scan_files_and_risks(root)
    cli_tools = inspect_cli_tools()
    profile = infer_profile(pkg, wrangler, file_scan)

    report = {
        "target_name": root.name,
        "profile": profile,
        "package": pkg,
        "wrangler": wrangler,
        "git": git_info,
        "scan": file_scan,
        "cli": cli_tools,
    }
    print(json.dumps(report, ensure_ascii=False, indent=2 if args.pretty else None))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
