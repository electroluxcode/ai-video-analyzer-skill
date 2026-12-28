"""Local project links, with an isolated workspace and a random loopback port."""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, quote, urlsplit

from aiohttp.test_utils import AioHTTPTestCase

try:
    from playwright.async_api import async_playwright
except ImportError:
    async_playwright = None

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL / "scripts"))
import preview
from build_demo import demo_script


class PreviewTests(AioHTTPTestCase):
    async def get_application(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "workspace"
        self.ws = self.root / "样片 #1 & 2+3%"
        self.report = self.ws / "report"
        self.report.mkdir(parents=True)
        self.video = "示例 #1+2.mp4"
        shutil.copyfile(SKILL / "tests/fixtures/sample.mp4", self.ws / self.video)
        meta = dict(title="测试项目", video=self.video, audio=None, duration=3)
        (self.ws / "project.json").write_text(json.dumps(meta), encoding="utf8")
        (self.report / "minutes.json").write_text('{"overview":"第一版"}', encoding="utf8")
        return preview.create_app(self.root)

    async def test_demo_bundle_matches_project_and_media_are_available(self):
        script = SKILL / "web-ui/js/demo-data.js"
        self.assertEqual(script.read_text(encoding="utf-8"), demo_script(),
                         "Run python scripts/build_demo.py after updating examples/demo")
        for path in preview.manifest(SKILL / "examples/demo")["files"]:
            response = await self.client.head("/examples/demo/" + path)
            self.assertEqual(response.status, 200, path)
            self.assertEqual(response.content_length, (SKILL / "examples/demo" / path).stat().st_size)

    def test_cli_link_uses_only_directory_id(self):
        with patch.object(preview, "ROOT", self.root), patch.object(preview, "running", return_value=True):
            url = preview.preview_url(self.ws)
            self.assertEqual(url, preview.preview_url(self.ws / "project.json"))
            self.assertTrue(url.endswith("/web-ui/index.html?project=" + quote(self.ws.name)))
            with self.assertRaises(SystemExit):
                preview.preview_url(self.root.parent)
        self.assertFalse((self.ws / "index.html").exists())

    async def test_project_assets_and_seeking(self):
        params = {"project": self.ws.name}
        response = await self.client.get("/api/project", params=params)
        data = await response.json()
        self.assertEqual(data["reports"]["project.json"]["title"], "测试项目")
        self.assertEqual(list(data["files"]), [self.video])
        response = await self.client.get("/api/asset", params=dict(params, path=self.video),
                                         headers={"Range": "bytes=10-15"})
        self.assertEqual(response.status, 206)
        self.assertEqual(await response.read(), (self.ws / self.video).read_bytes()[10:16])

    async def test_registered_directories_with_same_name_do_not_collide(self):
        with patch.object(preview, "ROOT", self.root), patch.object(preview, "running", return_value=True):
            keys = set()
            for name in ("甲", "乙"):
                folder = self.root.parent / name / self.ws.name
                shutil.copytree(self.ws, folder)
                (folder / "report/minutes.json").write_text(json.dumps({"overview": name}))
                link = preview.preview_url(folder)
                self.assertEqual(link, preview.preview_url(folder / "project.json"))
                key = parse_qs(urlsplit(link).query)["project"][0]
                self.assertNotIn(str(folder), key)
                keys.add(key)
                response = await self.client.get("/api/project", params={"project": key})
                data = await response.json()
                self.assertEqual(data["name"], folder.name)
                self.assertEqual(data["reports"]["report/minutes.json"]["overview"], name)
                response = await self.client.get("/api/asset", params={"project": key, "path": self.video},
                                                 headers={"Range": "bytes=0-5"})
                self.assertEqual(response.status, 206)
                self.assertEqual(await response.read(), (folder / self.video).read_bytes()[:6])
            self.assertEqual(len(keys), 2)
            for key in [str(folder), "external:" + "0" * 64, "external:../workspace"]:
                response = await self.client.get("/api/project", params={"project": key})
                self.assertEqual(response.status, 404)

    async def test_no_unrelated_files_or_directories(self):
        (self.ws / "extra.mp4").write_bytes(b"ignored")
        for name in ["extra.mp4", "project.json", "report/frames/../minutes.json", "../other.mp4", "index.html"]:
            response = await self.client.get("/api/asset", params={"project": self.ws.name, "path": name})
            self.assertEqual(response.status, 404)
        for key in ["..", "missing", str(self.ws), "x/../" + self.ws.name]:
            response = await self.client.get("/api/project", params={"project": key})
            self.assertEqual(response.status, 404)
        self.assertEqual((await self.client.get("/api/status", headers={"Host": "other.invalid"})).status, 403)
        self.assertEqual((await self.client.post("/api/stop")).status, 403)
        self.assertEqual((await self.client.get("/workspace/")).status, 404)

    @unittest.skipUnless(async_playwright, "需要 Playwright 和 Chromium")
    async def test_direct_open_refresh_and_fallback(self):
        async with async_playwright() as pw:
            if not Path(pw.chromium.executable_path).is_file():
                self.skipTest("需要 Playwright Chromium")
            browser = await pw.chromium.launch()
            page = await browser.new_page()
            page.set_default_timeout(5000)
            errors = []
            page.on("pageerror", lambda exc: errors.append(str(exc)))
            base = str(self.server.make_url("/web-ui/index.html")) + "?project="
            await page.goto(base + quote(self.ws.name))
            await page.wait_for_selector(".guide")
            self.assertIn("第一版", await page.inner_text(".guide"))
            await page.wait_for_function("document.querySelector('.pcard video').duration === 3")
            (self.report / "minutes.json").write_text('{"overview":"第二版"}', encoding="utf8")
            await page.reload()
            await page.wait_for_selector(".guide")
            self.assertIn("第二版", await page.inner_text(".guide"))
            other = self.root / "other"
            shutil.copytree(self.ws, other)
            (other / "report/minutes.json").write_text('{"overview":"打开另一个文件夹"}', encoding="utf8")
            await page.set_input_files("#dir", other)
            await page.wait_for_function("document.querySelector('.guide')?.innerText.includes('打开另一个文件夹')")
            self.assertNotIn("project=", page.url)
            await page.click("#logoBtn")
            await page.locator(".wsitem").filter(has_text=self.ws.name).click()
            self.assertIn("第二版", await page.inner_text(".guide"))
            self.assertEqual(parse_qs(urlsplit(page.url).query)["project"], [self.ws.name])
            await page.goto(base + "missing")
            await page.get_by_text("无法打开链接中的项目").wait_for()
            await page.set_input_files("#dir", self.ws)
            await page.wait_for_selector(".guide")
            self.assertIn("第二版", await page.inner_text(".guide"))
            await browser.close()
            self.assertFalse(errors)
