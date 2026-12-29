"""Offline tests using the tiny reference, never the user's working files."""
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import wave
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL / "scripts"))
from init_workspace import TEMPLATE, init_workspace, validate
from media_cli import read_object, write_json
import extract_cuts
import extract_subtitles
from extract_pitch import edit_points
from extract_cuts import apply_drafts, describe, draft, validate_storyboard

FIXTURES = SKILL / "tests/fixtures"


def setUpModule():
    """Build one test workspace from the real template and reuse isolated copies."""
    global SAMPLE
    tmp = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(tmp.cleanup)
    markers = Path(tmp.name) / "markers.lrc"
    markers.write_text("[00:00.00]A\n[00:01.00]B\n[00:02.00]C\n", encoding="utf8")
    with redirect_stdout(io.StringIO()):
        SAMPLE = Path(init_workspace(FIXTURES / "sample.mp4", tmp.name, "large-v3", False, lyrics=markers, detect_only=True, stems="off"))
    report = SAMPLE / "report"
    assert not (report / "timeline.json").exists()
    shutil.copyfile(FIXTURES / "timeline.json", report / "timeline.json")
    events = read_object(report / "timeline.json")["events"]
    sections = [dict(heading=e["title"], points=[e["desc"]], t_start=e["t"], t_end=e["end"]) for e in events]
    write_json(report / "summary.json", dict(kind="general", title="演示", overview="颜色和文字变化",
              items=[dict(title=e["title"], points=[e["desc"]], start=e["t"], end=e["end"]) for e in events]))
    write_json(report / "minutes.json", dict(title="测试", overview="三镜", sections=sections))
    write_json(report / "mindmap.json", dict(root=dict(label="测试", children=[
        dict(label=e["title"], children=[]) for e in events])))
    write_json(report / "quotes.json", dict(items=[]))
    subprocess.run([sys.executable, SKILL / "scripts/extract_cuts.py", SAMPLE / "sample.mp4",
                    "-o", report / "cuts.json"], check=True, stdout=subprocess.DEVNULL)


class Templates(unittest.TestCase):
    def test_exact_output_and_final_absolute_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp).resolve() / "自定义 #片段"
            command = [sys.executable, SKILL / "scripts/init_workspace.py"]
            result = subprocess.run([*command, FIXTURES / "sample.mp4", "--skip-extract",
                                     "--output-dir", folder.name], cwd=tmp, capture_output=True, check=True)
            self.assertTrue((folder / "project.json").is_file())
            self.assertFalse((folder / "sample").exists())
            self.assertIn(f"[项目路径] {folder}", result.stdout.decode("utf8"))
            result = subprocess.run([*command, "--validate", folder.name], cwd=tmp, capture_output=True, check=True)
            self.assertIn(f"[项目路径] {folder}", result.stdout.decode("utf8"))
            for arg in ["--project-id", "--out"]:
                bad = subprocess.run([*command, FIXTURES / "sample.mp4", "--skip-extract",
                                      "--output-dir", folder, arg, "extra"], cwd=tmp, capture_output=True)
                self.assertNotEqual(bad.returncode, 0)
            self.assertFalse((folder / "extra").exists())

    def test_no_vision_model_keeps_candidates_until_agent_review(self):
        with tempfile.TemporaryDirectory() as tmp, patch("vision.MODELS", Path(tmp) / "models"), \
                patch.dict(os.environ, VIDEO_ANALYZE_VISION_MODEL=""), redirect_stdout(io.StringIO()):
            video = FIXTURES / "sample.mp4"
            ws = Path(init_workspace(video, tmp, "large-v3", True))
            report = ws / "report"
            with patch.object(sys, "argv", ["extract_cuts.py", str(ws / video.name),
                                            "-o", str(report / "cuts.json")]):
                extract_cuts.main()
                candidates = read_object(report / "cuts.json")
                self.assertTrue(candidates["candidate"])
                self.assertTrue(candidates["cuts"])
                self.assertTrue(list((report / "frames").glob("*.jpg")))
                self.assertFalse((report / "timeline.json").exists())
                self.assertFalse((report / "shot_drafts.json").exists())
                self.assertFalse(validate(ws, require_storyboard=True))
                shutil.copyfile(FIXTURES / "timeline.json", report / "timeline.json")
                extract_cuts.main()
                self.assertTrue(validate(ws, require_storyboard=True, verify_frames=True))

    def test_new_workspace_end_to_end_without_model_downloads(self):
        report = SAMPLE / "report"
        self.assertEqual(read_object(SAMPLE / "project.json")["title"], "sample")
        self.assertEqual(read_object(report / "subtitles.json")["source"]["backend"], "lrc")
        self.assertIn("00:00:01,000 --> 00:00:02,000", (report / "subtitles.srt").read_text(encoding="utf8"))
        self.assertTrue(read_object(report / "pitch.json")["pitch"])
        self.assertEqual(len(read_object(report / "cuts.json")["cuts"]), 3)
        self.assertEqual(len(list((report / "frames").glob("*.jpg"))), 9)

    def test_child_failure_is_reported_even_when_old_files_exist(self):
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()):
            ws = Path(tmp) / "sample"
            shutil.copytree(SAMPLE, ws)
            results = [subprocess.CompletedProcess([], status, b"", b"") for status in (1, 0, 0)]
            with patch("init_workspace.sh", side_effect=results) as run:
                with self.assertRaisesRegex(SystemExit, "extract_subtitles.py"):
                    init_workspace(str(ws / "sample.mp4"), None, "large-v3", False)
                self.assertEqual(run.call_count, 3)

    def test_copy_and_rerun_with_custom_title(self):
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()):
            source = Path(tmp) / "访谈 样本.mp4"
            shutil.copyfile(SAMPLE / "sample.mp4", source)
            args = (str(source), tmp, "large-v3", True)
            ws = Path(init_workspace(*args, project_title='试映 "A"'))
            project = read_object(ws / "project.json")
            self.assertEqual(project["title"], '试映 "A"')
            self.assertEqual(project["video"], source.name)
            self.assertEqual(project["duration"], 3)
            self.assertTrue(validate(ws))
            self.assertFalse(validate(ws, require_storyboard=True))
            reports = {"summary.json", "minutes.json", "quotes.json", "mindmap.json"}
            self.assertEqual({p.name for p in (ws / "report").iterdir()}, reports)
            for name in reports:
                self.assertEqual((ws / "report" / name).read_bytes(),
                                 (TEMPLATE / "report" / name).read_bytes())
            edited = ws / "report/minutes.json"
            edited.write_text('{"title":"保留"}', encoding="utf8")
            (ws / "report/quotes.json").unlink()
            init_workspace(*args)
            self.assertEqual(read_object(edited), {"title": "保留"})
            self.assertTrue((ws / "report/quotes.json").exists())
            self.assertEqual(read_object(ws / "project.json"), project)

    def test_skill_project_id_and_in_place_rerun(self):
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()):
            root = Path(tmp).resolve() / "workspace"
            src = FIXTURES / "sample.mp4"
            with patch("init_workspace.WORKSPACE", root):
                default = Path(init_workspace(src, None, "base", True))
                self.assertEqual(default, root / "sample")
                custom = Path(init_workspace(src, None, "base", True, project_id="试映-02"))
                self.assertEqual(custom, root / "试映-02")
                meta = read_object(custom / "project.json")
                self.assertEqual(meta["project_id"], "试映-02")
                self.assertEqual(meta["title"], "sample")
                self.assertEqual(Path(init_workspace(custom / src.name, None, "base", True)), custom)
                other = Path(tmp) / "outside"
                self.assertEqual(Path(init_workspace(src, other, "base", True, project_id="custom")),
                                 other / "custom")

    def test_unsafe_ids_cannot_create_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("", ".", "..", "../test", "x/y", r"x\y", "C:xxx", "NUL", "demo."):
                with self.subTest(name=name), self.assertRaisesRegex(SystemExit, "项目 ID"):
                    init_workspace(FIXTURES / "sample.mp4", tmp, "base", True, project_id=name)
            self.assertFalse(list(Path(tmp).iterdir()))

    def test_id_collision_never_reuses_stale_media(self):
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()):
            target = Path(tmp) / "sample"
            shutil.copytree(SAMPLE, target)
            for name in ("sample.mp4", "changed.mp4"):
                src = Path(tmp) / name
                src.write_bytes(b"different edit")
                with self.assertRaisesRegex(SystemExit, "project-id"):
                    init_workspace(src, tmp, "base", True, project_id="sample")
            self.assertEqual((target / "sample.mp4").read_bytes(), (SAMPLE / "sample.mp4").read_bytes())

    def test_template_has_no_media_or_generated_data(self):
        files = {f.relative_to(TEMPLATE).as_posix() for f in TEMPLATE.rglob("*") if f.is_file()}
        self.assertEqual(files, {"project.json", "report/quotes.json",
                                 "report/summary.json", "report/minutes.json", "report/mindmap.json"})

    def test_reference_is_a_verified_workspace(self):
        with redirect_stdout(io.StringIO()):
            self.assertTrue(validate(SAMPLE, verify_frames=True, require_complete=True))


class WorkspaceValidation(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ws = Path(tmp.name) / "sample"
        shutil.copytree(SAMPLE, self.ws)
        self.report = self.ws / "report"
        self.model = Path(tmp.name) / "local-test"
        self.model.mkdir()
        (self.model / "genai_config.json").write_text("{}", encoding="utf8")

    def test_summary_semantics_and_bounds(self):
        path = self.report / "summary.json"
        original = read_object(path)
        for keys, value, expected in [
            (["kind"], "unknown", "kind"), (["items"], [], "items"),
            (["items", 0, "points"], [], "points"), (["items", 0, "points"], [7], "points"),
            (["items", 0, "focus"], 1, "focus"), (["items", 0, "label"], {}, "label"),
            (["items", 2, "start"], 0.5, "倒序"), (["items", 2, "end"], 4, "超过"),
            (["insights"], [dict(title="观察", body="证据", t=3)], "insights"),
        ]:
            with self.subTest(keys=keys, value=value):
                write_json(path, original)
                self.mutate("report/summary.json", keys, value)
                self.reject(expected)

    def test_structured_summary_can_omit_steps_but_needs_evidence(self):
        path = self.report / "summary.json"
        report = read_object(path)
        note = dict(title="换景", body="标题保持在原位。")
        report.update(picks=[dict(note, t=2.5), dict(note, t=0)], workflow=[], structure=[note])
        write_json(path, report)
        with redirect_stdout(io.StringIO()):
            self.assertTrue(validate(self.ws, require_complete=True))
        for key, value in [
            ("picks", []), ("picks", [note]), ("picks", [dict(note, t=3)]),
            ("structure", []), ("structure", [dict(note, body=" ")]),
            ("workflow", [dict(note, t=-1)]), ("workflow", "操作"),
        ]:
            with self.subTest(key=key, value=value):
                write_json(path, {**report, key: value})
                self.reject(key)

    def test_full_delivery_has_the_same_requirements_for_every_summary_kind(self):
        required = ("minutes.json", "quotes.json", "mindmap.json", "subtitles.json",
                    "pitch.json", "cuts.json")
        for kind in ("learning", "highlights", "mv", "general"):
            with self.subTest(kind=kind):
                self.mutate("report/summary.json", ["kind"], kind)
                with redirect_stdout(io.StringIO()):
                    self.assertTrue(validate(self.ws, require_complete=True))
                for name in required:
                    path = self.report / name
                    path.rename(self.ws / name)
                    try:
                        self.reject(name, require_complete=True)
                    finally:
                        (self.ws / name).rename(path)

    def test_legacy_summary_optional_until_full_delivery(self):
        (self.report / "summary.json").unlink()
        with redirect_stdout(io.StringIO()):
            self.assertTrue(validate(self.ws))
        self.reject("summary.json", require_complete=True)

    def reject(self, expected, **flags):
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertFalse(validate(self.ws, **flags), out.getvalue())
        self.assertIn(expected, out.getvalue())

    def mutate(self, name, keys, value):
        path = self.ws / name
        data = read_object(path)
        item = data
        for key in keys[:-1]:
            item = item[key]
        item[keys[-1]] = value
        path.write_text(json.dumps(data), encoding="utf8")

    def test_short_clip_uses_shorter_pause(self):
        edits = read_object(self.report / "pitch.json")["edits"]
        self.assertEqual(edits["minimum"], .25)
        self.assertEqual(edits["events"], [])

    def test_extra_frame_is_verified_against_source(self):
        cuts = read_object(self.report / "cuts.json")["cuts"]
        frame = "frames/cut002_check.jpg"
        shutil.copyfile(self.report / cuts[0]["frames"][0], self.report / frame)
        self.mutate("report/cuts.json", ["cuts", 2, "keyframes"], [dict(t=2.25, frame=frame)])
        self.reject("画面不符", verify_frames=True)

    def test_stem_fallback_and_required_mode(self):
        from extract_pitch import separate
        with patch("extract_pitch.extract_stems", side_effect=FileNotFoundError("model")) as run:
            self.assertEqual(separate(self.ws / "sample.mp4", self.report, "off"), {})
            run.assert_not_called()
            self.assertEqual(separate(self.ws / "sample.mp4", self.report, "auto"), {})
            with self.assertRaisesRegex(SystemExit, "分轨失败"):
                separate(self.ws / "sample.mp4", self.report, "on")

    def test_reuse_aligned_stems(self):
        from extract_pitch import check_tracks, waveform
        dest = self.report / "stems"
        dest.mkdir()
        tracks = {}
        for key in ("vocals", "music"):
            tracks[key] = f"stems/{key}.wav"
            with wave.open(str(dest / (key + ".wav")), "wb") as f:
                f.setparams((1, 2, 16000, 0, "NONE", ""))
                f.writeframes(bytes(32000))
        preview = waveform(dest / "vocals.wav")
        self.assertTrue(preview["quiet"])
        self.assertEqual(preview["bars"], [0]*192)
        waves = {k: preview for k in ["original", *tracks]}
        check_tracks(json.loads(json.dumps(dict(tracks=tracks, waveforms=waves))), self.report, 1)
        with self.assertRaisesRegex(ValueError, "试听波形与音轨不匹配"):
            check_tracks(dict(tracks=tracks, waveforms={"original": preview}), self.report, 1)
        with self.assertRaisesRegex(ValueError, "时长不符"):
            check_tracks(dict(tracks=tracks), self.report, 3)

    def test_entirely_silent_track(self):
        path = self.ws / "blank.wav"
        with wave.open(str(path), "wb") as f:
            f.setparams((1, 2, 16000, 0, "NONE", ""))
            f.writeframes(bytes(32000))
        edits = edit_points(path, 1)
        self.assertEqual(edits["events"], [dict(start=0, end=1, track="original", label="全片近静音")])

    @patch("extract_pitch.gaps", side_effect=[[(0, 1), (8, 10)], [(0, 1), (5, 7)]])
    def test_distinguish_vocal_breaks_and_ignore_duplicate_silence(self, detect):
        edits = edit_points(Path("movie.mp4"), 10, Path("vocals.wav"))
        self.assertEqual([(e["label"], e["end"]) for e in edits["events"]],
                         [("片头留白", 1), ("人声停顿", 7), ("片尾留白", 10)])

    @patch("extract_pitch.gaps", return_value=[(2, 2.6)])
    def test_subtitle_gaps_are_not_silence(self, detect):
        path = self.report / "subtitles.json"
        write_json(path, {"segments": [{"start": 0, "end": 1}, {"start": 1.8, "end": 2}]})
        events = edit_points(Path("movie.mp4"), 18, subtitles=path)["events"]
        self.assertEqual([e["track"] for e in events], ["subtitles", "original"])

    @patch("init_workspace.sh", return_value=subprocess.CompletedProcess([], 0, b"", b""))
    def test_vocals_do_not_replace_original_mix(self, run):
        video = self.ws / "sample.mp4"
        vocals = self.ws / "vocals.wav"
        with redirect_stdout(io.StringIO()):
            init_workspace(video, None, "large-v3", False, vocals=vocals)
        subtitles, pitch, cuts = [call.args[0] for call in run.call_args_list]
        self.assertEqual([subtitles[2], pitch[2], cuts[2]], [vocals, video, video])
        self.assertNotIn("--mv", subtitles)
        self.assertNotIn("--singing", subtitles)
        self.assertEqual(pitch[-2:], ["--vocals", vocals])

    def test_legacy_pitch_only_workspace(self):
        path = self.report / "pitch.json"
        data = read_object(path)
        data.pop("edits")
        path.write_text(json.dumps(data), encoding="utf8")
        (self.report / "audio.md").unlink()
        with redirect_stdout(io.StringIO()):
            self.assertTrue(validate(self.ws))

    def test_audio_markdown_must_match(self):
        (self.report / "audio.md").write_text("old", encoding="utf8")
        self.reject("audio.md")

    def test_invalid_json_is_not_ok(self):
        (self.report / "subtitles.json").write_text("[", encoding="utf8")
        self.reject("BAD   report/subtitles.json")

    def test_full_delivery_rejects_nested_todo(self):
        self.mutate("report/minutes.json", ["sections", 2, "points", 0], "TODO 待补")
        with redirect_stdout(io.StringIO()):
            self.assertTrue(validate(self.ws))
        self.reject("TODO", require_complete=True)

    def test_partial_workspace_requires_explicit_complete_check(self):
        (self.report / "pitch.json").unlink()
        with redirect_stdout(io.StringIO()):
            self.assertTrue(validate(self.ws))
        self.reject("pitch.json", require_complete=True)

    def test_missing_media(self):
        (self.ws / "sample.mp4").unlink()
        self.reject("sample.mp4")

    def test_nested_fields_and_types(self):
        cases = [
            ("project", ["duration"], True, "duration"),
            ("project", ["duration"], float("nan"), "duration"),
            ("project", ["title"], " ", "title"),
            ("minutes", ["sections", 0, "points"], "wrong", "sections[0].points"),
            ("minutes", ["sections", 0, "t_end"], 0, "sections[0]"),
            ("mindmap", ["root", "children", 1, "label"], 7, "children[1].label"),
            ("quotes", ["items"], [{"t": 1, "quote": "x"}], "items[0].why"),
            ("subtitles", ["segments", 1, "start"], -1, "segments[1].start"),
            ("subtitles", ["segments", 1, "end"], 4, "segments[1].end"),
            ("subtitles", ["segments", 0, "text"], "", "segments[0].text"),
            ("subtitles", ["segments", 0, "words"], [{"word": "x", "start": 0, "end": 2}], "LRC"),
            ("subtitles", ["diarization"], "single", "speaker"),
            ("subtitles", ["diarization"], 1, "diarization"),
            ("subtitles", ["language"], False, "language"),
            ("pitch", ["sr"], 0, "sr"),
            ("pitch", ["edits", "events"], [dict(start=0, end=99)], "edits.events[0]"),
            ("pitch", ["edits", "minimum"], float("inf"), "edits.minimum"),
            ("pitch", ["edits", "source"], "wrong.mp4", "音频来源"),
            ("pitch", ["edits", "events"], [dict(start=0, end=1, label="x", track="bad")], "轨道无效"),
            ("pitch", ["pitch", 0, "hz"], -2, "pitch[0].hz"),
            ("pitch", ["pitch", 1, "t"], 0, "pitch[1].t"),
            ("timeline", ["video"], "other.mp4", "timeline.video"),
            ("timeline", ["events", 1, "analysis", "source"], " ", "analysis.source"),
            ("cuts", ["cuts", 1, "analysis", "sound"], "新描述", "analysis 与预览不同步"),
            ("cuts", ["cuts", 0, "keyframes"], [dict(t=1.5, frame="bad.jpg")], "keyframes"),
            ("pitch", ["edits", "tracks"], {"vocals":"stems/vocals.wav"}, "同时有人声和配乐"),
            ("pitch", ["edits", "accents"], [dict(t=1, track="music")], "声画候选"),
            ("timeline", ["events", 1, "desc"], "不同步", "events[1]"),
            ("timeline", ["events", 1, "transition"], 1, "transition"),
            ("cuts", ["cuts", 0, "dur"], 0.9, "cuts[0].dur"),
            ("cuts", ["duration"], 10, "cuts.duration"),
            ("cuts", ["cuts", 1, "n"], 0, "cuts[1].n"),
            ("cuts", ["cuts", 1, "start"], 1.1, "不连续"),
            ("cuts", ["cuts", 1, "frame_times"], [1, 1.5, 2], "frame_times"),
            ("cuts", ["cuts", 0, "frames"], ["../file.jpg"] * 3, "路径"),
        ]
        for name, keys, value, expected in cases:
            with self.subTest(file=name, keys=keys):
                rel = ("" if name == "project" else "report/") + name + ".json"
                self.mutate(rel, keys, value)
                self.reject(expected)
                shutil.copyfile(SAMPLE / rel, self.ws / rel)

    def test_aesthetic_evidence_and_time(self):
        item = dict(aspect="构图", t=1.5, observation="画面变为竖直彩条", effect="彩条把注意力引向中央文字")
        self.mutate("report/minutes.json", ["aesthetics"], [item])
        with redirect_stdout(io.StringIO()):
            self.assertTrue(validate(self.ws, require_complete=True))
        for key, value in (("aspect", ""), ("observation", None), ("effect", " "), ("t", -1), ("t", 3)):
            with self.subTest(field=key, value=value):
                self.mutate("report/minutes.json", ["aesthetics"], [{**item, key: value}])
                self.reject(f"aesthetics[0].{key}")

    def test_model_word_outside_segment(self):
        self.mutate("report/subtitles.json", ["source"], dict(backend="faster", mode="speech", model="test"))
        self.mutate("report/subtitles.json", ["segments", 0, "words"], [dict(word="x", start=0, end=2)])
        self.reject("words[0]")

    def test_lrc_cannot_be_presented_as_asr(self):
        path = self.report / "subtitles_asr.json"
        path.write_text(json.dumps(dict(source=dict(backend="lrc", mode="mv", model=None),
                                        segments=[])), encoding="utf8")
        self.reject("subtitles_asr 不能使用 LRC")

    def test_outdated_markdown(self):
        (self.report / "cuts.md").write_text("old", encoding="utf8")
        self.reject("cuts.md")

    def test_truncated_image(self):
        (self.report / "frames/cut000_mid.jpg").write_bytes(b"broken")
        self.reject("cut000_mid.jpg")

    def test_wrong_but_valid_frame_requires_decode(self):
        shutil.copyfile(self.report / "frames/cut000_mid.jpg", self.report / "frames/cut001_mid.jpg")
        self.assertEqual(validate_storyboard(self.report, self.ws / "sample.mp4"), 3)
        self.reject("cut001_mid.jpg", verify_frames=True)

    def test_in_range_but_wrong_timestamp(self):
        self.mutate("report/cuts.json", ["cuts", 0, "frame_times", 1], 0.3)
        self.reject("PTS", verify_frames=True)

    def test_model_cannot_replace_timing_or_add_fields(self):
        for reply in ([], {}, {"title": "", "desc": "x"}, {"title": "a", "desc": "x", "t": 4}):
            with self.subTest(reply=reply), self.assertRaises(ValueError):
                draft(read_object(self.report / "cuts.json")["cuts"][0], reply)

    @patch("extract_cuts.VisionModel")
    def test_drafts_are_isolated_and_use_existing_times(self, request):
        request.return_value.return_value = {"title": "彩条", "desc": "竖直彩条"}
        timeline = self.report / "timeline.json"
        before = timeline.read_bytes()
        result = read_object(describe(self.ws, self.model, [2]))
        self.assertFalse(result["reviewed"])
        self.assertEqual(result["inputs"], ["mid", "tail"])
        self.assertEqual(len(request.return_value.call_args.args[0]), 2)
        self.assertEqual(result["shots"][0]["frame_times"], [1, 1.5, 1.95])
        self.assertEqual(timeline.read_bytes(), before)

    @patch("extract_cuts.VisionModel")
    def test_bad_shot_number_does_not_load_model(self, request):
        with self.assertRaises(ValueError):
            describe(self.ws, self.model, [0])
        request.assert_not_called()

    def test_every_shot_requires_real_content(self):
        for filename, rows in (("timeline", "events"), ("cuts", "cuts")):
            path = self.report / (filename + ".json")
            original = path.read_bytes()
            for key, value in (("title", "  "), ("desc", "TODO"), ("desc", "待补充"), ("desc", "..."), ("desc", None)):
                with self.subTest(filename=filename, key=key, value=value):
                    self.mutate("report/" + path.name, [rows, 1, key], value)
                    self.reject(f"{rows}[1].{key}")
                    path.write_bytes(original)

    @patch("extract_cuts.VisionModel")
    def test_partial_drafts_and_review_gate(self, request):
        request.return_value.return_value = {"title": "彩条", "desc": "画面中竖排彩条"}
        timeline = self.report / "timeline.json"
        path = describe(self.ws, self.model, [2])
        with self.assertRaisesRegex(ValueError, "已有时间轴"):
            apply_drafts(self.ws)
        timeline.unlink()
        self.reject("仅有候选")
        with self.assertRaisesRegex(ValueError, "1/3"):
            apply_drafts(self.ws)
        self.assertFalse(timeline.exists())
        describe(self.ws, self.model, [1, 3])
        self.assertTrue(read_object(path)["complete"])
        self.assertEqual(apply_drafts(self.ws), 3)
        self.assertIn("analysis", read_object(timeline)["events"][0])
        self.assertFalse(read_object(timeline)["reviewed"])
        self.assertTrue(validate(self.ws, require_storyboard=True))
        self.reject("复核模型初稿", require_complete=True)
        self.mutate("report/timeline.json", ["reviewed"], "false")
        self.reject("布尔值")

    @patch("extract_cuts.VisionModel")
    def test_stale_draft_cannot_be_applied(self, request):
        request.return_value.return_value = {"title": "彩条", "desc": "画面中竖排彩条"}
        describe(self.ws, self.model)
        timeline = self.report / "timeline.json"
        timeline.unlink()
        self.mutate("report/shot_drafts.json", ["shots", 2, "frame_times"], [2, 2.1, 2.2])
        with self.assertRaisesRegex(ValueError, "镜头 3"):
            apply_drafts(self.ws)
        self.assertFalse(timeline.exists())

    @patch("extract_cuts.VisionModel")
    def test_retry_and_preserve_previous_drafts_on_failure(self, request):
        request.return_value.side_effect = [ValueError("截断"), {"title": "彩条", "desc": "竖直彩条"}]
        path = describe(self.ws, self.model, [1])
        self.assertEqual(read_object(path)["shots"][0]["inputs"], ["mid"])
        before = path.read_bytes()
        request.return_value.side_effect = None
        request.return_value.return_value = {"title": "彩条", "desc": "彩条"}
        with self.assertRaisesRegex(ValueError, "镜头 2 生成失败"):
            describe(self.ws, self.model, [2])
        self.assertEqual(path.read_bytes(), before)

    @patch("extract_cuts.VisionModel")
    def test_default_preview_generates_once_then_uses_timeline(self, request):
        request.return_value.return_value = {"title": "彩条", "desc": "画面中竖排彩条"}
        timeline = self.report / "timeline.json"
        timeline.unlink()
        argv = ["extract_cuts.py", str(self.ws / "sample.mp4"), "-o", str(self.report / "cuts.json"), "--model", str(self.model)]
        with patch.object(sys, "argv", argv), redirect_stdout(io.StringIO()):
            extract_cuts.main()
            self.assertEqual(request.return_value.call_count, 3)
            request.assert_called_once_with(self.model)
            self.assertFalse(read_object(timeline)["reviewed"])
            self.mutate("report/timeline.json", ["reviewed"], True)
            self.mutate("report/timeline.json", ["events", 0, "title"], "深色片头")
            extract_cuts.main()
            self.assertEqual(request.return_value.call_count, 3)
            self.reject("缺少 analysis", require_complete=True)
            for i, e in enumerate(read_object(FIXTURES / "timeline.json")["events"]):
                self.mutate("report/timeline.json", ["events", i, "analysis"], e["analysis"])
            extract_cuts.main()
            self.assertTrue(validate(self.ws, verify_frames=True, require_complete=True))

    @patch("extract_subtitles.transcribe", return_value=([], "zh", "faster"))
    @patch("extract_subtitles.speaker_turns", return_value=([], "unavailable"))
    def test_singing_preserves_speaker_options(self, speakers, transcribe):
        for flags, expected in [(["--singing"], None), (["--mv"], None), (["--singing", "--speakers", "2"], 2)]:
            argv = ["extract_subtitles.py", str(self.ws / "sample.mp4"), *flags]
            with patch.object(sys, "argv", argv), redirect_stdout(io.StringIO()):
                extract_subtitles.main()
            self.assertTrue(transcribe.call_args.args[2].mv)
            self.assertEqual(speakers.call_args.args[1], expected)
