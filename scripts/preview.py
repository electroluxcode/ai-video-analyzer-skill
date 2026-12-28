"""为默认工作区或指定目录内的项目生成统一 Web UI 直达链接。"""
import asyncio
import hashlib
import json
import re
import subprocess
import sys
import time
from http.client import HTTPConnection, HTTPException
from pathlib import Path
from urllib.parse import quote

from aiohttp import web

from media_cli import SKILL_ROOT, parser, read_object
from runtime_paths import WORKSPACE, preview_port

ROOT = WORKSPACE
HOST, PORT = "127.0.0.1", preview_port()
INSTANCE = hashlib.sha256(str(ROOT.resolve()).encode()).hexdigest()
REPORTS = ("summary", "minutes", "quotes", "mindmap", "pitch", "subtitles",
           "subtitles_asr", "cuts", "shot_drafts")
STEMS = ("report/stems/vocals.wav", "report/stems/music.wav", "report/stems/effects.wav")
MEDIA = re.compile(r"[^/\\:\x00]+\.(mp4|mkv|webm|mov|m4v|avi|mp3|wav|m4a|flac)", re.I)
FRAME = re.compile(r"report/frames/[^/\\:\x00]+\.(jpe?g|png)", re.I)


def local_file(folder, name):
    path = folder / name
    # Reject redirects through symlinks or Windows junctions, including parent directories.
    return path if path.resolve() == path and path.is_file() else None


def project_folder(root, key):
    # Only the CLI can register a custom directory. Never accept a path from HTTP.
    if re.fullmatch(r"external:[0-9a-f]{64}", key):
        record = local_file(root.parent / "preview-links", key.split(":")[1] + ".json")
        if not record:
            raise web.HTTPNotFound()
        try:
            ws = Path(read_object(record)["path"])
            if not ws.is_absolute() or external_key(ws) != key or ws.resolve() != ws:
                raise web.HTTPNotFound()
        except (OSError, ValueError, KeyError, TypeError):
            raise web.HTTPNotFound()
    else:
        if not re.fullmatch(r'[^<>:"/\\|?*\x00-\x1f]+', key) or key.endswith((" ", ".")):
            raise web.HTTPNotFound()
        ws = root / key
    if not local_file(ws, "project.json"):
        raise web.HTTPNotFound()
    return ws


def external_key(ws):
    return "external:" + hashlib.sha256(str(ws).encode()).hexdigest()


def project_key(ws):
    if not local_file(ws, "project.json"):
        raise SystemExit(f"项目目录缺少 project.json，请检查 {ws}")
    root = ROOT.resolve()
    if ws.parent == root:
        return ws.name
    key = external_key(ws)
    folder = root.parent / "preview-links"
    folder.mkdir(parents=True, exist_ok=True)
    record = folder / (key.split(":")[1] + ".json")
    if not record.exists():
        with record.open("x", encoding="utf-8") as f:
            json.dump({"path": str(ws)}, f, ensure_ascii=False)
    return key


def media_names(meta):
    return [name for name in (meta.get("video"), meta.get("audio"))
            if isinstance(name, str) and MEDIA.fullmatch(name)]


def manifest(ws):
    meta = read_object(ws / "project.json")
    reports = {"project.json": meta}
    for name in REPORTS:
        path = local_file(ws, f"report/{name}.json")
        if path:
            reports[f"report/{name}.json"] = read_object(path)
    files = {}
    for name in [*media_names(meta), *STEMS]:
        path = local_file(ws, name)
        if path:
            files[name] = path.stat().st_size
    frames = ws / "report/frames"
    if frames.resolve() == frames and frames.is_dir():
        for path in frames.iterdir():
            name = f"report/frames/{path.name}"
            if FRAME.fullmatch(name):
                files[name] = 0  # Media sizes are displayed, image sizes aren't needed.
    return {"name": ws.name, "reports": reports, "files": files}


def create_app(root=ROOT):
    root = root.resolve()

    @web.middleware
    async def local_only(request, handler):
        port = request.transport.get_extra_info("sockname")[1]
        if request.host != f"{HOST}:{port}":
            raise web.HTTPForbidden()
        response = await handler(request)
        response.headers.update({"Cache-Control": "no-cache", "Referrer-Policy": "no-referrer",
                                 "X-Content-Type-Options": "nosniff", "Cross-Origin-Resource-Policy": "same-origin"})
        return response

    async def project(request):
        ws = project_folder(root, request.query.get("project", ""))
        try:
            return web.json_response(await asyncio.to_thread(manifest, ws))
        except (OSError, ValueError):
            raise web.HTTPUnprocessableEntity(text="项目数据无法读取")

    async def asset(request):
        ws = project_folder(root, request.query.get("project", ""))
        name = request.query.get("path", "")
        if name not in STEMS and not FRAME.fullmatch(name):
            if not MEDIA.fullmatch(name) or name not in media_names(read_object(ws / "project.json")):
                raise web.HTTPNotFound()
        path = local_file(ws, name)
        if not path:
            raise web.HTTPNotFound()
        return web.FileResponse(path)  # Supports byte ranges for seeking without a full download.

    async def status(request):
        return web.Response(text=INSTANCE)

    def exit_server():
        raise web.GracefulExit()

    async def stop(request):
        if request.headers.get("X-Video-Analyze") != INSTANCE or "Origin" in request.headers:
            raise web.HTTPForbidden()
        asyncio.get_running_loop().call_later(.1, exit_server)
        return web.Response(text="stopping")

    app = web.Application(middlewares=[local_only])
    app.add_routes([web.get("/api/status", status), web.post("/api/stop", stop),
                    web.get("/api/project", project), web.get("/api/asset", asset),
                    web.static("/web-ui/", SKILL_ROOT / "web-ui"),
                    web.static("/examples/demo/", SKILL_ROOT / "examples/demo")])
    return app


def running(stop=False):
    conn = HTTPConnection(HOST, PORT, timeout=1)
    try:
        conn.request("GET", "/api/status")
        if conn.getresponse().read(128) != INSTANCE.encode():
            raise SystemExit(f"端口 {PORT} 已被其他服务占用")
        if stop:
            conn.request("POST", "/api/stop", headers={"X-Video-Analyze": INSTANCE})
            if conn.getresponse().status != 200:
                raise SystemExit("停止预览服务失败")
        return True
    except (OSError, HTTPException):
        return False
    finally:
        conn.close()


def project_path(target):
    ws = Path(target).expanduser().resolve()
    if ws.is_file() and ws.name == "project.json":
        ws = ws.parent
    return ws


def preview_url(target):
    key = project_key(project_path(target))
    if not running():
        options = ({"creationflags": subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP}
                   if sys.platform == "win32" else {"start_new_session": True})
        proc = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "--serve"],
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                **options)
        deadline = time.monotonic() + 10
        while not running():
            if proc.poll() is not None or time.monotonic() > deadline:
                raise SystemExit("无法启动预览，请运行 python scripts/preview.py --serve 查看原因")
            time.sleep(.1)
    return f"http://{HOST}:{PORT}/web-ui/index.html?project={quote(key, safe='')}"


def main():
    ap = parser(__doc__)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("target", nargs="?", help="项目目录或 project.json 路径")
    mode.add_argument("--serve", action="store_true", help="前台运行本机预览服务")
    mode.add_argument("--stop", action="store_true", help="停止本机预览服务")
    args = ap.parse_args()
    if args.serve:
        web.run_app(create_app(), host=HOST, port=PORT, access_log=None)
    elif args.stop:
        print("正在停止预览服务" if running(stop=True) else "预览服务未运行")
    else:
        print(f"[项目路径] {project_path(args.target)}")
        print(preview_url(args.target))


if __name__ == "__main__":
    main()
