"""User-owned storage survives replacement of the installed skill."""
import json
import os
from pathlib import Path
import sys

SKILL_ROOT = Path(__file__).resolve().parents[1]
HOME = Path.home() / ".video-analyzer-skill"
MODELS = HOME / "models"
WORKSPACE = HOME / "workspace"
VENV = HOME / ".venv"
CONFIG = HOME / "config.json"
DEFAULT_PORT = 17862


def preview_port(path=CONFIG):
    try:
        config = json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return DEFAULT_PORT
    except ValueError as exc:
        raise SystemExit(f"{path} 的 JSON 格式有误") from exc
    port = config.get("preview_port", DEFAULT_PORT) if isinstance(config, dict) else None
    if type(port) is not int or not 1 <= port <= 65535:
        raise SystemExit(f"{path} 的 preview_port 必须是 1 到 65535 之间的整数")
    return port


def link_directory(link, target):
    """Do not replace an existing directory, even when it contains old runtime data."""
    if not os.path.lexists(link):
        try:
            if os.name == "nt":
                # A Windows directory junction works without developer mode.
                import _winapi
                _winapi.CreateJunction(str(target.resolve()), str(link))
            else:
                link.symlink_to(target.resolve(), target_is_directory=True)
        except OSError as exc:
            if not os.path.lexists(link):
                print(f"无法创建 {link}，请使用 {target}（{exc}）", file=sys.stderr)
                return
    if not link.is_dir() or not link.samefile(target):
        message = f"{link} 已存在，已保留原内容。当前数据目录为 {target}"
        if link.name == ".venv":
            print(message, file=sys.stderr)
        else:
            raise SystemExit(message + "。请先核对并迁移旧数据，避免读写不同项目。")


def prepare(root=SKILL_ROOT, home=HOME):
    # Preserve existing virtualenv paths and avoid copying the model cache on upgrade.
    previous = home.with_name(".ai-video-analyzer")
    if home.name == HOME.name and not os.path.lexists(home) and previous.is_dir():
        if previous.resolve().is_relative_to(root.resolve()):
            raise SystemExit("运行数据必须保存在 Skill 目录之外")
        link_directory(home, previous)
        if not home.is_dir():
            raise SystemExit(f"无法连接已有数据目录 {previous}，请检查 {home}")
    if home.resolve().is_relative_to(root.resolve()):
        raise SystemExit("运行数据必须保存在 Skill 目录之外")
    home.mkdir(parents=True, exist_ok=True)
    try:
        with (home / "config.json").open("x", encoding="utf-8") as stream:
            json.dump({"preview_port": DEFAULT_PORT}, stream, indent=2)
            stream.write("\n")
    except FileExistsError:
        pass
    for name in ("models", "workspace"):
        target = home / name
        target.mkdir(exist_ok=True)
        link_directory(root / name, target)
    if (home / ".venv/pyvenv.cfg").is_file():
        link_directory(root / ".venv", home / ".venv")
