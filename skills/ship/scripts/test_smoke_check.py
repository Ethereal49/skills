#!/usr/bin/env python3
"""smoke_check 的离线测试：本机起一个静态服务器，验证正文可读检查与 sitemap 抽查。"""

from __future__ import annotations

import contextlib
import functools
import http.server
import io
import json
import pathlib
import tempfile
import threading
import unittest

import smoke_check

GOOD = "<html><body><h1>未来创造人才签证</h1><p>停留期限 最长 2 年</p></body></html>"
SHELL = '<html><body><h1 class="pending"></h1><div id="app">正在加载…</div><noscript>需要启用 JavaScript</noscript></body></html>'


class SmokeCheckTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.dir = tempfile.TemporaryDirectory()
        root = pathlib.Path(cls.dir.name)
        (root / "good.html").write_text(GOOD, encoding="utf-8")
        (root / "shell.html").write_text(SHELL, encoding="utf-8")
        handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=cls.dir.name)
        handler.log_message = lambda *a: None
        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.server.server_address[1]}"
        pages = "".join(f"<url><loc>{cls.base}/{p}</loc></url>" for p in ("good.html", "shell.html", "gone.html"))
        pages += "<url><loc>https://other.example/x</loc></url>"
        (root / "pages.xml").write_text(f"<urlset>{pages}</urlset>", encoding="utf-8")
        (root / "sitemap.xml").write_text(f"<sitemapindex><sitemap><loc>{cls.base}/pages.xml</loc></sitemap></sitemapindex>", encoding="utf-8")

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.dir.cleanup()

    def run_checks(self, *extra: str) -> dict[str, dict]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            smoke_check.main(["--base-url", self.base, "--allow-http", "--format", "json", *extra])
        return {c["name"]: c for c in json.loads(out.getvalue())["checks"]}

    def test_path_include_and_exclude(self) -> None:
        checks = self.run_checks("--path", "/good.html::停留期限::!正在加载", "--path", "/shell.html::!正在加载")
        self.assertTrue(checks["path:/good.html"]["ok"])
        self.assertFalse(checks["path:/shell.html"]["ok"])
        self.assertIn("不应出现", checks["path:/shell.html"]["detail"])

    def test_sitemap_flags_every_bad_url(self) -> None:
        detail = self.run_checks("--path", "/good.html", "--sitemap")["sitemap:/sitemap.xml"]
        self.assertFalse(detail["ok"])
        self.assertIn("3/4", detail["detail"])
        self.assertIn("shell.html：原始 HTML 没有非空 <h1>", detail["detail"])
        self.assertIn("gone.html：HTTP 404", detail["detail"])
        self.assertIn("不在主域", detail["detail"])
        self.assertNotIn("good.html：", detail["detail"])

    def test_placeholder_text_is_caught_even_with_h1(self) -> None:
        body = "<h1>标题</h1><p>需要启用 JavaScript 才能查看</p><div class=\"pending\"></div>"
        self.assertIn("需要启用 javascript", smoke_check.readable_without_js(body.encode()))
        self.assertEqual(smoke_check.readable_without_js(GOOD.encode()), "")


if __name__ == "__main__":
    unittest.main()
