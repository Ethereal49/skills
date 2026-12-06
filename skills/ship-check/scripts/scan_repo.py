#!/usr/bin/env python3
"""Read-only repository profiler and risk-hint scanner for the ship-check skill.

Zero third-party dependencies. Never writes to disk, never makes network requests,
and never prints raw secret values or credential-bearing URLs.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path
from typing import Any


IGNORE_DIRS = {
    ".git",
    "node_modules",
    ".pnpm-store",
    ".venv",
    "venv",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    "dist",
    "build",
    "out",
    "target",
    ".next",
    ".nuxt",
    ".svelte-kit",
    ".astro",
    ".output",
    ".wrangler",
    ".turbo",
    ".vercel",
    "coverage",
    "vendor",
    "Pods",
    ".gradle",
    ".idea",
}

SOURCE_EXTS = {
    ".ts": "TypeScript",
    ".tsx": "TypeScript",
    ".mts": "TypeScript",
    ".cts": "TypeScript",
    ".js": "JavaScript",
    ".jsx": "JavaScript",
    ".mjs": "JavaScript",
    ".cjs": "JavaScript",
    ".py": "Python",
    ".go": "Go",
    ".rs": "Rust",
    ".java": "Java",
    ".kt": "Kotlin",
    ".rb": "Ruby",
    ".php": "PHP",
    ".cs": "C#",
    ".swift": "Swift",
    ".vue": "Vue",
    ".svelte": "Svelte",
    ".astro": "Astro",
    ".sql": "SQL",
    ".prisma": "Prisma",
    ".graphql": "GraphQL",
    ".gql": "GraphQL",
}

TEXT_SCAN_EXTS = set(SOURCE_EXTS.keys()) | {
    ".json",
    ".jsonc",
    ".toml",
    ".yml",
    ".yaml",
    ".ini",
    ".cfg",
    ".conf",
    ".tf",
    ".tfvars",
    ".sh",
    ".bash",
    ".zsh",
    ".html",
    ".htm",
    ".xml",
    ".env",
}

GENERATED_NAME_HINTS = (
    ".min.js",
    ".min.css",
    ".bundle.js",
    ".generated.",
    ".gen.",
    "_pb2.py",
    ".pb.go",
    ".d.ts",
    "package-lock.json",
    "pnpm-lock.yaml",
    "yarn.lock",
    "uv.lock",
    "poetry.lock",
    "Cargo.lock",
    "go.sum",
    "composer.lock",
    "Gemfile.lock",
)

MANIFEST_NAMES = {
    "package.json",
    "pyproject.toml",
    "requirements.txt",
    "Pipfile",
    "go.mod",
    "Cargo.toml",
    "Gemfile",
    "composer.json",
    "pom.xml",
    "build.gradle",
    "build.gradle.kts",
    "pubspec.yaml",
}

LOCKFILE_NAMES = {
    "package-lock.json",
    "pnpm-lock.yaml",
    "yarn.lock",
    "bun.lock",
    "bun.lockb",
    "uv.lock",
    "poetry.lock",
    "Pipfile.lock",
    "go.sum",
    "Cargo.lock",
    "Gemfile.lock",
    "composer.lock",
}

URL_CREDENTIAL_RE = re.compile(r"(https?://)([^/@\s]+)@")

PLACEHOLDER_RE = re.compile(
    r"(?i)(?:example|placeholder|changeme|your[_-]|dummy|fake|mock|sample|test[_-]?key|xxxx|0000|123456|replace[_-]?me|<[^>]+>|\$\{[^}]+\}|process\.env|os\.environ|env\.|string|undefined|null|false|true)"
)

SECRET_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("private_key_block", re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP )?PRIVATE KEY-----")),
    ("aws_access_key", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("github_token", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{30,}\b|\bgithub_pat_[A-Za-z0-9_]{30,}\b")),
    ("stripe_live_key", re.compile(r"\b(?:sk|rk)_live_[0-9A-Za-z]{20,}\b")),
    ("openai_or_anthropic_key", re.compile(r"\bsk-(?:proj-|ant-)[A-Za-z0-9_\-]{20,}\b")),
    ("slack_token", re.compile(r"\bxox[baprs]-[0-9A-Za-z-]{15,}\b")),
    (
        "generic_assigned_secret",
        re.compile(
            r"""(?i)\b(?:api[_-]?key|secret[_-]?key|access[_-]?token|auth[_-]?token|private[_-]?key|client[_-]?secret|jwt[_-]?secret|database[_-]?url|db[_-]?password|webhook[_-]?secret|signing[_-]?secret)\b\s*[:=]\s*['"]?([A-Za-z0-9_\-/:.@+=]{16,})['"]?"""
        ),
    ),
)

PATTERN_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "cors_wildcard",
        re.compile(
            r"""(?i)(?:Access-Control-Allow-Origin['"]?\s*[:=,]\s*['"]?\*|allow_origins\s*=\s*\[\s*['"]\*['"]|origin\s*:\s*(?:['"]\*['"]|true)\b)"""
        ),
    ),
    (
        "dangerous_html",
        re.compile(r"""(?:dangerouslySetInnerHTML|\bv-html\b|\.innerHTML\s*=|\bdocument\.write\()"""),
    ),
    (
        "eval_or_shell_exec",
        re.compile(r"""(?:\beval\s*\(|\bnew\s+Function\s*\(|shell\s*=\s*True\b)"""),
    ),
    (
        "raw_sql_interpolation",
        re.compile(
            r"""(?i)(?:(?:`[^`]*(?:SELECT|INSERT\s+INTO|UPDATE|DELETE\s+FROM)[^`]*\$\{)|(?:f['"][^'"]*(?:SELECT|INSERT\s+INTO|UPDATE|DELETE\s+FROM)[^'"]*\{))"""
        ),
    ),
)

FLOAT_MONEY_RE = re.compile(
    r"""(?i)\b(?:price|amount|balance|subtotal|total_amount|fee|refund_amount|tax_amount|unit_price)\b[^\n]{0,40}\b(?:FLOAT|DOUBLE|REAL|Float|Double|float32|float64)\b"""
)

TODO_RE = re.compile(r"\b(?:TODO|FIXME|HACK|XXX)\b")

DOMAIN_DEP_MARKERS: dict[str, tuple[str, ...]] = {
    "auth": (
        "next-auth",
        "@auth/",
        "@clerk/",
        "clerk",
        "lucia",
        "better-auth",
        "passport",
        "auth0",
        "@supabase/auth",
        "firebase-admin",
        "jsonwebtoken",
        "jose",
        "bcrypt",
        "bcryptjs",
        "argon2",
        "pyjwt",
        "passlib",
        "python-jose",
        "authlib",
        "devise",
        "saml",
        "passport-saml",
        "speakeasy",
        "otplib",
        "@simplewebauthn",
    ),
    "database": (
        "prisma",
        "@prisma/client",
        "drizzle-orm",
        "typeorm",
        "sequelize",
        "knex",
        "kysely",
        "mongoose",
        "pg",
        "postgres",
        "mysql2",
        "better-sqlite3",
        "@libsql/client",
        "@supabase/supabase-js",
        "sqlalchemy",
        "alembic",
        "psycopg",
        "psycopg2",
        "asyncpg",
        "pymongo",
        "sqlmodel",
        "django",
        "gorm.io",
        "sqlx",
        "diesel",
    ),
    "billing": (
        "stripe",
        "@stripe/",
        "paddle",
        "@paddle/",
        "lemonsqueezy",
        "@lemonsqueezy/",
        "braintree",
        "paypal",
        "adyen",
        "chargebee",
        "polar",
    ),
    "ai_llm": (
        "openai",
        "@anthropic-ai/sdk",
        "anthropic",
        "@google/genai",
        "@google/generative-ai",
        "google-genai",
        "ai",
        "@ai-sdk/",
        "langchain",
        "llama-index",
        "llamaindex",
        "litellm",
        "cohere",
        "mistral",
        "@modelcontextprotocol/",
        "mcp",
    ),
    "email": (
        "resend",
        "nodemailer",
        "@sendgrid/mail",
        "sendgrid",
        "postmark",
        "mailgun",
        "@aws-sdk/client-ses",
        "react-email",
        "@react-email/",
        "mjml",
    ),
    "async_jobs": (
        "bullmq",
        "bull",
        "agenda",
        "node-cron",
        "inngest",
        "@trigger.dev/",
        "@upstash/qstash",
        "celery",
        "rq",
        "dramatiq",
        "apscheduler",
        "temporal",
        "@temporalio/",
        "sidekiq",
        "ioredis",
        "redis",
    ),
    "observability": (
        "@sentry/",
        "sentry-sdk",
        "pino",
        "winston",
        "bunyan",
        "structlog",
        "loguru",
        "@opentelemetry/",
        "opentelemetry",
        "dd-trace",
        "posthog",
        "rollbar",
        "bugsnag",
        "prom-client",
        "prometheus-client",
    ),
    "testing": (
        "vitest",
        "jest",
        "mocha",
        "ava",
        "playwright",
        "@playwright/test",
        "cypress",
        "@testing-library/",
        "pytest",
        "hypothesis",
        "locust",
        "k6",
        "supertest",
        "httpx",
        "axe-core",
    ),
    "frontend": (
        "react",
        "next",
        "vue",
        "nuxt",
        "svelte",
        "@sveltejs/kit",
        "astro",
        "vite",
        "@angular/core",
        "tailwindcss",
        "i18next",
        "next-intl",
        "react-intl",
        "vue-i18n",
    ),
    "security_validation": (
        "zod",
        "valibot",
        "yup",
        "joi",
        "ajv",
        "pydantic",
        "helmet",
        "cors",
        "express-rate-limit",
        "@upstash/ratelimit",
        "slowapi",
        "dompurify",
        "sanitize-html",
        "bleach",
        "csurf",
    ),
}


def run_cmd(args: list[str], cwd: Path, timeout: int = 8) -> tuple[int, str, str]:
    try:
        proc = subprocess.run(
            args,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        return proc.returncode, proc.stdout.strip(), proc.stderr.strip()
    except (OSError, subprocess.TimeoutExpired) as error:
        return 127, "", str(error)


def is_generated_file(rel: str) -> bool:
    lower = rel.lower()
    return any(lower.endswith(hint) or hint in lower for hint in GENERATED_NAME_HINTS)


def is_test_file(rel: str) -> bool:
    lower = rel.lower()
    parts = Path(lower).parts
    if any(p in {"test", "tests", "__tests__", "spec", "specs", "e2e", "cypress"} for p in parts):
        return True
    name = Path(lower).name
    return (
        ".test." in name
        or ".spec." in name
        or name.startswith("test_")
        or name.endswith("_test.go")
        or name.endswith("_test.py")
        or name.endswith("_test.rs")
    )


def collect_dependencies(root: Path) -> dict[str, Any]:
    deps: set[str] = set()
    scripts: list[str] = []
    manifests_parsed: list[str] = []

    pkg_path = root / "package.json"
    if pkg_path.is_file():
        try:
            data = json.loads(pkg_path.read_text(encoding="utf-8", errors="replace"))
            if isinstance(data, dict):
                manifests_parsed.append("package.json")
                for key in ("dependencies", "devDependencies", "peerDependencies", "optionalDependencies"):
                    block = data.get(key)
                    if isinstance(block, dict):
                        deps.update(str(k).lower() for k in block.keys())
                if isinstance(data.get("scripts"), dict):
                    scripts = sorted(str(k) for k in data["scripts"].keys())
        except (OSError, json.JSONDecodeError):
            pass

    for req_name in ("requirements.txt", "requirements-dev.txt"):
        req_path = root / req_name
        if req_path.is_file():
            manifests_parsed.append(req_name)
            try:
                for line in req_path.read_text(encoding="utf-8", errors="replace").splitlines():
                    stripped = line.strip()
                    if not stripped or stripped.startswith(("#", "-")):
                        continue
                    pkg = re.split(r"[=<>!~\[;\s]", stripped, maxsplit=1)[0].strip().lower()
                    if pkg:
                        deps.add(pkg)
            except OSError:
                pass

    pyproject_path = root / "pyproject.toml"
    if pyproject_path.is_file():
        manifests_parsed.append("pyproject.toml")
        try:
            text = pyproject_path.read_text(encoding="utf-8", errors="replace").lower()
            for token in re.findall(r"""['"]([a-z0-9][a-z0-9._-]{1,60})(?:[=<>!~\[\s;'"])""", text):
                deps.add(token)
        except OSError:
            pass

    go_mod = root / "go.mod"
    if go_mod.is_file():
        manifests_parsed.append("go.mod")
        try:
            for line in go_mod.read_text(encoding="utf-8", errors="replace").splitlines():
                stripped = line.strip()
                if stripped and not stripped.startswith(("//", "module", "go ", "require", ")", "replace")):
                    deps.add(stripped.split()[0].lower())
        except OSError:
            pass

    cargo_toml = root / "Cargo.toml"
    if cargo_toml.is_file():
        manifests_parsed.append("Cargo.toml")
        try:
            for match in re.finditer(r"^\s*([A-Za-z0-9_-]+)\s*=", cargo_toml.read_text(encoding="utf-8", errors="replace"), re.MULTILINE):
                deps.add(match.group(1).lower())
        except OSError:
            pass

    matched_domains: dict[str, list[str]] = {}
    for domain, markers in DOMAIN_DEP_MARKERS.items():
        hits: list[str] = []
        for marker in markers:
            marker_l = marker.lower()
            if marker_l.endswith("/"):
                if any(d.startswith(marker_l) for d in deps):
                    hits.append(marker)
            elif marker_l in deps or any(d.endswith("/" + marker_l) for d in deps):
                hits.append(marker)
        if hits:
            matched_domains[domain] = sorted(set(hits))

    return {
        "manifests_parsed": manifests_parsed,
        "total_unique_deps_detected": len(deps),
        "npm_scripts": scripts,
        "domain_dep_matches": matched_domains,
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

    _, log_authors, _ = run_cmd(["git", "log", "-n", "200", "--format=%an"], cwd=root)
    author_lines = [a.strip() for a in log_authors.splitlines() if a.strip()]
    distinct_authors = len(set(author_lines))

    _, tracked_out, _ = run_cmd(["git", "ls-files"], cwd=root)
    tracked_env_files = [
        line
        for line in tracked_out.splitlines()
        if (Path(line).name == ".env" or Path(line).name.startswith(".env."))
        and not Path(line).name.endswith((".example", ".sample", ".template", ".dist"))
    ]

    return {
        "is_git_repo": True,
        "repo_root_matches_target": Path(top).resolve() == root.resolve(),
        "branch": branch or "(detached)",
        "dirty_file_count": len(dirty_lines),
        "recent_commits_sampled": len(author_lines),
        "distinct_authors_in_sample": distinct_authors,
        "tracked_env_files": tracked_env_files[:20],
        "remotes": remotes,
    }


def scan_workspace(root: Path, max_files: int, large_file_lines: int) -> dict[str, Any]:
    lang_counts: Counter[str] = Counter()
    manifests: list[str] = []
    lockfiles: list[str] = []
    env_files: list[str] = []
    env_templates: list[str] = []
    ci_files: list[str] = []
    infra_files: list[str] = []
    doc_files: list[str] = []
    schema_or_migration_files: list[str] = []
    webhook_or_billing_files: list[str] = []
    auth_files: list[str] = []
    test_file_count = 0
    total_files_scanned = 0
    truncated = False

    oversized_files: list[dict[str, Any]] = []
    suspected_secrets: list[dict[str, Any]] = []
    pattern_hints: dict[str, list[dict[str, Any]]] = {
        "cors_wildcard": [],
        "dangerous_html": [],
        "eval_or_shell_exec": [],
        "raw_sql_interpolation": [],
        "float_money_schema": [],
    }
    todo_count = 0
    monorepo_candidates: list[str] = []

    for sub in ("apps", "packages", "services", "sites", "workers"):
        sub_dir = root / sub
        if sub_dir.is_dir():
            for child in sorted(sub_dir.iterdir()):
                if child.is_dir() and any((child / m).is_file() for m in ("package.json", "pyproject.toml", "go.mod", "Cargo.toml", "wrangler.jsonc", "wrangler.toml")):
                    monorepo_candidates.append(str(child.relative_to(root)))

    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in IGNORE_DIRS)
        rel_dir = Path(dirpath).relative_to(root)

        for fname in sorted(filenames):
            if total_files_scanned >= max_files:
                truncated = True
                break
            total_files_scanned += 1
            path = Path(dirpath) / fname
            rel = str((rel_dir / fname) if str(rel_dir) != "." else Path(fname))
            lower_rel = rel.lower()
            lower_name = fname.lower()
            suffix = path.suffix.lower()

            if fname in MANIFEST_NAMES and len(Path(rel).parts) <= 3:
                manifests.append(rel)
            if fname in LOCKFILE_NAMES and len(Path(rel).parts) <= 3:
                lockfiles.append(rel)

            if fname == ".env" or fname.startswith(".env."):
                if fname.endswith((".example", ".sample", ".template", ".dist")):
                    env_templates.append(rel)
                else:
                    env_files.append(rel)

            if lower_rel.startswith((".github/workflows/", ".gitlab-ci", ".circleci/")) or lower_name in {
                ".gitlab-ci.yml",
                "dependabot.yml",
                "renovate.json",
                ".github/dependabot.yml",
            }:
                ci_files.append(rel)
            if lower_rel in {".github/dependabot.yml", ".github/codeowners", "codeowners"}:
                ci_files.append(rel)

            if (
                lower_name.startswith(("dockerfile", "docker-compose", "compose.", "wrangler."))
                or lower_name in {"vercel.json", "fly.toml", "render.yaml", "netlify.toml", "_headers", "nginx.conf", "caddyfile", "terraform.tf", "main.tf", "pulumi.yaml"}
                or suffix == ".tf"
            ):
                infra_files.append(rel)

            if lower_name.startswith(("readme", "changelog", "security")) or "runbook" in lower_rel or "/adr/" in lower_rel or "privacy" in lower_name or "terms" in lower_name:
                doc_files.append(rel)

            if any(tok in lower_rel for tok in ("migration", "migrations", "schema.prisma", "schema.sql", "schema.ts", "drizzle", "alembic", "models.py")):
                schema_or_migration_files.append(rel)
            if any(tok in lower_rel for tok in ("webhook", "stripe", "billing", "payment", "checkout", "subscription", "invoice")):
                webhook_or_billing_files.append(rel)
            if any(tok in lower_rel for tok in ("auth", "login", "session", "oauth", "saml", "scim", "rbac", "permission", "middleware")):
                auth_files.append(rel)

            if suffix in SOURCE_EXTS:
                lang_counts[SOURCE_EXTS[suffix]] += 1
            if is_test_file(rel):
                test_file_count += 1

            if suffix not in TEXT_SCAN_EXTS and fname != ".env" and not fname.startswith(".env."):
                continue
            if is_generated_file(rel):
                continue

            try:
                size = path.stat().st_size
                if size > 512 * 1024:
                    continue
                text = path.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue

            lines = text.splitlines()
            line_count = len(lines)

            if suffix in SOURCE_EXTS and line_count >= large_file_lines:
                oversized_files.append({"file": rel, "lines": line_count})

            if suffix in SOURCE_EXTS:
                todo_count += len(TODO_RE.findall(text))

            # Secret scanning (skip env templates; NEVER include raw matched secret value)
            is_env_template = fname.endswith((".example", ".sample", ".template", ".dist"))
            if not is_env_template and len(suspected_secrets) < 30:
                for lineno, line in enumerate(lines, start=1):
                    if len(suspected_secrets) >= 30:
                        break
                    for rule_name, regex in SECRET_RULES:
                        match = regex.search(line)
                        if not match:
                            continue
                        candidate = match.group(1) if match.lastindex else match.group(0)
                        if rule_name == "generic_assigned_secret" and PLACEHOLDER_RE.search(candidate):
                            continue
                        suspected_secrets.append({"file": rel, "line": lineno, "rule": rule_name})
                        break

            # Lightweight code-pattern hints (skip test files for noisy patterns)
            if suffix in SOURCE_EXTS and not is_test_file(rel):
                for lineno, line in enumerate(lines, start=1):
                    for hint_key, regex in PATTERN_RULES:
                        if len(pattern_hints[hint_key]) < 15 and regex.search(line):
                            pattern_hints[hint_key].append({"file": rel, "line": lineno})
                    if (
                        len(pattern_hints["float_money_schema"]) < 15
                        and (suffix in {".sql", ".prisma"} or "schema" in lower_rel or "migration" in lower_rel or "model" in lower_rel)
                        and FLOAT_MONEY_RE.search(line)
                    ):
                        pattern_hints["float_money_schema"].append({"file": rel, "line": lineno})

        if truncated:
            break

    gitignore_path = root / ".gitignore"
    gitignore_text = gitignore_path.read_text(encoding="utf-8", errors="ignore") if gitignore_path.is_file() else ""
    unignored_env = [
        ef for ef in env_files if ".env" not in gitignore_text and ef not in gitignore_text and Path(ef).name not in gitignore_text
    ]

    oversized_files.sort(key=lambda item: item["lines"], reverse=True)

    hygiene_gaps: list[str] = []
    if not any(Path(d).name.lower().startswith("readme") for d in doc_files):
        hygiene_gaps.append("missing_readme")
    if not gitignore_path.is_file():
        hygiene_gaps.append("missing_gitignore")
    if env_files and not env_templates:
        hygiene_gaps.append("env_present_without_env_example")
    if "package.json" in manifests and not lockfiles:
        hygiene_gaps.append("package_json_without_lockfile")
    if not ci_files:
        hygiene_gaps.append("no_ci_workflow_detected")
    if test_file_count == 0:
        hygiene_gaps.append("no_test_files_detected")
    if not any("security" in Path(d).name.lower() for d in doc_files):
        hygiene_gaps.append("no_security_md_detected")

    return {
        "total_files_scanned": total_files_scanned,
        "truncated": truncated,
        "languages_by_file_count": dict(lang_counts.most_common(12)),
        "manifests": sorted(set(manifests))[:20],
        "lockfiles": sorted(set(lockfiles))[:10],
        "monorepo_candidates": monorepo_candidates[:20],
        "test_file_count": test_file_count,
        "key_paths": {
            "ci_and_governance": sorted(set(ci_files))[:20],
            "infra_and_deploy": sorted(set(infra_files))[:25],
            "docs_and_legal": sorted(set(doc_files))[:25],
            "schema_and_migrations": sorted(set(schema_or_migration_files))[:25],
            "auth_and_middleware": sorted(set(auth_files))[:25],
            "billing_and_webhooks": sorted(set(webhook_or_billing_files))[:25],
            "env_files": sorted(set(env_files))[:15],
            "env_templates": sorted(set(env_templates))[:15],
        },
        "risk_hints": {
            "note": "All risk_hints are static pointers only; open and verify each file before reporting.",
            "suspected_secret_lines": suspected_secrets,
            "unignored_env_files": unignored_env,
            "oversized_source_files": oversized_files[:20],
            "code_pattern_hints": {k: v for k, v in pattern_hints.items() if v},
            "todo_fixme_count": todo_count,
            "hygiene_gaps": hygiene_gaps,
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="只读扫描项目技术栈、清单适用域线索与高危代码指针（不修改任何文件，不输出明文密钥）"
    )
    parser.add_argument("project_dir", nargs="?", default=".", help="目标项目目录，默认当前目录")
    parser.add_argument("--pretty", action="store_true", help="格式化输出 JSON")
    parser.add_argument("--max-files", type=int, default=5000, help="最多扫描文件数，默认 5000")
    parser.add_argument("--large-file-lines", type=int, default=800, help="超大源文件行数阈值，默认 800")
    args = parser.parse_args(argv)

    root = Path(args.project_dir).expanduser().resolve()
    if not root.is_dir():
        print(json.dumps({"error": f"目录不存在：{root}"}, ensure_ascii=False), file=sys.stderr)
        return 2

    report = {
        "target_name": root.name,
        "dependencies": collect_dependencies(root),
        "git": inspect_git(root),
        "scan": scan_workspace(root, max_files=max(1, args.max_files), large_file_lines=max(100, args.large_file_lines)),
    }
    print(json.dumps(report, ensure_ascii=False, indent=2 if args.pretty else None))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
