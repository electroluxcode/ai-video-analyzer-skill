import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

import av
from PIL import Image

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL / "scripts"))
from extract_subtitles import read_lrc, split_captions, speech_windows
from extract_cuts import plan_cuts, reviewed_cuts, save_frames, scan, storyboard_markdown
from init_workspace import validate_storyboard


class CaptionTests(unittest.TestCase):
    def test_keep_native_boundaries_even_for_long_lines(self):
        seg = dict(start=1, end=14, text="这一句由模型决定停顿和换行。" * 3, words=[])
        self.assertEqual(split_captions([seg], []), [seg])

    def test_only_change_of_speaker_splits_a_model_segment(self):
        words = [dict(word="Hello", start=.1, end=.6),
                 dict(word="there", start=1.3, end=1.7),
                 dict(word="world", start=1.8, end=2.4)]
        cues = split_captions([dict(start=.1, end=2.4, text="Hello there world", words=words)],
                              [(0, 1.72, "A"), (1.72, 3, "B")])
        self.assertEqual([(c["text"], c["speaker"], c["start"]) for c in cues],
                         [("Hello there", "A", .1), ("world", "B", 1.8)])

    def test_keep_word_timing_and_punctuation(self):
        words = [dict(word="你好", start=0, end=.5), dict(word="！"),
                 dict(word="再见", start=.6, end=1.2)]
        seg = dict(start=0, end=1.2, text="你好！再见", words=words)
        self.assertEqual(split_captions([seg], []), [seg])

    def test_language_change(self):
        turns = [(0, 30.34, "A"), (30.52, 60, "B")]
        self.assertEqual(list(speech_windows(turns, 960000)), [(0, 486880), (486880, 960000)])

    def test_timed_lyrics_keep_silence_and_repeats(self):
        with tempfile.TemporaryDirectory() as tmp:
            lrc = Path(tmp) / "input.lrc"
            lrc.write_text("[offset:+100]\n[00:02.10][00:08.10]测试\n[00:04.10][間奏]\n", encoding="utf8")
            cues = read_lrc(lrc, 10)
            self.assertEqual([(c["start"], c["end"], c["words"]) for c in cues],
                             [(2, 4, []), (8, 10, [])])

    def test_word_level_speakers(self):
        words = [dict(word="Yes", start=0, end=.3, speaker="A"),
                 dict(word="No", start=.3, end=.7, speaker="B")]
        cues = split_captions([dict(start=0, end=.7, text="Yes No", words=words)], [])
        self.assertEqual([c["speaker"] for c in cues], ["A", "B"])


class FrameTests(unittest.TestCase):
    def test_reviewed_transitions_and_notes(self):
        times = [0, 1/30, 2/30, .1, .14]
        events = [dict(t=0, end=.066667, title="开场", desc="树影淡出"),
                  dict(t=.066667, end=.14, title="结尾", desc="白纸淡入", transition="叠化")]
        cuts, targets = reviewed_cuts(times, events)
        self.assertIn("frames/cut001_head.jpg", targets[2])
        self.assertEqual(cuts[1]["start"], .066667)
        self.assertIn("树影淡出", storyboard_markdown(cuts))
        with tempfile.TemporaryDirectory() as tmp:
            report = Path(tmp)
            (report / "timeline.json").write_text(json.dumps(dict(events=events)), encoding="utf8")
            (report / "cuts.json").write_text(json.dumps(dict(cuts=cuts, duration=.14)), encoding="utf8")
            (report / "frames").mkdir()
            for cut in cuts:
                for name in cut["frames"]:
                    Image.new("RGB", (8, 8)).save(report / name)
            (report / "cuts.md").write_text(storyboard_markdown(cuts), encoding="utf8")
            self.assertEqual(validate_storyboard(report), 2)
            cuts[1].pop("desc")
            (report / "cuts.json").write_text(json.dumps(dict(cuts=cuts, duration=.14)), encoding="utf8")
            with self.assertRaises(ValueError):
                validate_storyboard(report)
        with self.assertRaises(ValueError):
            reviewed_cuts(times, events + events)

    def test_variable_rate_and_single_frame(self):
        cuts, targets = plan_cuts([0, .02, .11, .12, .9, 1], [0, 1, 4, 5])
        self.assertEqual(cuts[0]["frame_times"], [0, 0, 0])
        self.assertEqual(cuts[1]["frame_times"], [.02, .12, .12])
        self.assertEqual(len(targets[4]), 3)
        for cut in cuts:
            self.assertTrue(all(cut["start"] <= t < cut["end"] for t in cut["frame_times"]))

    def test_reference_frame_matches_shot(self):
        video = str(SKILL / "tests/fixtures/sample.mp4")
        times, bounds = scan(video, 27)
        cuts, targets = plan_cuts(times, bounds)
        self.assertEqual(len(cuts), 3)
        with tempfile.TemporaryDirectory() as tmp:
            save_frames(video, tmp, targets)
            expected = {t: name for c in cuts for t, name in zip(c["frame_times"], c["frames"])}
            self.assertEqual([c["start"] for c in cuts], [0, 1, 2])
            with av.open(video) as src:
                for frame in src.decode(video=0):
                    name = expected.pop(frame.time, None)
                    if name:
                        with Image.open(Path(tmp) / name) as jpeg:
                            encoded = io.BytesIO()
                            frame.to_image().save(encoded, format="JPEG", quality=92)
                            with Image.open(encoded) as reference:
                                self.assertEqual(reference.tobytes(), jpeg.tobytes())
            self.assertFalse(expected)


if __name__ == "__main__":
    unittest.main()
