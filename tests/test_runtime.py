"""Isolated checks for shared storage and reinstalling the skill."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from runtime_paths import DEFAULT_PORT, WORKSPACE, prepare, preview_port


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.root = self.base / "skill"
        self.root.mkdir()
        self.home = self.base / "共享数据"

    def test_replaced_install_restores_links_and_shares_files(self):
        self.assertEqual(WORKSPACE, Path.home() / ".video-analyzer-skill/workspace")
        prepare(self.root, self.home)
        self.assertEqual(preview_port(self.home / "config.json"), DEFAULT_PORT)
        (self.home / ".venv").mkdir()
        (self.home / ".venv/pyvenv.cfg").touch()
        (self.home / "config.json").write_text('{"preview_port": 18220}', encoding="utf8")
        prepare(self.root, self.home)
        other = self.base / "other"
        other.mkdir()
        for name in ("models", "workspace", ".venv"):
            link = self.root / name
            self.assertTrue(link.samefile(self.home / name))
            (link / "marker").write_text("keep")
            if link.is_symlink():
                link.unlink()
            else:
                link.rmdir()  # Windows junction
            self.assertTrue((self.home / name / "marker").is_file())
        prepare(other, self.home)
        prepare(self.root, self.home)
        for name in ("models", "workspace", ".venv"):
            self.assertTrue((self.root / name).samefile(other / name))
            self.assertEqual((self.root / name / "marker").read_text(), "keep")
        self.assertEqual(preview_port(self.home / "config.json"), 18220)

    def test_rename_reuses_existing_data_and_links(self):
        old = self.base / ".ai-video-analyzer"
        new = self.base / ".video-analyzer-skill"
        prepare(self.root, old)
        (old / "workspace/marker").write_text("keep")
        (old / "config.json").write_text('{"preview_port": 18220}')
        prepare(self.root, new)
        prepare(self.root, new)
        self.assertTrue((new / "models").samefile(self.root / "models"))
        self.assertEqual((new / "workspace/marker").read_text(), "keep")
        self.assertEqual(preview_port(new / "config.json"), 18220)

    def test_real_directory_is_never_replaced(self):
        old = self.root / "workspace"
        old.mkdir()
        (old / "report.json").write_text("keep")
        with self.assertRaisesRegex(SystemExit, "迁移"):
            prepare(self.root, self.home)
        self.assertEqual((old / "report.json").read_text(), "keep")
        self.assertFalse(old.samefile(self.home / "workspace"))

    def test_bad_config_is_not_rewritten(self):
        path = self.base / "config.json"
        for value in [0, True, "80", 65536]:
            data = json.dumps({"preview_port": value})
            path.write_text(data)
            with self.assertRaisesRegex(SystemExit, "preview_port"):
                preview_port(path)
            self.assertEqual(path.read_text(), data)

    def test_cannot_store_data_in_installation(self):
        with self.assertRaises(SystemExit):
            prepare(self.root, self.root / "data")
        self.assertFalse((self.root / "data").exists())
