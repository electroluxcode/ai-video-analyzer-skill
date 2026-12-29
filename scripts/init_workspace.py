"""从模板创建或校验视频工作区。重跑保留已有媒体及人工报告，更新提取结果。"""
import filecmp
import json
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path, PureWindowsPath

from media_cli import SKILL_ROOT, WORKSPACE, duration_of, parser, sh, subtitle_options
from media_cli import array, number, obj, read_object, require, span, title
from extract_cuts import validate_storyboard
from extract_pitch import audio_markdown, check_pitch, check_tracks, stem_options
from extract_subtitles import check_subtitles

HERE = Path(__file__).resolve().parent
TEMPLATE = SKILL_ROOT / "assets" / "template"
REPORT_NAMES = ("minutes", "quotes", "mindmap", "summary")


def seed_workspace(ws, video, project_title):
    """Copy editable templates only. Never replace prior reports or import reference data."""
    (ws / "report").mkdir(exist_ok=True, parents=True)
    project = ws / "project.json"
    if not project.exists():
        data = read_object(TEMPLATE / "project.json")
        duration = duration_of(video)
        require(duration and duration > 0, f"ffprobe 无法读取时长 {video}")
        data.update(project_id=ws.name, title=project_title, video=video.name, duration=duration,
                    created=datetime.now().isoformat(timespec="seconds"))
        with project.open("x", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    for key in REPORT_NAMES:
        rel = Path("report") / f"{key}.json"
        if not (ws / rel).exists():
            shutil.copyfile(TEMPLATE / rel, ws / rel)


def extract(ws, video, vocals, options, vision, stems):
    report = ws / "report"
    jobs = [("subtitles", vocals or video, options),
            ("pitch", video, ["--stems", stems] + (["--vocals", vocals] if vocals else [])),
            ("cuts", video, vision)]
    failed = []
    for key, source, extra in jobs:
        name = f"extract_{key}.py"
        print(f"[extract] {name}")
        r = sh([sys.executable, HERE / name, source, "-o", report / f"{key}.json", *extra])
        if r.returncode or b"[speakers]" in r.stderr or "[分轨]".encode() in r.stderr:
            print(r.stderr.decode("utf-8", "replace")[-800:], file=sys.stderr)
        if r.returncode:
            failed.append(name)
        elif r.stdout.strip():
            print(r.stdout.decode("utf-8", "replace").strip().splitlines()[-1])
    if failed:
        sys.exit("提取失败，请检查日志并重跑 " + ", ".join(failed))
    if not (report / "timeline.json").is_file():
        print("[候选] 主 Agent 需对照原片和帧图逐镜填写 timeline.json，再重建预览并验收。")
    elif read_object(report / "timeline.json").get("reviewed") is False:
        print("[待复核] 已生成本地视觉模型初稿，请对照原片核实。")


def project_directory(video, out_root=None, project_id=None):
    # Passing the original copy in an existing workspace should update it in place.
    existing = video.parent / "project.json"
    if out_root is None and project_id is None and existing.is_file() and (video.parent / "report").is_dir():
        if read_object(existing).get("video") == video.name:
            return video.parent

    key = video.stem if project_id is None else project_id
    if (not key.strip() or key.endswith((" ", ".")) or PureWindowsPath(key).is_reserved()
            or re.search(r'[<>:"/\\|?*\x00-\x1f]', key)):
        sys.exit("项目 ID 必须是合法的单个目录名，请用 --project-id 指定")
    root = Path(out_root).expanduser().resolve() if out_root else WORKSPACE
    ws = root / key
    if ws.resolve() != root.resolve() / key or ws.is_symlink():
        sys.exit("项目目录超出工作区或指向其他目录")
    return ws


def init_workspace(video, out_root, model, skip_extract, backend="auto", speakers=None,
                   mv=False, vocals=None, lyrics=None, lang=None, project_title=None,
                   detect_only=False, vision_model=None, stems="auto", project_id=None):
    video = Path(video).absolute()
    if not video.is_file():
        sys.exit(f"not found: {video}")
    ws = project_directory(video, out_root, project_id)
    ws.mkdir(parents=True, exist_ok=True)
    print(f"[workspace] {ws}")
    dest, mp3 = ws / video.name, ws / "audio.mp3"
    project = ws / "project.json"
    if project.exists():
        meta = read_object(project)
        if meta.get("video") != video.name or not dest.is_file():
            sys.exit(f"{ws} 已绑定其他视频或缺少原片，请更换 --project-id 或先检查项目")
    if dest.exists():
        if not dest.samefile(video) and not filecmp.cmp(video, dest, shallow=False):
            sys.exit(f"{ws} 已有同名但内容不同的视频，请更换 --project-id")
    else:
        shutil.copy2(video, dest)
    if not mp3.exists():
        r = sh(["ffmpeg", "-y", "-i", dest, "-vn", "-ac", "1", "-ar", "16000",
                "-c:a", "libmp3lame", "-q:a", "5", mp3])
        if r.returncode:
            sys.exit("ffmpeg 转 mp3 失败")
    seed_workspace(ws, dest, title(project_title if project_title is not None else video.stem, "title"))
    if not skip_extract:
        options = ["--model", model, "--backend", backend]
        if mv:
            options.append("--singing")
        for flag, value in (("--speakers", speakers), ("--lyrics", lyrics), ("--lang", lang)):
            if value is not None:
                options.extend([flag, str(value)])
        vision = ["--model", str(vision_model)] if vision_model else []
        if detect_only and not (ws / "report/timeline.json").exists():
            vision.append("--detect-only")
        extract(ws, dest, vocals, options, vision, stems)
    print(f"[项目路径] {ws.resolve()}")
    return str(ws)


def check_summary(data, duration):
    require(data.get("kind") in ("learning", "highlights", "mv", "general"), "summary.kind 无效")
    for field in ("title", "overview"):
        title(data.get(field), field)
    items = array(data.get("items"), "items")
    require(items or data["title"] == data["overview"] == "TODO", "items 不可为空")
    prev = 0
    for i, item in enumerate(items):
        k = f"items[{i}]"
        start, end = span(item, k, duration=duration)
        require(prev <= start < duration, f"{k}.start 越界或倒序")
        prev = start
        title(item.get("title"), f"{k}.title")
        for field in ("label", "context"):
            if field in item:
                title(item[field], f"{k}.{field}")
        points = array(item.get("points"), f"{k}.points")
        require(points, f"{k}.points 不可为空")
        for j, point in enumerate(points):
            title(point, f"{k}.points[{j}]")
        if "focus" in item:
            focus = number(item["focus"], f"{k}.focus")
            require(start <= focus < min(end, duration), f"{k}.focus 不在片段内")
    # Old reports contain only items and optional insights. Keep them readable.
    structured = any(key in data for key in ("picks", "workflow", "structure"))
    for group in ("picks", "workflow", "structure", "insights"):
        notes = array(data.get(group, []), group)
        if structured and items and group in ("picks", "structure"):
            require(notes, f"{group} 不可为空")
        for i, note in enumerate(notes):
            k = f"{group}[{i}]"
            obj(note, k)
            for field in ("title", "body"):
                title(note.get(field), f"{k}.{field}")
            if group == "picks" or "t" in note:
                require(number(note.get("t"), f"{k}.t") < duration, f"{k}.t 超出原片")


def check_report(name, data, duration):
    def node(item, key):
        title(obj(item, key).get("label"), key + ".label")
        for i, child in enumerate(array(item.get("children"), key + ".children")):
            node(child, f"{key}.children[{i}]")

    if name == "summary":
        check_summary(data, duration)
    elif name == "mindmap":
        node(data.get("root"), "root")
    elif name == "minutes":
        for k in ("title", "overview"):
            title(data.get(k), k)
        for i, item in enumerate(array(data.get("aesthetics", []), "aesthetics")):
            k = f"aesthetics[{i}]"
            obj(item, k)
            for field in ("aspect", "observation", "effect"):
                title(item.get(field), f"{k}.{field}")
            require(number(item.get("t"), k + ".t") < duration, f"{k}.t 超出原片")
        prev = 0
        for i, section in enumerate(array(data.get("sections"), "sections")):
            k = f"sections[{i}]"
            title(obj(section, k).get("heading"), k + ".heading")
            start = number(section.get("t_start"), k + ".t_start")
            require(prev <= start <= duration, f"{k}.t_start 越界或倒序")
            prev = start
            if section.get("t_end") is not None:
                span(section, k, "t_start", "t_end", duration)
            for j, point in enumerate(array(section.get("points"), k + ".points")):
                title(point, f"{k}.points[{j}]")
    elif name == "quotes":
        for i, item in enumerate(array(data.get("items"), "items")):
            k = f"items[{i}]"
            title(obj(item, k).get("quote"), k + ".quote")
            title(item.get("why"), k + ".why")
            require(number(item.get("t"), k + ".t") <= duration, f"{k}.t 越界")
            if item.get("end") is not None:
                span(item, k, "t", "end", duration)


def validate(ws, require_storyboard=False, verify_frames=False, require_complete=False):
    ws = Path(ws)
    report = ws / "report"
    errors = (ValueError, OSError, TypeError, OverflowError, RecursionError)
    try:
        project = read_object(ws / "project.json")
        title(project.get("title"), "title")
        duration = number(project.get("duration"), "duration")
        require(duration > 0, "duration 应为正数")
        for field in ("video", "audio"):
            name = title(project.get(field), field)
            path = (ws / name).resolve()
            require(path.parent == ws.resolve() and path.is_file() and path.stat().st_size,
                    f"{field} 文件缺失或无效 {name}")
        print("OK    project.json + 媒体文件")
    except errors as e:
        print(f"BAD   project.json: {e}")
        return False

    ok = True
    need_cuts = (report / "timeline.json").exists() or require_storyboard or verify_frames or require_complete
    for name in [*REPORT_NAMES, "subtitles", "subtitles_asr", "pitch", "cuts"]:
        path = report / (name + ".json")
        if not path.exists() and name == "subtitles_asr":
            continue
        # Legacy projects can still be checked without a dedicated viewing guide.
        required = require_complete or (name in REPORT_NAMES and name != "summary") or (name == "cuts" and need_cuts)
        if not path.exists() and not required:
            print(f"待补  report/{path.name}")
            continue
        try:
            if name == "cuts":
                require((report / "timeline.json").is_file(), "仅有候选镜头，缺少 timeline.json 与逐镜说明")
                count = validate_storyboard(report, ws / project["video"], verify_frames, duration)
                timeline = read_object(report / "timeline.json")
                status = "模型初稿待复核" if timeline.get("reviewed") is False else "分镜时间轴与逐镜说明"
                print(f"OK    {status} {count}/{count}" + ("，已核对原片帧" if verify_frames else ""))
                require(not (require_complete and timeline.get("reviewed") is False), "整套交付前请复核模型初稿")
                if require_complete:
                    for i, event in enumerate(timeline["events"], 1):
                        require("analysis" in event, f"第 {i} 镜缺少 analysis 拆解")
                continue
            data = read_object(path)
            if name in REPORT_NAMES:
                check_report(name, data, duration)
            elif name.startswith("subtitles"):
                check_subtitles(data, duration, raw=name == "subtitles_asr")
            elif name == "pitch":
                check_pitch(data, duration)
                if "edits" in data:
                    edits = data["edits"]
                    check_tracks(edits, report, duration)
                    require(edits["source"] == project["video"], "音频来源与项目视频不一致")
                    require((report / "audio.md").read_text(encoding="utf-8-sig") == audio_markdown(edits),
                            "audio.md 与剪辑参考不同步")
            todo = name in REPORT_NAMES and "TODO" in json.dumps(data, ensure_ascii=False)
            require(not (todo and require_complete), "报告仍含 TODO")
            print(("TODO  " if todo else "OK    ") + f"report/{path.name}")
        except errors as e:
            print(f"BAD   report/{path.name}: {e}")
            ok = False
    print("=> " + ("基础校验通过，待补与 TODO 项见上方" if ok else "存在问题"))
    return ok


def main():
    ap = parser(__doc__)
    ap.add_argument("target", help="视频文件，校验时传工作区目录")
    ap.add_argument("--validate", action="store_true")
    ap.add_argument("--preview", action="store_true", help="校验通过后启动或复用本机查看器，打印项目直达链接")
    ap.add_argument("--require-complete", action="store_true", help="要求四份报告无 TODO，且字幕、音高、复核分镜齐全")
    ap.add_argument("--verify-frames", action="store_true", help="严格校验分镜，并解码原片逐张核对时间和画面")
    ap.add_argument("--require-storyboard", action="store_true", help="分镜未完成时校验失败")
    output = ap.add_mutually_exclusive_group()
    output.add_argument("-o", "--out", help=f"项目父目录，默认使用 {WORKSPACE}")
    output.add_argument("--output-dir", type=Path, help="直接指定项目文件夹，不再追加项目 ID")
    ap.add_argument("--project-id", help="项目目录名，默认使用视频文件名（不含扩展名）")
    ap.add_argument("--title", help="新工作区的显示名，默认取视频文件名（不含扩展名）")
    ap.add_argument("--skip-extract", action="store_true", help="仅准备媒体和模板")
    ap.add_argument("--vocals", help="与视频同步的人声轨，供字幕、音高和人声停顿分析使用")
    ap.add_argument("--vision-model", type=Path, help="分镜 ONNX Runtime GenAI 模型目录，与字幕 --model 独立")
    ap.add_argument("--detect-only", action="store_true", help="无时间轴时仅提取候选镜头，不能通过分镜验收")
    subtitle_options(ap)
    stem_options(ap)
    args = ap.parse_args()
    target = Path(args.target).expanduser()
    if args.preview and target.name == "project.json" and target.is_file():
        target = target.parent
    if (args.validate or args.require_storyboard or args.verify_frames or args.require_complete
            or (args.preview and not target.is_file())):
        if args.out or args.output_dir or args.project_id:
            ap.error("验收时直接传项目目录，输出参数仅用于创建项目")
        target = target.resolve()
        ok = validate(target, args.require_storyboard, args.verify_frames, args.require_complete)
        print(f"[项目路径] {target}")
        if ok and args.preview:
            from preview import preview_url
            print(preview_url(target))
        sys.exit(0 if ok else 1)
    if args.output_dir is not None:
        if args.project_id is not None:
            ap.error("--output-dir 已指定完整项目路径，不能同时指定 --project-id")
        dest = args.output_dir.expanduser().absolute()
        if not dest.name or dest.name == ".." or dest.resolve() == WORKSPACE.resolve():
            ap.error("请指定独立的项目文件夹。指定项目父目录请使用 --out")
        if not (dest / "project.json").exists() and any((dest / f).exists() for f in ("audio.mp3", "report")):
            ap.error("指定目录含有其他音频或报告，请使用空目录或已有分析项目")
        args.out, args.project_id = dest.parent, dest.name
    for source in (args.vocals, args.lyrics):
        if source and not Path(source).is_file():
            ap.error(f"文件不存在 {source}")
    ws = init_workspace(target, args.out, args.model, args.skip_extract, args.backend, args.speakers,
                        args.mv, args.vocals, args.lyrics, args.lang, args.title,
                        args.detect_only, args.vision_model, args.stems, args.project_id)
    if args.preview:
        from preview import preview_url
        print(preview_url(ws))


if __name__ == "__main__":
    main()
