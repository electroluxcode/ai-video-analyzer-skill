"""Run an AI Video Analyzer Skill command using the shared Python environment."""
import argparse
import os
import subprocess
import sys

from scripts.runtime_paths import HOME, SKILL_ROOT, VENV, link_directory, prepare

COMMANDS = ("init_workspace", "extract_cuts", "extract_subtitles", "extract_pitch", "preview")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", nargs="?", choices=COMMANDS, help="省略命令时仅准备环境")
    parser.add_argument("args", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    prepare()
    env = dict(os.environ, UV_PROJECT_ENVIRONMENT=str(VENV))
    env.pop("VIRTUAL_ENV", None)
    try:
        sync = subprocess.run(["uv", "sync", "--locked", "--python", "3.11"], cwd=SKILL_ROOT, env=env)
    except FileNotFoundError:
        parser.error("请先安装 uv")
    if sync.returncode:
        return sync.returncode
    if not os.path.lexists(SKILL_ROOT / ".venv"):
        link_directory(SKILL_ROOT / ".venv", VENV)
    if not args.command:
        print(f"运行数据目录 {HOME}")
        return 0
    python = VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    script = SKILL_ROOT / "scripts" / (args.command + ".py")
    return subprocess.call([str(python), str(script), *args.args], env=env)


if __name__ == "__main__":
    sys.exit(main())
