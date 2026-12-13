#!/usr/bin/env python3
"""External read-only smoke verification and monitoring probe for Cloudflare sites."""

from __future__ import annotations

import argparse
import gzip
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Callable


DEFAULT_UA = "ShipSmokeCheck/1.0"
# 不跑 JS 的抓取器看到这些文字，说明正文要靠脚本渲染（大小写不敏感）
PLACEHOLDER_TEXTS = (
    "javascript required",
    "enable javascript",
    "需要启用 javascript",
    "正在加载",
    "loading...",
    "pending",
)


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


def sitemap_locs(url: str, headers: dict[str, str], timeout: int, depth: int = 0) -> list[str]:
    status, body, _ = http_request(url, headers=headers, timeout=timeout)
    if status != 200:
        raise AssertionError(f"sitemap {url} 返回 HTTP {status}")
    text = body.decode("utf-8", "replace")
    locs = [html.unescape(loc.strip()) for loc in re.findall(r"<loc>(.*?)</loc>", text, re.S)]
    if "<sitemapindex" in text and depth == 0:
        return [page for child in locs for page in sitemap_locs(child, headers, timeout, depth + 1)]
    return locs


class Page(HTMLParser):
    """按启用脚本的方式解析原始 HTML，但不执行脚本。"""

    # title 不论在不在 head 里都不算正文（省略 <head> 时也一样）。
    excluded = {"head", "title", "script", "style", "template", "noscript"}
    head_tags = {"title", "meta", "link", "style", "script", "base", "noscript", "template"}
    void = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}
    # 隐式闭合按 HTML 标准：开始标签 → (要关闭的最近祖先, 向上查找时遇到就停的元素)。
    _special = set("address applet area article aside base basefont bgsound blockquote body br button caption center col "
                   "colgroup dd details dir div dl dt embed fieldset figcaption figure footer form frame frameset h1 h2 h3 "
                   "h4 h5 h6 head header hgroup hr html iframe img input keygen li link listing main marquee menu meta nav "
                   "noembed noframes noscript object ol p param plaintext pre script search section select source style "
                   "summary table tbody td template textarea tfoot th thead title tr track ul wbr xmp".split())
    _list_stop = _special - {"address", "div", "p"}
    _button_scope = {"applet", "caption", "html", "table", "td", "th", "marquee", "object", "template", "button"}
    _blocks = ("address article aside blockquote details div dl fieldset figcaption figure footer form h1 h2 h3 h4 h5 h6 "
               "header hgroup hr main menu nav ol p pre section table ul").split()
    implied = dict.fromkeys(_blocks, ({"p"}, _button_scope))
    implied.update({
        "li": ({"li"}, _list_stop),
        "dt": ({"dt", "dd"}, _list_stop), "dd": ({"dt", "dd"}, _list_stop),
        "tr": ({"tr", "td", "th"}, {"html", "table", "template", "tbody", "thead", "tfoot"}),
        "td": ({"td", "th"}, {"html", "table", "template", "tr"}), "th": ({"td", "th"}, {"html", "table", "template", "tr"}),
        "option": ({"option"}, None), "optgroup": ({"option", "optgroup"}, None),  # None：只看栈顶
    })

    def __init__(self, source: str):
        super().__init__()
        self.parts = []
        self.hrefs = set()
        self.stack = []
        self.skip_depth = 0
        self.has_h1 = False
        self.feed(source)
        self.close()
        self.text = " ".join(" ".join(self.parts).split())

    def handle_starttag(self, tag, attrs):
        if self.stack and self.stack[-1] == "head" and tag not in self.head_tags:
            self.handle_endtag("head")
        # 连续省略结束标签时（<li><p>甲<li>），要关的元素不一定在栈顶：向上找到它再关，直到没有可关的。
        targets, stop = self.implied.get(tag, ((), ()))
        while targets:
            for el in reversed(self.stack):
                if el in targets:
                    self.handle_endtag(el)
                    break
                if stop is None or el in stop:
                    targets = ()
                    break
            else:
                targets = ()
        attrs = dict(attrs)
        if tag not in self.void:
            self.stack.append(tag)
            if not self.skip_depth and (tag in self.excluded or "hidden" in attrs):
                self.skip_depth = len(self.stack)
        if self.skip_depth:
            return
        if tag == "a" and (href := attrs.get("href")):
            self.hrefs.add(href)

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i] == tag:
                del self.stack[i:]
                if self.skip_depth > i:
                    self.skip_depth = 0
                break

    def handle_data(self, data):
        if not data.strip():
            return
        if self.stack and self.stack[-1] == "head":
            self.handle_endtag("head")
        if not self.skip_depth:
            self.parts.append(data)
            if "h1" in self.stack:
                self.has_h1 = True


def readable_without_js(body: bytes, *, seen: dict[str, str] | None = None, url: str = "") -> str:
    """返回问题描述；正文在原始 HTML 里可读且不重复时返回空串。"""
    page = Page(body.decode("utf-8", "replace"))
    issues = []
    if not page.has_h1:
        issues.append("原始 HTML 没有非空 <h1>")
    visible = page.text.lower()
    hits = [p for p in PLACEHOLDER_TEXTS if p in visible]
    if hits:
        issues.append(f"原始 HTML 含占位文字：{', '.join(hits)}")
    if seen is not None:
        first = seen.setdefault(page.text, url)
        if first != url:
            issues.append(f"与 {first} 正文相同")
    return "；".join(issues)


def check_local_pages(root: str) -> None:
    seen = {}
    for path in sorted(Path(root).rglob("*.html")):
        issue = readable_without_js(path.read_bytes(), seen=seen, url=str(path))
        if issue:
            raise SystemExit(f"{path}：{issue}")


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
        # /path::必须有的文本::!不能有的文本，可写多段
        path, *needles = spec.split("::")
        full_url = base_url + (path if path.startswith("/") else "/" + path)

        def make_path_check(url: str, needles: list[str], require_headers: bool) -> Callable[[], str]:
            def _check() -> str:
                status, body, headers = http_request(url, headers=ua_headers, timeout=args.timeout)
                if status != 200:
                    raise AssertionError(f"期望 HTTP 200，实际 {status}")
                if not body.strip():
                    raise AssertionError("响应正文为空")
                for needle in needles:
                    if needle.startswith("!"):
                        if needle[1:].encode("utf-8") in body:
                            raise AssertionError(f"响应正文中不应出现：{needle[1:]}")
                    elif needle and needle.encode("utf-8") not in body:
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

        checks.append((f"path:{path}", make_path_check(full_url, needles, args.require_security_headers)))

    if args.sitemap:
        sm_path = args.sitemap if args.sitemap.startswith("/") else "/" + args.sitemap

        def check_sitemap() -> str:
            locs = sitemap_locs(base_url + sm_path, ua_headers, args.timeout)
            if not locs:
                raise AssertionError("sitemap 没有 <loc> 网址")
            sample = locs
            if args.sitemap_limit and len(locs) > args.sitemap_limit:
                step = len(locs) / args.sitemap_limit
                sample = [locs[int(i * step)] for i in range(args.sitemap_limit)]
            problems = []
            seen = {}
            for loc in sample:
                loc_parts = urllib.parse.urlsplit(loc)
                if (loc_parts.scheme, loc_parts.netloc) != (parsed.scheme, parsed.netloc):
                    problems.append(f"{loc}：不在主域 {parsed.scheme}://{parsed.netloc}")
                    continue
                status, body, _ = http_request(loc, headers=ua_headers, timeout=args.timeout)
                issue = f"HTTP {status}" if status != 200 else readable_without_js(body, seen=seen, url=loc)
                if issue:
                    problems.append(f"{loc}：{issue}")
            if problems:
                shown = "；".join(problems[:10]) + (f"；另有 {len(problems) - 10} 个" if len(problems) > 10 else "")
                raise AssertionError(f"{len(problems)}/{len(sample)} 个网址不合格：{shown}")
            return f"{len(sample)}/{len(locs)} 个网址返回 200，原始 HTML 有正文且互不重复"

        checks.append((f"sitemap:{sm_path}", check_sitemap))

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
    parser.add_argument("--path", action="append", help="待测路径，可重复；/path::期望文本 断言正文包含，/path::!文本 断言不包含，可连写多段")
    parser.add_argument("--sitemap", nargs="?", const="/sitemap.xml", help="抓 sitemap（默认 /sitemap.xml，支持一层索引）里的网址：都在主域、返回 200、原始 HTML 有非空 <h1>、无占位文字且正文不重复")
    parser.add_argument("--sitemap-limit", type=int, default=0, help="网址很多时均匀抽查的个数，0 为全部")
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
