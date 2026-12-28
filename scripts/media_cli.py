"""Shared CLI options and media paths for workspace and single-file commands."""
import argparse
import json
import math
from pathlib import Path
import subprocess
import sys

from runtime_paths import MODELS, SKILL_ROOT, WORKSPACE


def parser(description, output=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=description)
    if output:
        ap.set_defaults(dataset=output)
        ap.add_argument("media", type=Path)
        ap.add_argument("-o", "--out", type=Path, help=f"默认 <媒体名>_{output}.json")
    return ap


def media_paths(args):
    media = args.media.absolute()
    if not media.is_file():
        sys.exit(f"not found: {media}")
    out = args.out.absolute() if args.out else media.with_name(f"{media.stem}_{args.dataset}.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    return media, out


def write_json(path, data, indent=1):
    with path.open("w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=indent)


def speaker_count(value):
    count = int(value)
    if count < 0:
        raise argparse.ArgumentTypeError("人数必须是非负整数")
    return count


def subtitle_options(ap):
    ap.add_argument("--model", default="large-v3", help="默认 large-v3")
    ap.add_argument("--backend", choices=["auto", "faster", "whisperx"], default="auto")
    ap.add_argument("--lang", help="zh / ja / en 等，默认自动")
    ap.add_argument("--speakers", type=speaker_count, help="默认自动识别，0 关闭，正数指定人数")
    ap.add_argument("--singing", "--mv", dest="mv", action="store_true", help="适配连续演唱，关闭 faster-whisper 的对白 VAD，保留说话人设置")
    ap.add_argument("--lyrics", help="导入同步 LRC，跳过语音识别")


def sh(cmd):
    return subprocess.run(cmd, capture_output=True)


def duration_of(media):
    result = sh(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                 "-of", "csv=p=0", media])
    try:
        return float(result.stdout)
    except ValueError:
        return None


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read_object(path):
    data = Path(path).read_text(encoding="utf-8-sig")
    return obj(json.loads(data), Path(path).name)


def obj(value, key):
    require(isinstance(value, dict), f"{key} 应为对象")
    return value


def array(value, key):
    require(isinstance(value, list), f"{key} 应为数组")
    return value


def title(value, key):
    require(isinstance(value, str) and value.strip(), f"{key} 应为非空字符串")
    return value.strip()


def number(value, key, minimum=0):
    require(type(value) in (float, int) and math.isfinite(value) and value >= minimum,
            f"{key} 应为不小于 {minimum} 的有限数字")
    return value


def span(row, key, start="start", end="end", duration=None):
    obj(row, key)
    a = number(row.get(start), f"{key}.{start}")
    b = number(row.get(end), f"{key}.{end}")
    require(a < b, f"{key} 结束必须晚于开始")
    if duration is not None:
        require(b <= duration + .05, f"{key}.{end} 超过媒体时长")
    return a, b
