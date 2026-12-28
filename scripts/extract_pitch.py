"""定位原片留白和分离人声轨的停顿，保留音高数据供选查。"""
import shutil
import subprocess
import sys
import math
import re
from pathlib import Path
from tempfile import TemporaryDirectory

from separation import extract_stems
from media_cli import (array, duration_of, media_paths, number, obj, parser, read_object, require,
                       sh, span, title, write_json)


TRACKS = {"vocals": "人声", "music": "配乐", "effects": "音效"}


def stem_options(ap):
    ap.add_argument("--stems", choices=("auto", "on", "off", "reuse"), default="auto",
                    help="工作区默认用本地 ONNX Runtime 分轨，on 强制成功，off 关闭，reuse 复用 report/stems")


def separate(media, report, mode):
    """Only publish complete, aligned vocal and backing tracks."""
    if mode == "off":
        return {}
    dest = report / "stems"
    if mode == "reuse":
        return {k: dest / f"{k}.wav" for k in TRACKS if k != "effects" or (dest / "effects.wav").is_file()}
    try:
        with TemporaryDirectory() as tmp:
            result = extract_stems(media, tmp)
            require(result.get("ok"), result.get("reason") or "未生成分轨")
            sources = {k: Path(tmp) / "stems" / f"{k}.wav" for k in TRACKS if k in result}
            require({"vocals", "music"} <= sources.keys(), "缺少人声或配乐")
            duration = duration_of(media)
            for src in sources.values():
                require(src.is_file() and abs((duration_of(src) or 0) - duration) <= .15, f"{src.name} 分轨时长不符")
            dest.mkdir(exist_ok=True)
            for src in sources.values():
                shutil.copyfile(src, dest / src.name)
            return {k: dest / src.name for k, src in sources.items()}
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as e:
        if mode == "on":
            raise SystemExit(f"分轨失败，请检查 ONNX 模型与 ffmpeg。{e}")
        print(f"[分轨] 无法分离，保留原片分析。{e}", file=sys.stderr)
        return {}


def accents(path, track, duration):
    """Spectral onsets are candidates, not confirmed SFX or musical beats."""
    import librosa
    import numpy as np

    y, sr = librosa.load(path, sr=16000, mono=True)
    if track == "effects" and len(y):
        # Suppress weak leakage, especially on a nearly silent effects stem.
        from scipy.signal import find_peaks
        rms = librosa.feature.rms(y=y, frame_length=800, hop_length=320)[0]
        peaks, _ = find_peaks(rms, height=max(.001, .15 * float(rms.max())), distance=20, prominence=.0006)
        return [dict(t=round(float(i)*.02, 3), track=track) for i in peaks if i*.02 < duration]
    if not len(y) or np.max(np.abs(y)) < .003:
        return []
    strength = librosa.onset.onset_strength(y=y, sr=sr, hop_length=256)
    peaks = librosa.onset.onset_detect(onset_envelope=strength, sr=sr, hop_length=256, wait=12)
    picks = []
    for i in sorted(peaks, key=lambda i: -strength[i]):
        t = round(i * .016, 3)
        if t < duration and strength[i] >= 1 and all(abs(t - p["t"]) > .5 for p in picks):
            picks.append(dict(t=float(t), track=track))
        if len(picks) >= min(60, max(3, math.ceil(duration / 2))):
            break
    return picks


def waveform(path):
    """Compact, shared-scale preview. Never amplify the audio itself."""
    import numpy as np

    result = sh(["ffmpeg", "-v", "error", "-i", path, "-map", "0:a:0", "-ac", "1",
                 "-ar", "16000", "-f", "s16le", "-"])
    require(not result.returncode and result.stdout, f"无法读取试听波形 {path.name}")
    samples = np.frombuffer(result.stdout, dtype="<i2")
    # A single scale across the mix and stems preserves near-silence.
    levels = [np.sqrt(np.mean(np.square(chunk / 32768))) for chunk in np.array_split(samples, min(192, len(samples)))]
    return dict(bars=[round(100 * math.sqrt(v)) for v in levels], quiet=bool(max(levels) < .005))


def check_tracks(edits, report, duration):
    tracks = obj(edits.get("tracks", {}), "edits.tracks")
    if tracks:
        require({"vocals", "music"} <= tracks.keys(), "分轨必须同时有人声和配乐")
    for name, rel in tracks.items():
        require(name in TRACKS and rel == f"stems/{name}.wav", "分轨路径无效")
        path = report / rel
        require(path.is_file() and abs((duration_of(path) or 0)-duration) <= .15, f"分轨缺失或时长不符 {rel}")
    if "waveforms" in edits:
        waves = obj(edits["waveforms"], "edits.waveforms")
        require(set(waves) == {"original", *tracks}, "试听波形与音轨不匹配")
        for k, wave in waves.items():
            values = array(obj(wave, k).get("bars"), k + ".bars")
            require(0 < len(values) <= 192 and all(type(v) is int and 0 <= v <= 100 for v in values)
                    and type(wave.get("quiet")) is bool, f"{k} 试听波形无效")
    prev = 0
    for a in array(edits.get("accents", []), "edits.accents"):
        t = number(obj(a, "accent").get("t"), "accent.t")
        require(prev <= t < duration and a.get("track") in tracks, "声画候选时间或轨道无效")
        prev = t


def check_pitch(data, duration):
    for key in ("sr", "hop"):
        require(type(data.get(key)) is int and data[key] > 0, f"{key} 应为正整数")
    prev = -1
    for i, p in enumerate(array(data.get("pitch"), "pitch")):
        key = f"pitch[{i}]"
        t = number(obj(p, key).get("t"), key + ".t")
        require(prev < t <= duration + .05, f"{key}.t 越界或倒序")
        prev = t
        require(number(p.get("hz"), key + ".hz") > 0, f"{key}.hz 应为正数")
        number(p.get("midi"), key + ".midi", -math.inf)
    if "edits" not in data:  # Older workspaces contain pitch only.
        return
    edits = obj(data["edits"], "edits")
    title(edits.get("source"), "edits.source")
    if edits.get("vocals") is not None:
        title(edits["vocals"], "edits.vocals")
    require(number(edits.get("minimum"), "edits.minimum") > 0, "最短停顿必须大于零")
    prev = 0
    for i, item in enumerate(array(edits.get("events"), "edits.events")):
        key = f"edits.events[{i}]"
        start, end = span(item, key, duration=duration)
        require(prev <= start and end-start >= edits["minimum"]-.002, f"{key} 顺序或时长不符")
        prev = start
        title(item.get("label"), key + ".label")
        require(item.get("track") in ("original", "vocals", "subtitles"), f"{key} 轨道无效")
        require(item["track"] != "vocals" or edits.get("vocals"), f"{key} 缺少人声轨")


def gaps(path, minimum, vocals=False):
    # Keep each track's real end. A shorter stem says nothing about the remaining video.
    level = -40 if vocals else -50
    r = sh(["ffmpeg", "-nostats", "-hide_banner", "-i", path, "-map", "0:a:0", "-af",
            f"silencedetect=noise={level}dB:d={minimum}", "-f", "null", "-"])
    log = r.stderr.decode("utf-8", "replace")
    require(not r.returncode, log[-500:])
    for a, b in re.findall(r"silence_start: (\S+).*?silence_end: (\S+)", log, re.S):
        yield max(0, float(a)), float(b)


def edit_points(media, duration, vocals=None, subtitles=None, minimum=None):
    minimum = minimum if minimum is not None else (.25 if duration <= 15 else .5)
    require(math.isfinite(minimum) and minimum > 0, "最短停顿必须为正数")
    events = []

    def add(a, b, track, label):
        a, b = round(a, 3), round(min(b, duration), 3)
        if b <= a or b-a < minimum-.001:
            return
        if track != "original" and any(e["track"] == "original" and e["start"] <= a+.05
                                       and e["end"] >= b-.05 for e in events):
            return
        events.append(dict(start=a, end=b, track=track, label=label))

    for a, b in gaps(media, minimum):
        head, tail = a < .02, b >= duration-.05
        label = ("全片近静音" if head else "片尾留白") if tail else ("片头留白" if head else "片中停顿")
        add(a, b, "original", label)
    if vocals:
        for a, b in gaps(vocals, minimum, vocals=True):
            add(a, b, "vocals", "人声进入前" if a < .02 else "人声停顿")
    elif subtitles and subtitles.is_file():
        # Subtitle gaps may contain background sound or untranscribed speech.
        last = None
        for cue in read_object(subtitles)["segments"]:
            if last is not None:
                add(last, cue["start"], "subtitles", "字幕空档")
            last = max(last or 0, cue["end"])
    return dict(source=media.name, vocals=vocals.name if vocals else None, minimum=minimum,
                events=sorted(events, key=lambda e: e["start"]))


def audio_markdown(edits):
    rows = edits["events"]
    lines = ["# 剪辑参考", "", f"{edits['source']} · 最短停顿 {edits['minimum']:g} 秒", ""]
    if edits.get("tracks"):
        lines.extend([f"[{TRACKS[k]}]({path})" for k, path in edits["tracks"].items()])
        lines += ["", "分离音轨可能串音。以下为声音突出的候选位置，是否与动作、花字或转场同步需对照原片。", ""]
        for k in edits["tracks"]:
            points = [f"{a['t']:.3f}s" for a in edits["accents"] if a["track"] == k]
            if points:
                lines.append(TRACKS[k] + "　" + "、".join(points))
        lines.append("")
    if edits["vocals"]:
        lines.append(f"人声轨 {edits['vocals']} 的停顿处可能仍有伴奏，可试听后安排转场。")
    if any(e["track"] == "subtitles" for e in rows):
        lines.append("字幕空档仅表示两句字幕之间没有文字，需试听确认。")
    if rows:
        lines += ["", "| 区间（秒） | 长度 | 类型 |", "|---|---|---|"]
        lines += [f"| {e['start']:.3f} – {e['end']:.3f} | {e['end']-e['start']:.2f} 秒 | {e['label']} |"
                  for e in rows]
    else:
        lines.append("未找到达到最短时长的停顿。")
    lines += ["", "片头片尾可能有淡入淡出，片中停顿可能是换气。剪切前请连同前后画面一起复核。"]
    return "\n".join(lines) + "\n"


def pitch_data(media, args):
    import librosa
    import numpy as np

    with TemporaryDirectory() as tmp:
        if media.suffix.lower() not in (".wav", ".flac", ".ogg"):
            wav = Path(tmp) / "audio.wav"
            r = sh(["ffmpeg", "-i", media, "-map", "0:a:0", "-vn", "-ac", "1", "-ar", str(args.sr), wav])
            if r.returncode:
                raise SystemExit("ffmpeg 提取音频失败")
            media = wav
        y, sr = librosa.load(media, sr=args.sr, mono=True)

    f0, _, _ = librosa.pyin(y, fmin=args.fmin, fmax=args.fmax, sr=sr, frame_length=2048)
    ts = librosa.times_like(f0, sr=sr, hop_length=512)
    pitch = [{"t": round(float(t), 3), "hz": round(float(h), 1),
              "midi": round(float(librosa.hz_to_midi(h)), 2)}
             for t, h in zip(ts, f0) if not np.isnan(h)]
    return dict(sr=sr, hop=512, pitch=pitch)


def main():
    ap = parser(__doc__, "pitch")
    ap.add_argument("--fmin", type=float, default=65.0, help="最低频率 Hz (默认 C2)")
    ap.add_argument("--fmax", type=float, default=1000.0)
    ap.add_argument("--sr", type=int, default=16000)
    ap.add_argument("--vocals", type=Path, help="同步人声轨，用于检测人声停顿和基频")
    ap.add_argument("--min-pause", type=float, help="最短停顿秒数，默认 0.5，15 秒内短片默认 0.25")
    ap.add_argument("--reuse-pitch", action="store_true", help="保留旧音高，只更新剪辑参考")
    stem_options(ap)
    args = ap.parse_args()
    media, out = media_paths(args)
    duration = duration_of(media)
    require(duration and duration > 0, "无法读取媒体时长")
    workspace = out.name == "pitch.json" and out.parent.name == "report"
    subtitles = out.with_name("subtitles.json") if workspace else None
    mode = args.stems
    if mode == "auto" and (not workspace or args.vocals):
        mode = "off"
    tracks = separate(media, out.parent, mode)
    track_files = {k: f"stems/{v.name}" for k, v in tracks.items()}
    check_tracks({"tracks": track_files}, out.parent, duration)
    vocals = args.vocals or tracks.get("vocals")
    edits = edit_points(media, duration, vocals, subtitles, args.min_pause)
    if tracks:
        edits["tracks"] = track_files
        edits["waveforms"] = {k: waveform(path) for k, path in {"original": media, **tracks}.items()}
        edits["accents"] = sorted([a for k, v in tracks.items() if k != "vocals"
                                   for a in accents(v, k, duration)], key=lambda a: a["t"])
    if args.reuse_pitch:
        data = read_object(out)
        old = data.get("edits", data.get("mix", {}))
        require(old.get("source", media.name) == media.name, "原片名称变化，请重新提取音高")
        data.pop("mix", None)
    else:
        data = pitch_data(vocals or media, args)
    data["edits"] = edits
    check_pitch(data, duration)
    md = out.with_name("audio.md") if workspace else out.with_suffix(".md")
    tmp = out.with_suffix(".json.tmp")
    write_json(tmp, data, indent=None)
    tmp.replace(out)
    md.write_text(audio_markdown(edits), encoding="utf-8")
    print(f"done: {out} | {md}")


if __name__ == "__main__":
    main()
