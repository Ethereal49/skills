#!/usr/bin/env python3
"""External read-only smoke verification and monitoring probe for Cloudflare sites."""

from __future__ import annotations

import argparse
import gzip
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable


DEFAULT_UA = "ShipSmokeCheck/1.0"


class NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def http_request(
    url: str,
    *,
    method: str = "GET",
    body: bytes | None = None,
    headers: dict[str, str] | None = None,
    timeout: int = 20,
    follow_redirects: bool = True,
) -> tuple[int, bytes, dict[str, str]]:
    req_headers = {"User-Agent": DEFAULT_UA, "Accept-Encoding": "gzip"}
    if headers:
        req_headers.update(headers)
    if body is not None and "Content-Type" not in req_headers:
        req_headers["Content-Type"] = "application/json"

    request = urllib.request.Request(url, data=body, headers=req_headers, method=method)
    opener = urllib.request.build_opener() if follow_redirects else urllib.request.build_opener(NoRedirectHandler())
    try:
        response = opener.open(request, timeout=timeout)
    except urllib.error.HTTPError as error:
        response = error

    with response:
        raw = response.read()
        resp_headers = {k.lower(): v for k, v in response.headers.items()}
        if resp_headers.get("content-encoding", "").lower() == "gzip" and raw:
            raw = gzip.decompress(raw)
        return response.status, raw, resp_headers


def normalize_base_url(base_url: str, allow_http: bool) -> str:
    parsed = urllib.parse.urlsplit(base_url.strip())
    allowed_schemes = {"https", "http"} if allow_http else {"https"}
    if parsed.scheme not in allowed_schemes or not parsed.netloc:
        raise ValueError(f"无效的 base-url：{base_url}（必须使用 {'http/https' if allow_http else 'https'}）")
    return f"{parsed.scheme}://{parsed.netloc}{parsed.path.rstrip('/')}"


def lookup_json_path(payload: Any, dotted_path: str) -> tuple[bool, Any]:
    current = payload
    for key in dotted_path.split("."):
        if isinstance(current, dict) and key in current:
            current = current[key]
        else:
            return False, None
    return True, current


def build_checks(args: argparse.Namespace, base_url: str) -> list[tuple[str, Callable[[], str]]]:
    parsed = urllib.parse.urlsplit(base_url)
    ua_headers = {"User-Agent": args.user_agent}
    checks: list[tuple[str, Callable[[], str]]] = []

    if args.check_www:
        host = parsed.hostname or ""
        www_host = host if host.startswith("www.") else f"www.{host}"
        port = f":{parsed.port}" if parsed.port else ""
        www_url = f"{parsed.scheme}://{www_host}{port}/"

        def check_www() -> str:
            status, _, headers = http_request(www_url, headers=ua_headers, timeout=args.timeout, follow_redirects=False)
            location = headers.get("location", "")
            if status not in (301, 302, 307, 308):
                raise AssertionError(f"期望重定向状态码，实际 HTTP {status}")
            target = urllib.parse.urlsplit(urllib.parse.urljoin(www_url, location))
            if target.hostname != parsed.hostname or target.scheme != parsed.scheme:
                raise AssertionError(f"跳转目标不匹配：{location}")
            return f"HTTP {status} -> {location}"

        checks.append(("www-redirect", check_www))

    paths = args.path or ["/"]
    for spec in paths:
        if "::" in spec:
            path, expected_text = spec.split("::", 1)
        else:
            path, expected_text = spec, ""
        full_url = base_url + (path if path.startswith("/") else "/" + path)

        def make_path_check(url: str, needle: str, require_headers: bool) -> Callable[[], str]:
            def _check() -> str:
                status, body, headers = http_request(url, headers=ua_headers, timeout=args.timeout)
                if status != 200:
                    raise AssertionError(f"期望 HTTP 200，实际 {status}")
                if not body.strip():
                    raise AssertionError("响应正文为空")
                if needle and needle.encode("utf-8") not in body:
                    raise AssertionError(f"响应正文中未找到预期文本：{needle}")
                if require_headers:
                    missing = [
                        header for header in ("strict-transport-security", "x-content-type-options")
                        if header not in headers
                    ]
                    if missing:
                        raise AssertionError(f"缺少安全响应头：{', '.join(missing)}")
                return f"HTTP 200 ({len(body)} bytes)"

            return _check

        checks.append((f"path:{path}", make_path_check(full_url, expected_text, args.require_security_headers)))

    if args.not_found_path:
        nf_path = args.not_found_path if args.not_found_path.startswith("/") else "/" + args.not_found_path
        nf_url = base_url + nf_path

        def check_not_found() -> str:
            status, body, _ = http_request(nf_url, headers=ua_headers, timeout=args.timeout)
            if status != 404:
                raise AssertionError(f"不存在路径应返回 HTTP 404，实际 {status}")
            if not body.strip():
                raise AssertionError("404 响应正文为空白")
            return f"HTTP 404 ({len(body)} bytes)"

        checks.append((f"not-found:{nf_path}", check_not_found))

    for spec in args.json_check or []:
        if "::" in spec:
            path, assertion = spec.split("::", 1)
        else:
            path, assertion = spec, ""
        full_url = base_url + (path if path.startswith("/") else "/" + path)

        def make_json_check(url: str, expr: str) -> Callable[[], str]:
            def _check() -> str:
                status, body, _ = http_request(url, headers=ua_headers, timeout=args.timeout)
                if status != 200:
                    raise AssertionError(f"期望 HTTP 200，实际 {status}")
                payload = json.loads(body.decode("utf-8"))
                if expr:
                    if "=" in expr:
                        key_path, expected_val = expr.split("=", 1)
                        exists, actual = lookup_json_path(payload, key_path)
                        if not exists or str(actual) != expected_val:
                            raise AssertionError(f"JSON 键 {key_path} 期望 {expected_val!r}，实际 {actual!r}")
                    else:
                        exists, actual = lookup_json_path(payload, expr)
                        if not exists or actual in (None, "", [], {}):
                            raise AssertionError(f"JSON 缺少非空键：{expr}")
                return "HTTP 200 JSON ok"

            return _check

        checks.append((f"json:{path}", make_json_check(full_url, assertion)))

    if args.mcp_path:
        mcp_path = args.mcp_path if args.mcp_path.startswith("/") else "/" + args.mcp_path
        mcp_url = base_url + mcp_path

        def check_mcp() -> str:
            get_status, _, _ = http_request(mcp_url, method="GET", headers=ua_headers, timeout=args.timeout)
            if get_status != 405:
                raise AssertionError(f"MCP GET 期望 405，实际 {get_status}")
            req_body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}).encode("utf-8")
            status, body, _ = http_request(mcp_url, method="POST", body=req_body, headers=ua_headers, timeout=args.timeout)
            if status != 200:
                raise AssertionError(f"MCP POST tools/list 期望 200，实际 {status}")
            payload = json.loads(body.decode("utf-8"))
            tools = payload.get("result", {}).get("tools")
            if not isinstance(tools, list) or not tools:
                raise AssertionError("MCP tools/list 未返回有效工具列表")
            return f"POST 200 ({len(tools)} tools), GET 405"

        checks.append((f"mcp:{mcp_path}", check_mcp))

    return checks


def execute_checks(checks: list[tuple[str, Callable[[], str]]], retry_delay: int) -> list[dict[str, Any]]:
    results: dict[str, dict[str, Any]] = {}
    failed_checks: list[tuple[str, Callable[[], str]]] = []
    for name, fn in checks:
        try:
            detail = fn()
            results[name] = {"name": name, "ok": True, "detail": detail, "retried": False}
        except Exception as error:
            results[name] = {"name": name, "ok": False, "detail": f"{type(error).__name__}: {error}", "retried": False}
            failed_checks.append((name, fn))

    if failed_checks and retry_delay > 0:
        time.sleep(retry_delay)
        for name, fn in failed_checks:
            try:
                detail = fn()
                results[name] = {"name": name, "ok": True, "detail": detail, "retried": True}
            except Exception as error:
                results[name] = {"name": name, "ok": False, "detail": f"{type(error).__name__}: {error}", "retried": True}

    return [results[name] for name, _ in checks]


def format_markdown(base_url: str, items: list[dict[str, Any]]) -> str:
    lines = [f"## Smoke Check: {base_url}", ""]
    for item in items:
        state = "PASS" if item["ok"] else "FAIL"
        retry_note = " (retried)" if item["retried"] else ""
        lines.append(f"- [{state}] `{item['name']}`{retry_note}: {item['detail']}")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Cloudflare 上线外网只读验收与巡检脚本")
    parser.add_argument("--base-url", required=True, help="目标站点主地址，例如 https://example.com")
    parser.add_argument("--allow-http", action="store_true", help="允许 http://（仅限本地测试或验证）")
    parser.add_argument("--check-www", action="store_true", help="检查 www 子域是否正确重定向到主域")
    parser.add_argument("--path", action="append", help="待测路径，可重复；可用 /path::期望文本 断言正文包含")
    parser.add_argument("--not-found-path", help="验证不存在路径返回非空 404 页")
    parser.add_argument("--json-check", action="append", help="校验 JSON 接口，格式 /api/health 或 /api/health::key=val")
    parser.add_argument("--mcp-path", help="校验 Streamable HTTP MCP 路径（GET 405 + POST tools/list）")
    parser.add_argument("--require-security-headers", action="store_true", help="校验 HSTS 与 X-Content-Type-Options")
    parser.add_argument("--retry-delay", type=int, default=0, help="有失败项时等待多少秒后复测一次（巡检推荐 120）")
    parser.add_argument("--timeout", type=int, default=20, help="单次请求超时秒数")
    parser.add_argument("--user-agent", default=DEFAULT_UA, help="自定义 User-Agent")
    parser.add_argument("--format", choices=("markdown", "json"), default="markdown", help="输出格式")
    args = parser.parse_args(argv)

    try:
        base_url = normalize_base_url(args.base_url, args.allow_http)
    except ValueError as error:
        print(str(error), file=sys.stderr)
        return 2

    checks = build_checks(args, base_url)
    items = execute_checks(checks, args.retry_delay)
    passed = all(item["ok"] for item in items)

    if args.format == "json":
        report = json.dumps({"base_url": base_url, "ok": passed, "checks": items}, ensure_ascii=False, indent=2) + "\n"
    else:
        report = format_markdown(base_url, items)

    print(report, end="")
    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary_path and args.format == "markdown":
        with open(summary_path, "a", encoding="utf-8") as handle:
            handle.write(report)

    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
