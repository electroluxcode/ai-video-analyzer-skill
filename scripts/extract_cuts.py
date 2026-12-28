"""检测镜头或按 timeline.json 抽取首、中、尾帧，输出带时间戳的分镜。"""
import json
import math
import re
from bisect import bisect_left
from pathlib import Path
from tempfile import TemporaryDirectory

import av
from PIL import Image

from vision import VisionModel, image_bytes, model_directory
from media_cli import (array, duration_of, media_paths, number, obj, parser, read_object,
                       require, sh, span, title, write_json)


def detect_ffmpeg(video):
    r = sh(["ffmpeg", "-i", video, "-vf", "select='gt(scene,0.3)',showinfo", "-f", "null", "-"])
    return [float(t) for t in re.findall(rb"showinfo[^\n]*?pts_time:\s*([-+.\deE]+)", r.stderr)]


def scan(video, threshold):
    """Detect changes by frame index, then map them to presentation timestamps."""
    try:
        from scenedetect import ContentDetector, FrameTimecode
        detector = ContentDetector(threshold=threshold) if threshold is not None else None
    except ImportError:
        detector = None

    times, changes = [], []
    with av.open(video) as src:
        stream = src.streams.video[0]
        rate = float(stream.average_rate or 25)
        origin = (src.start_time or 0) / av.time_base
        # A trimmed MP4 can retain trailing reference frames outside its edit list.
        stop = ((stream.start_time or 0) + stream.duration) * float(stream.time_base) - origin if stream.duration else None
        stream.thread_type = "AUTO"
        for index, frame in enumerate(src.decode(stream)):
            t = frame.time - origin if frame.time is not None else index / rate
            if stop and t >= stop:
                break
            times.append(max(0, t))
            frame_end = times[-1] + (float(frame.duration * frame.time_base) or 1 / rate)
            if detector:
                scale = min(1, 480 / frame.width)
                img = frame.to_ndarray(width=int(frame.width * scale),
                                       height=int(frame.height * scale), format="bgr24")
                tc = FrameTimecode(index, fps=rate)
                changes.extend(c.frame_num for c in detector.process_frame(tc, img))
        if not times:
            raise ValueError("视频没有可解码的帧")
        if detector:
            changes.extend(c.frame_num for c in detector.post_process(tc))
        elif threshold is not None:
            changes = [bisect_left(times, t - 1e-5) for t in detect_ffmpeg(video)]
        times.append(min(stop, frame_end) if stop else frame_end)

    # Duplicate PTS cannot define separate, seekable cuts.
    bounds = [0] + sorted({i for i in changes if 0 < i < len(times)-1
                           and times[i] > times[i-1]}) + [len(times)-1]
    return times, bounds


def timestamp(t):
    # Rounding a boundary down may display the previous frame when seeking.
    return math.ceil(t * 1e6) / 1e6


def plan_cuts(times, bounds, frames=True):
    cuts, targets = [], {}
    for n, (lo, hi) in enumerate(zip(bounds, bounds[1:])):
        a, b = timestamp(times[lo]), timestamp(times[hi])
        cut = dict(n=n, start=a, end=b, dur=round(b - a, 6))
        cuts.append(cut)
        if frames:
            cut.update(frames=[], frame_times=[])
            mid = (times[lo] + times[hi]) / 2
            index = bisect_left(times, mid, lo, hi)
            if index == hi or (index > lo and mid - times[index-1] < times[index] - mid):
                index -= 1
            for tag, idx in (("head", lo), ("mid", index), ("tail", hi-1)):
                name = f"frames/cut{n:03d}_{tag}.jpg"
                targets.setdefault(idx, []).append(name)
                cut["frames"].append(name)
                cut["frame_times"].append(timestamp(times[idx]))
    return cuts, targets


ANALYSIS = {"role": "叙事作用", "source": "画面来源", "subjects": "角色、场景与道具",
            "design": "视觉设计", "graphics": "字幕、花字与贴纸", "rhythm": "剪辑节奏", "sound": "声画关系"}


def motion_pair(prev, curr):
    """Estimate global motion only with spatially distributed, agreeing features."""
    import cv2
    import numpy as np

    pts = cv2.goodFeaturesToTrack(prev, 100, .015, 5)
    if pts is None or len(pts) < 8:
        return None
    nxt, ok, err = cv2.calcOpticalFlowPyrLK(prev, curr, pts, None, maxLevel=2)
    good = ((ok > 0) & (err < 15)).ravel()
    if good.sum() < 8:
        return None
    mat, mask = cv2.estimateAffinePartial2D(pts[good], nxt[good], ransacReprojThreshold=1.5)
    if mat is None or mask.mean() < .65:
        return None
    spread = np.ptp(pts[good][mask.ravel() > 0, 0], axis=0)
    if spread[0] < 65 or spread[1] < 30:
        return None
    scale = np.hypot(*mat[:, 0])
    dx, dy = mat @ [96, 54, 1] - [96, 54]
    if abs(scale - 1) > .006:
        return "画面推近" if scale > 1 else "画面拉远"
    if max(abs(dx), abs(dy)) < .9:
        return "画面较稳"
    return ("画面右移" if dx > 0 else "画面左移") if abs(dx) > abs(dy) else ("画面下移" if dy > 0 else "画面上移")


def enrich(video, times, cuts, targets):
    """Sample at up to 8 Hz inside each shot. Extra frames never change its boundaries."""
    import cv2
    from collections import Counter

    with av.open(video) as src:
        stream = src.streams.video[0]
        stream.thread_type = "AUTO"
        frames = enumerate(src.decode(stream))
        for cut in cuts:
            prev, last, changes, votes = None, -1., [], Counter()
            stop = bisect_left(times, cut["end"] - 1e-6)
            for i, frame in frames:
                t = timestamp(times[i])
                if t - last >= .12:
                    cur = frame.to_ndarray(width=192, height=108, format="gray")
                    if prev is not None:
                        delta = float(cv2.absdiff(prev, cur).mean())
                        changes.append((delta, i, t))
                        if delta < 45:
                            vote = motion_pair(prev, cur)
                            if vote:
                                votes[vote] += 1
                    prev, last = cur, t
                if i+1 >= stop:
                    break
            label, count = votes.most_common(1)[0] if votes else ("", 0)
            cut["motion"] = label if count >= max(2, len(changes)*.4, sum(votes.values())*.55) else "全局运动不明确"
            picked = []
            spacing = max(.32, min(1., cut["dur"] / 8))
            for score, i, t in sorted(changes, reverse=True):
                if score < 3 or len(picked) >= 3:
                    break
                if min(abs(t-s) for s in cut["frame_times"] + picked) >= spacing:
                    picked.append(t)
            cut["keyframes"] = []
            for j, t in enumerate(sorted(picked)):
                name = f"frames/cut{cut['n']:03d}_key{j}.jpg"
                cut["keyframes"].append(dict(t=t, frame=name))
                targets.setdefault(bisect_left(times, t-1e-6), []).append(name)


def shot_text(row, key):
    """One contract for model replies, timeline entries and published previews."""
    obj(row, key)
    for field in ("title", "desc"):
        value = title(row.get(field), f"{key}.{field}")
        require(not re.search(r"TODO|待补|待填写|待生成|^(?:待定|待核对|待描述|暂无(?:说明)?|placeholder|N/?A|无|略|同上|镜头\s*\d+)$", value, re.I)
                and re.search(r"[^\W_]", value), f"{key}.{field} 不能是占位符")
    require(row["title"].strip() != row["desc"].strip(), f"{key}.desc 不能重复标题")
    if "analysis" in row:
        notes = obj(row["analysis"], key + ".analysis")
        for field in ANALYSIS:
            value = title(notes.get(field), f"{key}.analysis.{field}")
            require(not re.search("TODO|待填写|待补充", value, re.I), f"{key}.analysis.{field} 不能是占位符")
    if "transition" in row:
        title(row["transition"], f"{key}.transition")


def reviewed_cuts(times, events, frames=True):
    """Place reviewed starts on the first displayed frame at/after each edit."""
    bounds = []
    for n, event in enumerate(array(events, "events"), 1):
        key = f"镜头 {n}"
        shot_text(event, key)
        t, _ = span(event, key, "t", "end")
        # A saved microsecond timestamp can be slightly above the exact PTS.
        i = bisect_left(times, t - 0.000001)
        if not math.isfinite(t) or t < 0 or i >= len(times)-1 or (bounds and i <= bounds[-1]):
            raise ValueError(f"切点越界或重复 {t}")
        bounds.append(i)
    if not bounds or bounds[0] != 0:
        raise ValueError("时间轴必须从首帧开始")
    cuts, targets = plan_cuts(times, bounds + [len(times)-1], frames)
    for cut, event in zip(cuts, events):
        if abs(event["t"] - cut["start"]) > 1e-6 or abs(event["end"] - cut["end"]) > 1e-6:
            raise ValueError(f"镜头时间与成片帧边界不一致 {event['title']}")
        cut.update(title=event["title"], desc=event["desc"])
        if "analysis" in event:
            cut["analysis"] = event["analysis"]
        if event.get("transition"):
            cut["transition"] = event["transition"]
    return cuts, targets


def storyboard_markdown(cuts, model=None):
    def stamp(t):
        m, cs = divmod(round(t * 100), 6000)
        return f"{m:02d}:{cs / 100:05.2f}"

    lines = ["# 分镜时间轴", "", f"共 {len(cuts)} 镜。时间按视频显示帧标注，转场归入下一镜。", ""]
    if model:
        lines.extend([f"模型初稿 · {model} · 待逐镜复核", ""])
    for i, c in enumerate(cuts, 1):
        lines.extend([f"## {i:02d}　{c['title']}", "",
                      f"**{stamp(c['start'])} – {stamp(c['end'])}**　·　{c['dur']:.2f} 秒", ""])
        if c.get("transition"):
            lines.extend([f"入镜方式　{c['transition']}", ""])
        lines.extend([c["desc"], ""])
        if c.get("motion"):
            lines += [f"光流估计　{c['motion']}", ""]
        if c.get("analysis"):
            lines.extend(f"- {label}　{c['analysis'][k]}" for k, label in ANALYSIS.items())
            lines.append("")
        if c.get("frames"):
            lines.extend([f"![{c['title']}]({c['frames'][1]})", ""])
    return "\n".join(lines)


def save_frames(video, outdir, targets):
    # Decode in presentation order. The JPEG and timestamp refer to the same
    # decoded frame even for VFR, B-frames and one-frame shots.
    (Path(outdir) / "frames").mkdir(exist_ok=True)
    with av.open(video) as src:
        src.streams.video[0].thread_type = "AUTO"
        for i, frame in enumerate(src.decode(video=0)):
            if i not in targets:
                continue
            image = frame.to_image()
            if frame.rotation:
                image = image.rotate(frame.rotation, expand=True)
            for name in targets.pop(i):
                image.save(Path(outdir) / name, quality=92)
    if targets:
        raise RuntimeError("抽帧时未读到目标帧")


def frame_path(report, name):
    path = (Path(report) / title(name, "frames")).resolve()
    require(path.parent == Path(report).resolve() / "frames" and path.suffix.lower() in (".jpg", ".jpeg"),
            f"帧图路径必须位于 report/frames 下 {name}")
    return path


def check_cuts(data, report, duration, strict=False):
    total = number(data.get("duration"), "cuts.duration")
    require(total > 0 and abs(total - duration) <= .05, "cuts.duration 与项目时长不一致")
    cuts = array(data.get("cuts"), "cuts")
    require(cuts, "没有镜头")
    prev = None
    for i, cut in enumerate(cuts):
        k = f"cuts[{i}]"
        a, b = span(cut, k, duration=duration)
        require(type(cut.get("n")) is int and cut["n"] == i, f"{k}.n 应为 {i}")
        require(prev is None or prev == a, f"{k}.start 与上一镜不连续")
        prev = b
        require(abs(number(cut.get("dur"), k + ".dur") - (b-a)) <= 1e-6, f"{k}.dur 与区间不符")
        if strict or "frames" in cut or "frame_times" in cut:
            frames = array(cut.get("frames"), k + ".frames")
            require(len(frames) == 3, f"{k}.frames 需要首、中、尾三帧")
            if strict or "frame_times" in cut:
                times = array(cut.get("frame_times"), k + ".frame_times")
                require(len(times) == 3 and all(a <= number(t, k + ".frame_times") < b for t in times)
                        and times == sorted(times) and times[0] == a, f"{k}.frame_times 数量、顺序或区间错误")
            if "motion" in cut:
                title(cut["motion"], k + ".motion")
            extra = []
            t = a
            for row in array(cut.get("keyframes", []), k + ".keyframes"):
                point = number(obj(row, k).get("t"), k + ".keyframes.t")
                require(t < point < b and point not in cut.get("frame_times", []), k + ".keyframes 时间重复或越界")
                t = point
                extra.append(title(row.get("frame"), k + ".keyframes.frame"))
            paths = [frame_path(report, name) for name in frames + extra]
            require(len(set(paths)) == len(paths), k + " 帧图路径重复")
            for path in paths:
                with Image.open(path) as im:
                    require(im.format == "JPEG", f"{k} 无效 JPEG {path.name}")
                    im.load()
    return cuts


def draft_model(timeline):
    # Older reviewed timelines predate the model and reviewed fields.
    if "model" not in timeline and "reviewed" not in timeline:
        return None
    require(type(timeline.get("reviewed")) is bool, "timeline.reviewed 应为布尔值")
    if not timeline["reviewed"]:
        return title(timeline.get("model"), "timeline.model")


def validate_storyboard(report, video=None, verify_frames=False, project_duration=None):
    report = Path(report)
    data = read_object(report / "cuts.json")
    timeline = read_object(report / "timeline.json")
    if video is not None:
        require(timeline.get("video") == Path(video).name, "timeline.video 与原片不一致")
    duration = number(data.get("duration"), "cuts.duration")
    cuts = check_cuts(data, report, project_duration if project_duration is not None else duration,
                      strict=True)
    events = array(timeline.get("events"), "events")
    require(len(events) == len(cuts), "时间轴与镜头数量不一致")
    for i, (event, cut) in enumerate(zip(events, cuts)):
        k = f"events[{i}]"
        a, b = span(event, k, "t", "end")
        require(abs(a-cut["start"]) <= 1e-6 and abs(b-cut["end"]) <= 1e-6, f"{k} 时间不一致")
        shot_text(event, k)
        shot_text(cut, f"cuts[{i}]")
        require(event.get("analysis") == cut.get("analysis"), k + ".analysis 与预览不同步")
        for field in ("title", "desc", "transition"):
            require(event.get(field) == cut.get(field) and "TODO" not in event.get(field, ""),
                    f"{k} 缺少或未同步 {field}")

    model = draft_model(timeline)
    require(data.get("draft_model") == model, "分镜来源与时间轴不同步")
    require((report / "cuts.md").read_text(encoding="utf-8-sig").strip() == storyboard_markdown(cuts, model).strip(),
            "cuts.md 与分镜不同步，请重新生成")
    if verify_frames:
        times, _ = scan(str(video), None)
        expected, targets = reviewed_cuts(times, events)
        for cut, ref in zip(cuts, expected):
            for j, extra in enumerate(cut.get("keyframes", [])):
                idx = bisect_left(times, extra["t"] - 1e-6)
                require(idx < len(times)-1 and timestamp(times[idx]) == extra["t"], "动态关键帧与原片 PTS 不符")
                name = f"frames/check{cut['n']}_{j}.jpg"
                targets.setdefault(idx, []).append(name)
                ref.setdefault("extra", []).append(name)
        with TemporaryDirectory() as tmp:
            save_frames(str(video), tmp, targets)
            for i, (cut, ref) in enumerate(zip(cuts, expected)):
                require(cut["frame_times"] == ref["frame_times"], f"cuts[{i}].frame_times 与原片 PTS 不符")
                actuals = cut["frames"] + [f["frame"] for f in cut.get("keyframes", [])]
                for actual, name in zip(actuals, ref["frames"] + ref.get("extra", [])):
                    with Image.open(frame_path(report, actual)) as x, Image.open(Path(tmp)/name) as y:
                        require(x.size == y.size and x.tobytes() == y.tobytes(), f"cuts[{i}] 画面不符 {actual}")
    return len(cuts)


def draft(cut, answer):
    require(set(obj(answer, "模型输出")) == {"title", "desc"}, "模型仅可返回 title 和 desc")
    shot_text(answer, f'镜头 {cut["n"]+1}')
    return dict(n=cut["n"], t=cut["start"], end=cut["end"], frame_times=cut["frame_times"],
                title=title(answer["title"], "title"), desc=title(answer["desc"], "desc"))


def describe(ws, model=None, shots=None):
    report = ws / "report"
    project = read_object(ws / "project.json")
    cuts = check_cuts(read_object(report / "cuts.json"), report, project["duration"], strict=True)
    selected = sorted(set(shots)) if shots else range(1, len(cuts)+1)
    require(all(1 <= n <= len(cuts) for n in selected), f"镜头编号范围 1–{len(cuts)}")
    path = report / "shot_drafts.json"
    directory = model_directory(model)
    output = dict(video=project["video"], model=directory.name, runtime="onnxruntime-genai", reviewed=False, inputs=["mid", "tail"])
    done = {}
    if shots and path.exists():
        old = read_object(path)
        require(old.get("model") == directory.name and old.get("runtime") == output["runtime"]
                and old.get("video") == project["video"],
                "局部补镜须使用相同视频与模型，否则请重新生成全片")
        for row in old["shots"]:
            i = row["n"]
            if 0 <= i < len(cuts) and matches(row, cuts[i]) and i+1 not in selected:
                shot_text(row, f"镜头 {i+1}")
                done[i] = row
    infer = VisionModel(directory)
    for n in selected:
        cut = cuts[n-1]
        # A transition's first frame can still show the preceding shot.
        images = [image_bytes(frame_path(report, name)) for name in cut["frames"][1:]]
        for attempt in range(2):
            try:
                shot = draft(cut, infer(images if not attempt else images[:1]))
                if attempt:
                    shot["inputs"] = ["mid"]
                break
            except (ValueError, KeyError, TypeError, IndexError, RuntimeError) as e:
                if attempt:
                    raise ValueError(f"镜头 {n} 生成失败，保留原稿。{e}") from e
        done[n-1] = shot
        print(f"{n:02}  {shot['title']}  {shot['desc']}", flush=True)
    output.update(shots=[done[i] for i in sorted(done)], complete=len(done) == len(cuts))
    tmp = path.with_suffix(".tmp")
    write_json(tmp, output)
    tmp.replace(path)
    return path


def matches(row, cut):
    return (row.get("n") == cut["n"] and row.get("t") == cut["start"] and
            row.get("end") == cut["end"] and row.get("frame_times") == cut["frame_times"])


def save_storyboard(report, data, timeline):
    """Validate all shots before writing a model draft. Never replace an existing timeline."""
    cuts = data["cuts"]
    model = title(timeline.get("model"), "model")
    rows = array(timeline.get("shots"), "shots")
    require(len(rows) == len(cuts), f"分镜未齐全，已生成 {len(rows)}/{len(cuts)} 镜")
    events = []
    for n, (cut, row) in enumerate(zip(cuts, rows), 1):
        shot_text(row, f"镜头 {n}")
        require(matches(row, cut), f"镜头 {n} 序号或帧时间不符，请重做草稿")
        event = dict(t=cut["start"], end=cut["end"], title=row["title"], desc=row["desc"])
        for key in ("transition", "analysis"):
            if key in cut:
                event[key] = cut[key]
        shot_text(event, f"镜头 {n}")
        events.append(event)
    for cut, event in zip(cuts, events):
        cut.update(title=event["title"], desc=event["desc"])
    with (report / "timeline.json").open("x", encoding="utf-8") as f:
        json.dump(dict(video=timeline["video"], model=model, reviewed=False, events=events),
                  f, ensure_ascii=False, indent=1)
    write_json(report / "cuts.json", dict(duration=data["duration"], cuts=cuts, draft_model=model))
    (report / "cuts.md").write_text(storyboard_markdown(cuts, model), encoding="utf-8")


def apply_drafts(ws):
    report = ws / "report"
    require(not (report / "timeline.json").exists(), "已有时间轴，保留原稿；请在查看器对照草稿")
    project = read_object(ws / "project.json")
    data = read_object(report / "cuts.json")
    drafts = read_object(report / "shot_drafts.json")
    require(drafts.get("video") == project["video"], "草稿与项目视频不一致")
    check_cuts(data, report, project["duration"], strict=True)
    save_storyboard(report, data, drafts)
    return validate_storyboard(report, project["video"], project_duration=project["duration"])


def main():
    ap = parser(__doc__, "cuts")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--detect-only", action="store_true", help="只检测候选切点，不交付分镜")
    mode.add_argument("--apply-drafts", action="store_true", help="将完整草稿写入无时间轴的工作区，标记待复核")
    mode.add_argument("--describe", action="store_true", help="输入工作区，调用本地 ONNX 视觉模型 仅更新 shot_drafts.json")
    ap.add_argument("--model", "--vision-model", type=Path,
                    help="ONNX Runtime GenAI 多模态模型目录，默认读 VIDEO_ANALYZE_VISION_MODEL 或唯一缓存")
    ap.add_argument("--shots", type=int, nargs="+", help="配合 --describe，镜号从 1 开始，默认全部")
    ap.add_argument("--timeline", help="已核对的分镜 JSON，默认读取 report/cuts.json 旁的 timeline.json")
    ap.add_argument("--no-frames", action="store_true")
    ap.add_argument("--threshold", type=float, default=27.0, help="ContentDetector 阈值")
    args = ap.parse_args()

    if args.describe or args.apply_drafts:
        if args.out or args.timeline or args.no_frames or (args.apply_drafts and args.shots):
            ap.error("工作区草稿模式不能与提取参数混用")
        try:
            if args.apply_drafts:
                print(f"已写入 {apply_drafts(args.media)} 镜，待复核")
                return
            print(describe(args.media, args.model, args.shots))
        except (ValueError, OSError, KeyError, IndexError, TypeError, RuntimeError) as e:
            ap.error(f"无法生成草稿，请检查分镜数据及模型目录与图像模板。{e}")
        return
    if args.shots:
        ap.error("--shots 需要 --describe")
    video, out = media_paths(args)
    outdir = out.parent
    timeline = Path(args.timeline) if args.timeline else outdir / "timeline.json"
    workspace = out.name == "cuts.json" and outdir.name == "report"
    reviewed = args.timeline or (workspace and timeline.is_file())
    if args.detect_only and reviewed:
        ap.error("已有时间轴，请在另一个目录检测候选切点")
    if workspace and args.no_frames and not args.detect_only:
        ap.error("工作区分镜需要帧图，只检测切点请显式指定 --detect-only")
    local = outdir / "timeline.json"
    importing = workspace and args.timeline and timeline.resolve() != local.resolve()
    if importing and local.exists():
        ap.error("已有工作区时间轴，请直接编辑 timeline.json，或使用独立输出")
    model = None
    times, bounds = scan(video, None if reviewed else args.threshold)
    if reviewed:
        data = read_object(timeline)
        if data.get("video") != video.name:
            raise ValueError(f"{timeline} 的 video 与当前视频不匹配")
        cuts, targets = reviewed_cuts(times, data["events"], not args.no_frames)
        model = draft_model(data)
        if importing:
            write_json(local, data)
        print(f"[timeline] {timeline}")
    else:
        cuts, targets = plan_cuts(times, bounds, not args.no_frames)
        if not workspace or args.detect_only:
            print("[候选] 仅检测切点，尚无逐镜说明")
    if targets:
        enrich(video, times, cuts, targets)
        save_frames(video, outdir, targets)
    result = dict(duration=duration_of(video), cuts=cuts)
    if model:
        result["draft_model"] = model
    if not reviewed:
        result["candidate"] = True
    write_json(out, result)
    if reviewed:
        out.with_suffix(".md").write_text(storyboard_markdown(cuts, model), encoding="utf-8")
    elif workspace and not args.detect_only:
        ws = outdir.parent
        try:
            directory = model_directory(args.model, allow_missing=True)
            if directory is None:
                print("[候选] 未配置视觉模型，已保留切点和帧图。由主 Agent 对照原片逐镜填写 timeline.json。")
            else:
                describe(ws, directory)
                apply_drafts(ws)
        except (ValueError, OSError, KeyError, IndexError, TypeError, RuntimeError) as e:
            ap.error(f"仅有候选镜头，无法完成逐镜说明。{e}。检查本地视觉模型，见 --help")
    count = sum(len(c.get("frames", [])) + len(c.get("keyframes", [])) for c in cuts)
    print(f"done: {out} | cuts={len(cuts)} frames={count}")


if __name__ == "__main__":
    main()
