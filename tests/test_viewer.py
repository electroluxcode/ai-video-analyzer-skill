"""Browser regression checks. Run with Python + Playwright and its Chromium installed."""
import json
import shutil
import tempfile
import unittest
from pathlib import Path

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None

SKILL = Path(__file__).resolve().parents[1]


@unittest.skipUnless(sync_playwright, "需要 Playwright 和 Chromium")
class ViewerTests(unittest.TestCase):
    def setUp(self):
        pw = sync_playwright().start()
        self.addCleanup(pw.stop)
        if not Path(pw.chromium.executable_path).is_file():
            self.skipTest("需要 Playwright Chromium")
        browser = pw.chromium.launch()
        self.addCleanup(browser.close)
        page = self.page = browser.new_page()
        page.set_default_timeout(5000)
        page.route("https://**/*", lambda route: route.abort())
        self.errors = []
        page.on("pageerror", lambda exc: self.errors.append(str(exc)))
        page.goto((SKILL / "web-ui/index.html").as_uri())
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        tmp = self.tmp = folder.name
        for name in ("first", "second"):
            ws = Path(tmp) / name
            ws.mkdir()
            clip = ws / f"{name}.mp4"
            shutil.copyfile(SKILL / "tests/fixtures/sample.mp4", clip)
            meta = dict(title=name, video=clip.name, duration=3)
            (ws / "project.json").write_text(json.dumps(meta), encoding="utf-8")
            if name == "first":
                (ws / "report").mkdir()
                (ws / "report/minutes.json").write_text(json.dumps({"overview": "开场文字"}), encoding="utf8")

    def tearDown(self):
        self.assertEqual(self.errors, [])

    def test_folder_button_opens_new_project_and_refreshes_same_folder(self):
        page = self.page
        for name, button in [("first", "#bootOpenBtn"), ("second", "#btnOpen"), ("first", "#btnOpen")]:
            with page.expect_file_chooser() as chooser:
                page.click(button)
            chooser.value.set_files(Path(self.tmp) / name)
            page.wait_for_function("name => document.title.startsWith(name)", arg=name)
            self.assertIn(f"{name}.mp4", page.inner_text("#ltinfo"))
            self.assertEqual(page.locator(".pcard video").count(), 1)
            self.assertEqual(page.locator(".wsitem.on .t").inner_text(), name)
            if name == "second":
                self.assertNotIn("开场文字", page.inner_text("#content"))
        folder = Path(self.tmp) / "first"
        (folder / "report/minutes.json").write_text('{"overview":"已重新载入"}', encoding="utf8")
        page.set_input_files("#dir", folder)
        page.get_by_text("已重新载入", exact=True).first.wait_for(state="attached")
        self.assertIn("已重新载入", page.inner_text("#content"))
        self.assertEqual(page.locator(".wsitem").count(), 2)
        page.click("#logoBtn")
        page.locator(".wsitem").filter(has_text="second").click()
        self.assertIn("second.mp4", page.inner_text("#ltinfo"))

    def test_video_info_appears_once_across_workspace_switches(self):
        page, tmp = self.page, self.tmp
        page.set_input_files("#dir", tmp)
        page.locator("#ltinfo").wait_for()
        for name in ("first", "second", "first"):
            page.locator("#logoBtn").click()
            page.locator("#wsDrop .wsitem").filter(has_text=name).click()
            page.locator('[data-lt="md"]').click()
            self.assertEqual(page.locator("#leftcol").inner_text().count("摘要"), 1)
            self.assertIn("开场文字" if name == "first" else "未生成", page.locator("#ltmd").inner_text())
            page.locator('[data-lt="info"]').click()
            info = page.locator("#ltinfo .kv")
            self.assertEqual(info.count(), 1)
            self.assertIn(f"{name}.mp4", info.inner_text())
            self.assertEqual(page.locator("#leftcol").inner_text().count("视频信息"), 1)

    def open_first(self, **reports):
        folder = Path(self.tmp) / "first"
        for name, value in reports.items():
            (folder / f"report/{name}.json").write_text(json.dumps(value), encoding="utf8")
        self.page.set_input_files("#dir", str(folder))
        self.page.locator(".rtab.on").wait_for()

    def test_demo_quote_replays_the_captioned_line(self):
        page = self.page
        page.click("#bootDemo")
        page.wait_for_function("document.querySelector('.pcard video')?.duration === 3")
        page.click('[data-module="sub"]')
        captions = page.locator(".dlg-row .tx").all_text_contents()
        self.assertEqual(captions, ["背景在变，", "标题没动。"])
        page.click('[data-module="quotes"]')
        self.assertEqual(page.inner_text(".mm-hl-quote-col .serif"), "「" + "".join(captions) + "」")
        page.click(".mm-hl-quote-foot button")
        page.wait_for_function("""() => {
            const video = document.querySelector('.pcard video');
            return video.paused && Math.abs(video.currentTime - 2.45) < .02;
        }""")

    def test_bundled_demo_from_buttons_and_direct_path(self):
        page = self.page
        self.assertEqual(page.locator("#bootDemo").get_attribute("title"), "打开示例项目")
        page.click("#bootDemo")
        page.wait_for_function("document.querySelector('.pcard video')?.duration === 3")
        self.assertEqual(page.locator(".guide-item").count(), 3)
        self.open_first()
        page.wait_for_function("document.title.startsWith('first')")
        page.click("#btnDemo")
        page.locator(".guide-item").first.wait_for()
        self.assertEqual(page.locator(".wsitem").count(), 2)
        page.goto((SKILL / "web-ui/index.html").as_uri() + "?project=examples/demo")
        page.wait_for_function("document.querySelectorAll('.guide-thumb img').length === 3 && "
                               "Array.from(document.querySelectorAll('.guide-thumb img')).every(i=>i.naturalWidth)")
        page.click('[data-module="preview"]')
        self.assertEqual(page.locator(".shot-info").count(), 3)

    def test_tabs_have_only_leading_icon_and_label_even_when_reports_are_missing(self):
        self.open_first()
        self.assertEqual(self.page.locator(".rtab > svg:first-child + span:last-child").count(), 6)
        self.page.click('[data-module="quotes"]')
        self.assertIn("未生成", self.page.inner_text("#content"))

    def test_settings_icon_and_tooltip(self):
        for selector in ("#bootSettings", "#btnSettings"):
            if selector == "#btnSettings":
                self.open_first()
            button = self.page.locator(selector)
            button.hover()
            self.assertEqual(button.text_content(), "")
            self.assertEqual(button.locator("svg").count(), 1)
            self.assertEqual(button.get_attribute("title"), "模块设置")
            self.assertEqual(button.get_attribute("aria-label"), "模块设置")
        self.page.click("#btnLang")
        self.page.click('#langDrop [data-lang="en"]')
        self.assertEqual(button.get_attribute("title"), "Modules")

    def test_settings_survive_reload_and_reset(self):
        page = self.page
        self.open_first()
        page.click("#btnSettings")
        for name in ("summary", "preview"):
            page.click(f'[data-show="{name}"]')
        page.click("#finishModules")
        self.assertEqual(page.locator(".rtab.on").get_attribute("data-module"), "sub")
        page.reload()
        self.open_first()
        self.assertEqual(page.locator(".rtab").count(), 4)
        self.assertEqual(page.locator(".rtab.on").get_attribute("data-module"), "sub")
        page.click("#btnSettings")
        for name in ("quotes", "mindmap", "audio"):
            page.click(f'[data-show="{name}"]')
        self.assertTrue(page.locator('[data-show="sub"]').is_disabled())
        page.click("#resetModules")
        page.click("#finishModules")
        self.assertEqual(page.locator(".rtab").count(), 6)
        page.reload()
        page.click("#bootSettings")
        self.assertEqual(page.locator("#moduleDialog input:checked").count(), 6)

    def test_bad_preferences_do_not_block_startup(self):
        page = self.page
        page.evaluate("localStorage.setItem('video-analyze.hidden-modules.v1','{')")
        page.reload()
        self.open_first()
        self.assertEqual(page.locator(".rtab").count(), 6)

    def test_summary_aligns_with_storyboard(self):
        page = self.page
        item = dict(title="画面切换", start=0, end=1, points=["看背景变化"])
        self.open_first(summary=dict(kind="learning", title="识别硬切", overview="观察相邻帧", items=[item]))
        for width in (1920, 390):
            with self.subTest(width=width):
                page.set_viewport_size({"width": width, "height": 900})
                page.click('[data-module="summary"]')
                left = page.locator(".guide").bounding_box()["x"]
                page.click('[data-module="preview"]')
                self.assertEqual(left, page.locator("#content > :first-child").bounding_box()["x"])

    def test_summary_reading_order_and_pick_navigation(self):
        page = self.page
        note = dict(title="比较 <切点>", body="文字位置保持不变。")
        report = dict(kind="learning", title="如何识别切镜？", overview="观察背景变化。",
                      picks=[dict(note, t=1.2)], workflow=[note, note], structure=[note],
                      items=[dict(title="换景", start=1, end=2, points=["看背景变化"])])
        self.open_first(summary=report)
        sections = page.locator(".guide > .guide-intro, .guide > section, .guide > .guide-head")
        self.assertEqual(sections.evaluate_all("els => els.map(e => e.dataset.section || e.className)"),
                         ["guide-intro", "picks", "workflow", "structure", "guide-head"])
        self.assertIn("<切点>", page.inner_text('[data-section="picks"]'))
        self.assertEqual(page.locator('[data-section="workflow"] .guide-note').count(), 2)
        page.click('[data-section="picks"] button')
        page.wait_for_selector(".guide-item.is-current")
        self.assertAlmostEqual(page.locator("video").evaluate("v=>v.currentTime"), 1.2, places=2)
        self.assertTrue(page.locator("video").evaluate("v=>v.paused"))

    def test_lesson_replay_and_freeze_use_shared_video(self):
        page = self.page
        item = dict(title="画面切换", start=1, end=1.5, focus=1.2, points=["看背景变化"])
        self.open_first(summary=dict(kind="learning", title="识别硬切", overview="观察相邻帧", items=[item]))
        self.assertIn("知识点时间轴", page.inner_text(".guide"))
        self.assertNotIn("开场文字", page.inner_text(".guide"))
        self.assertEqual(page.locator(".guide-section").count(), 0)
        self.assertEqual(page.locator("video, audio").count(), 1)
        page.wait_for_function("document.querySelector('.guide-thumb img')?.naturalWidth > 0")
        self.assertEqual(page.locator("video").evaluate("v=>v.currentTime"), 0)
        page.click(".guide-thumb img")
        page.wait_for_selector(".guide-item.is-current")
        self.assertAlmostEqual(page.locator("video").evaluate("v=>v.currentTime"), 1.2, places=2)
        page.click(".guide-play")
        page.wait_for_function("""() => {
           const v=document.querySelector('video');
           return v.paused && Math.abs(v.currentTime - 1.5) < .01;
        }""")

    def test_summary_uses_in_range_images_and_respects_exact_focus(self):
        page = self.page
        still = Path(self.tmp) / "first/report/still.png"
        page.locator("#bootSettings").screenshot(path=still)
        cuts = [dict(start=0, end=3, frames=["still.png", "still.png"], frame_times=[1.4, 2.15])]
        items = [dict(start=i, end=i+1, title=f"片段{i}", points=["画面变化"]) for i in range(3)]
        items[-1]["focus"] = 2.5
        self.open_first(cuts=dict(cuts=cuts), summary=dict(
            kind="learning", title="识别硬切", overview="观察相邻帧", items=items))
        thumbs = page.locator(".guide-thumb")
        self.assertEqual(thumbs.evaluate_all("els=>els.map(el=>+el.dataset.locate)"), [.5, 1.4, 2.5])
        thumbs.last.scroll_into_view_if_needed()
        page.wait_for_function("Array.from(document.querySelectorAll('.guide-thumb img')).every(i=>i.naturalWidth)")
        self.assertEqual(thumbs.locator("img").evaluate_all("els=>els.map(el=>el.src.split(':')[0])"),
                         ["data", "blob", "data"])
        page.set_viewport_size({"width": 390, "height": 844})
        page.wait_for_function("""() => {
            const button = document.querySelector('.guide-thumb').getBoundingClientRect();
            const copy = document.querySelector('.guide-copy').getBoundingClientRect();
            return button.width > 0 && button.bottom <= copy.top;
        }""")

    def test_ranked_legacy_clips_preserve_repeated_ranks(self):
        page = self.page
        clips = [dict(start=i/5, end=(i+1)/5, title=f"No.{max(10-i,1)} 回合", desc="攻防")
                 for i in range(13)]
        self.open_first(cuts=dict(cuts=clips))
        self.assertEqual(page.locator(".guide-item").count(), 13)
        self.assertEqual(page.get_by_text("No.1", exact=True).count(), 4)
        page.select_option("#guideJump", value="12")
        self.assertEqual(page.locator(".guide-play:focus").get_attribute("data-replay"), "2.4")
        page.wait_for_function("document.querySelector('.guide-item:last-child .guide-thumb img')?.naturalWidth > 0")
        self.assertEqual(page.locator("video").evaluate("v=>v.currentTime"), 0)

    def test_mv_fallback_for_unfilled_template(self):
        template = json.loads((SKILL / "assets/template/report/summary.json").read_text(encoding="utf8"))
        self.open_first(summary=template, minutes=dict(title="音乐 MV", overview="图形变化", sections=[
            dict(heading="开场", t_start=0, points=["颜色交替"])]))
        self.assertIn("视觉段落", self.page.inner_text(".guide"))
        self.assertIn("颜色交替", self.page.inner_text(".guide"))
        self.assertNotIn("TODO", self.page.inner_text(".guide"))

    def test_cdn_only_mindmap_and_zoom_controls(self):
        page = self.page
        self.open_first(mindmap=dict(root=dict(label="知识点", children=[])))
        page.click('[data-module="mindmap"]')
        self.assertIn("cdn.jsdelivr.net", page.locator("#mmFrame").get_attribute("srcdoc"))
        page.click("#mmZoomIn")
        self.assertEqual(page.inner_text("#mmZoomVal"), "125%")
        page.click("#mmZoomReset")
        self.assertEqual(page.inner_text("#mmZoomVal"), "100%")
        self.assertFalse(list((SKILL / "web-ui/vendor").glob("**/*")))

    def test_original_link_forwards_to_ui(self):
        self.page.goto((SKILL / "viewer.html").as_uri())
        self.page.wait_for_url("**/web-ui/index.html")
        self.page.locator("#bootSettings").wait_for()
