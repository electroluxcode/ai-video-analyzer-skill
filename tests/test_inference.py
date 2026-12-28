"""Exercise model selection, incremental drafts and the cache without network access."""
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from separation import stems
import extract_subtitles
import vision
from vision import messages, model_directory


class ModelPaths(unittest.TestCase):
    def test_models_share_user_storage(self):
        models = Path.home() / ".video-analyzer-skill/models"
        with patch.dict(os.environ, VIDEO_ANALYZE_AUDIO_MODELS=""):
            self.assertEqual(stems.models_dir(), models / "audio")
        self.assertEqual(vision.MODELS, models)
        self.assertEqual(extract_subtitles.MODELS, models)

    def test_whisper_weights_download_once_and_reuse_offline(self):
        def populate(name, output_dir):
            for filename in ("config.json", "model.bin", "tokenizer.json",
                             "preprocessor_config.json", "vocabulary.json"):
                (Path(output_dir) / filename).write_bytes(b"test")

        download = Mock(side_effect=populate)
        with tempfile.TemporaryDirectory() as tmp, patch("extract_subtitles.MODELS", Path(tmp)), \
                patch.dict(sys.modules, faster_whisper=Mock(download_model=download)):
            path = Path(tmp) / "asr/faster-whisper-large-v3"
            path.mkdir(parents=True)
            (path / "model.bin").touch()
            for name in ("large-v3", "large-v3", "large", "Systran/faster-whisper-large-v3"):
                self.assertEqual(extract_subtitles.whisper_model_path(name), str(path))
            download.assert_called_once_with("large-v3", output_dir=str(path))

    def test_whisper_custom_directory_and_repo(self):
        download = Mock()
        with tempfile.TemporaryDirectory() as tmp, patch("extract_subtitles.MODELS", Path(tmp)), \
                patch.dict(sys.modules, faster_whisper=Mock(download_model=download)):
            self.assertEqual(extract_subtitles.whisper_model_path(tmp), str(Path(tmp).resolve()))
            download.assert_not_called()
            path = Path(tmp) / "asr/repos/team/custom"
            with self.assertRaisesRegex(FileNotFoundError, "模型文件不完整"):
                extract_subtitles.whisper_model_path("team/custom")
            download.assert_called_once_with("team/custom", output_dir=str(path))
            with self.assertRaises(ValueError):
                extract_subtitles.whisper_model_path("../nonexistent-weights")

    def test_speaker_weights_use_local_cache(self):
        digest = hashlib.sha256(b"speaker").hexdigest()
        with tempfile.TemporaryDirectory() as tmp, patch("extract_subtitles.MODELS", Path(tmp)), \
                patch("extract_subtitles.urllib.request.urlopen", return_value=io.BytesIO(b"speaker")) as get:
            for _ in range(2):
                path = extract_subtitles.cached_model("diarize/model.onnx", "test", digest)
                self.assertEqual(Path(path), Path(tmp) / "speakers/diarize/model.onnx")
            get.assert_called_once()


class ModelSelection(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.root = self.home / "models/vision"
        for mock in (patch("vision.MODELS", self.root.parent),
                     patch.dict(os.environ, VIDEO_ANALYZE_VISION_MODEL="", VIDEO_ANALYZE_IMAGE_TOKEN="")):
            mock.start()
            self.addCleanup(mock.stop)

    def package(self, name):
        path = self.root / name
        path.mkdir(parents=True)
        (path / "genai_config.json").write_text("{}", encoding="utf8")
        return path

    def test_auto_selection_requires_exactly_one_package(self):
        self.assertIsNone(model_directory(allow_missing=True))
        with self.assertRaisesRegex(ValueError, "0 个模型"):
            model_directory()
        self.assertEqual(self.package("first"), model_directory())
        self.assertEqual(self.root / "first", model_directory(allow_missing=True))
        self.package("second")
        with self.assertRaisesRegex(ValueError, "2 个模型"):
            model_directory()
        with self.assertRaisesRegex(ValueError, "2 个模型"):
            model_directory(allow_missing=True)
        with self.assertRaisesRegex(ValueError, "genai_config"):
            model_directory(self.home / "missing", allow_missing=True)

    def test_cli_takes_precedence_over_env_and_cache(self):
        a = self.package("a")
        b = self.package("b")
        os.environ["VIDEO_ANALYZE_VISION_MODEL"] = str(a)
        self.assertEqual(model_directory(), a)
        self.assertEqual(model_directory(b), b)
        with self.assertRaisesRegex(ValueError, "genai_config"):
            model_directory(self.home / "missing")

    def test_template_input_counts_and_custom_markers(self):
        parts = json.loads(messages(2))[0]["content"]
        self.assertEqual([p["type"] for p in parts], ["image", "image", "text"])
        os.environ["VIDEO_ANALYZE_IMAGE_TOKEN"] = "<img_{i}>"
        self.assertTrue(json.loads(messages(2))[0]["content"].startswith("<img_1><img_2>"))
        self.assertNotIn("<img_2>", json.loads(messages(1))[0]["content"])


class AudioWeights(unittest.TestCase):
    @patch("separation.stems.urlopen")
    def test_download_checked_once_and_reused_offline(self, get):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, VIDEO_ANALYZE_AUDIO_MODELS=tmp):
            args = ("sample.onnx", "https://example.invalid", hashlib.sha256(b"ok").hexdigest(), "2 B")
            get.return_value = io.BytesIO(b"ok")
            path = stems.ensure_file(*args)
            self.assertEqual(path.read_bytes(), b"ok")
            self.assertEqual(stems.ensure_file(*args), path)
            get.assert_called_once()

    @patch("separation.stems.urlopen")
    def test_invalid_weights_never_replace_cached_file(self, get):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, VIDEO_ANALYZE_AUDIO_MODELS=tmp):
            path = Path(tmp) / "sample.onnx"
            path.write_bytes(b"existing")
            get.return_value = io.BytesIO(b"corrupt")
            with self.assertRaisesRegex(OSError, "checksum"):
                stems.ensure_file(path.name, "https://example.invalid", "invalid", "2 B")
            self.assertEqual(path.read_bytes(), b"existing")
            self.assertEqual(list(Path(tmp).iterdir()), [path])
