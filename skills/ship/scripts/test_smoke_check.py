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


    def test_noscript_and_hidden_text_is_not_page_text(self) -> None:
        # 开启脚本的解析器（浏览器、谷歌、多数抓取器）丢掉 noscript；提取器常丢掉 hidden。
        self.assertIn("没有非空 <h1>", smoke_check.readable_without_js("<noscript><h1>正文</h1></noscript>".encode()))
        page = smoke_check.Page('<div hidden><h1>隐藏</h1><a href="/x">甲</a></div><a href="/y">乙</a>')
        self.assertEqual((page.text, page.hrefs, page.has_h1), ("乙", {"/y"}, False))

    def test_head_and_title_are_not_page_text(self) -> None:
        for source in ("<head><title>A</title><body><h1>正文</h1>",
                       "<title>A</title><h1>正文</h1>",
                       '<head><meta charset="utf-8"><noscript><h1>隐藏</h1></noscript>'
                       '<script>"<body>"</script><main><h1>正文</h1></main>'):
            with self.subTest(source=source):
                self.assertEqual(smoke_check.Page(source).text, "正文")

    def test_implied_end_tags_close_hidden_elements(self) -> None:
        for source in ("<ul><li hidden>甲<li>乙</ul>", "<dl><dt hidden>甲<dd>乙</dl>",
                       "<table><tr hidden><td>甲<tr><td>乙</table>", "<ul><li hidden><p>甲<li>乙</ul>"):
            with self.subTest(source=source):
                self.assertEqual(smoke_check.Page(source).text, "乙")
        self.assertEqual(smoke_check.Page("<ul><li hidden><nav><li>甲</nav></ul>").text, "")

    def test_identical_page_text_fails(self) -> None:
        seen: dict[str, str] = {}
        self.assertEqual(smoke_check.readable_without_js("<h1>A &amp; B</h1>".encode(), seen=seen, url="/a"), "")
        issue = smoke_check.readable_without_js("<title>x</title><h1>A &#38; B</h1><noscript>不同</noscript>".encode(), seen=seen, url="/b")
        self.assertIn("与 /a 正文相同", issue)
        with tempfile.TemporaryDirectory() as root:
            for name in ("a.html", "b.html"):
                pathlib.Path(root, name).write_text(GOOD, encoding="utf-8")
            with self.assertRaises(SystemExit) as caught:
                smoke_check.check_local_pages(root)
            self.assertIn("正文相同", str(caught.exception))

if __name__ == "__main__":
    unittest.main()
