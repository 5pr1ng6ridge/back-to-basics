"""绑定学习库的本地阅读器 HTTP 服务；课程由 /c/<id>/ 路径选择。"""

from __future__ import annotations

import asyncio
import errno
import json
import logging
import math
import socket
import threading
import time
from contextlib import closing
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import ProxyHandler, build_opener

from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException
from starlette.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, StreamingResponse
from starlette.routing import Route

from . import labels, paths, store
from .context import Course, Study

log = logging.getLogger("study_harness.viewer_http")
_servers: dict[int, tuple[object, threading.Thread, str]] = {}
_start_lock = threading.Lock()
_WILDCARD_HOSTS = {"0.0.0.0", "::", "*"}


def _is_wildcard_host(host: str) -> bool:
    return host.strip() in _WILDCARD_HOSTS


def _format_host(host: str) -> str:
    return f"[{host}]" if ":" in host and not host.startswith("[") else host


def lan_ipv4_addresses() -> list[str]:
    """检测本机可用的局域网 / Tailscale IPv4 地址（排除回环与链路本地地址）。"""
    found: list[str] = []

    def add(ip: str) -> None:
        if ip and not ip.startswith("127.") and not ip.startswith("169.254.") and ip != "0.0.0.0" and ip not in found:
            found.append(ip)

    for target in (("192.0.2.1", 80), ("10.255.255.255", 1)):
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.connect(target)
                add(s.getsockname()[0])
        except OSError:
            pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            add(info[4][0])
    except OSError:
        pass
    return found


def viewer_lan_urls(course_or_study: Course | Study, unit: str | None = None,
                    *, host: str | None = None) -> list[str]:
    """当绑定到局域网或通配地址时，返回可供 iPad / 局域网设备访问的 URL 列表。"""
    study = course_or_study.study if isinstance(course_or_study, Course) else course_or_study
    bind_host = (host if host is not None else study.viewer_host()).strip()
    if bind_host in {"127.0.0.1", "localhost", "::1"}:
        return []
    port = study.viewer_port()
    hosts = lan_ipv4_addresses() if _is_wildcard_host(bind_host) else [bind_host]
    if isinstance(course_or_study, Course):
        suffix = f"/c/{quote(course_or_study.id, safe='')}/"
        if unit:
            suffix += "#/lesson/" + quote(unit, safe="")
    else:
        suffix = "/"
    return [f"http://{_format_host(h)}:{port}{suffix}" for h in hosts]


def viewer_url(course, unit: str | None = None) -> str:
    """课程阅读器地址；指定单元时使用课件哈希路由。"""
    host = course.viewer_host() if hasattr(course, "viewer_host") else "127.0.0.1"
    url_host = "127.0.0.1" if _is_wildcard_host(host) else _format_host(host)
    base = f"http://{url_host}:{course.viewer_port()}/c/{quote(course.id, safe='')}/"
    return base + "#/lesson/" + quote(unit, safe="") if unit else base


def node_url(study, id: str) -> str:
    """书桌节点页地址（库级，不带课程前缀）。"""
    host = study.viewer_host()
    url_host = "127.0.0.1" if _is_wildcard_host(host) else _format_host(host)
    return f"http://{url_host}:{study.viewer_port()}/#/node/" + quote(id, safe="")


def _units(course) -> list[dict]:
    from .course import get_units
    return get_units(course)


def _health(study) -> dict:
    return {"app": "study-harness", "root": paths.posix(study.root), "version": "0.2.0"}


def _material_index(study, sid: str) -> tuple[dict, dict]:
    if not sid or Path(sid).name != sid or "\\" in sid or sid in {".", ".."}:
        raise ValueError("材料 id 不合法。")
    return study.material(sid), study.index(sid)


def _material_sizes(study, sid: str, index: dict) -> list[list[float]]:
    cache = study.material_dir(sid) / "sizes.json"

    def cached():
        try:
            sizes = store.read_json(cache)
        except (ValueError, TypeError):
            return None
        if (isinstance(sizes, list) and len(sizes) == index["page_count"]
                and all(isinstance(size, list) and len(size) == 2
                        and all(isinstance(n, (int, float)) and math.isfinite(n) and n > 0 for n in size)
                        for size in sizes)):
            return sizes
        return None

    sizes = cached()
    if sizes is not None:
        return sizes
    with store.file_lock(cache):
        sizes = cached()
        if sizes is not None:
            return sizes
        import pypdfium2 as pdfium
        from .pages import _PDFIUM_LOCK
        source = (study.root / paths.to_native(index["pdf"])).resolve()
        if not source.is_relative_to(study.root.resolve()) or not source.is_file():
            raise ValueError("来源 PDF 不存在或不在学习库内。")
        with _PDFIUM_LOCK, pdfium.PdfDocument(source) as document:
            sizes = []
            for i in range(index["page_count"]):
                with closing(document[i]) as page:
                    sizes.append(list(page.get_size()))
        store.write_json(cache, sizes)
        return sizes


def _pdf(index: dict, pdf: str) -> int:
    value = int(pdf)
    if not 1 <= value <= index["page_count"]:
        raise ValueError("PDF 页码超出材料范围。")
    return value


def _lesson_unit(course, unit: str) -> dict:
    from .course import find_unit
    if not unit or Path(unit).name != unit or "\\" in unit or unit in {".", ".."}:
        raise ValueError("单元 id 不合法。")
    return find_unit(course, unit)


def _lesson_mtimes(course) -> dict[str, float]:
    return {p.stem: p.stat().st_mtime for p in course.lessons_dir.glob("*.md") if p.is_file()}


def _mtime(path: Path) -> float | None:
    try:
        return path.stat().st_mtime
    except FileNotFoundError:
        return None


def _size(path: Path) -> int:
    try:
        return path.stat().st_size
    except FileNotFoundError:
        return 0


def _event(name: str, data: dict) -> str:
    return f"event: {name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


async def _events(request, course):
    lessons = _lesson_mtimes(course)
    progress_time = _mtime(course.progress_json)
    attempts_size = _size(course.attempts_jsonl)
    attempts_count = len(store.read_jsonl(course.attempts_jsonl))
    last_ping = time.monotonic()
    while not await request.is_disconnected():
        await asyncio.sleep(0.5)
        if await request.is_disconnected():
            break
        current = _lesson_mtimes(course)
        for unit in current.keys() | lessons.keys():
            if current.get(unit) != lessons.get(unit):
                yield _event("lesson", {"unit": unit, "mtime": current.get(unit)})
        lessons = current
        current_progress = _mtime(course.progress_json)
        if current_progress != progress_time:
            progress_time = current_progress
            progress = course.progress()
            yield _event("progress", {"bookmark": progress.get("bookmark"), "units": _units(course)})
        current_size = _size(course.attempts_jsonl)
        if current_size != attempts_size:
            rows = store.read_jsonl(course.attempts_jsonl)
            new_units = list(dict.fromkeys(row["unit"] for row in rows[attempts_count:]))
            attempts_size, attempts_count = current_size, len(rows)
            if new_units:
                yield _event("attempts", {"units": new_units})
        if time.monotonic() - last_ping >= 15:
            last_ping = time.monotonic()
            yield _event("ping", {})


def create_app(course_or_study) -> Starlette:
    """构建库级 ASGI 应用；路由读取课程，不修改 MCP 当前课程。"""
    study = course_or_study.study if isinstance(course_or_study, Course) else course_or_study

    def request_course(request):
        cid = request.path_params.get("course")
        if cid not in study.course_ids():
            raise HTTPException(404, "找不到该课程。")
        return Course(study, cid)

    def material_study(request):
        if "course" in request.path_params:
            request_course(request)
        return study

    async def health(request):
        return JSONResponse(_health(study))

    def courses_get(request):
        from .course import course_summaries
        try:
            from . import srs
            due = srs.due_count(study)
        except ImportError:
            due = 0
        questions = store.read_jsonl(study.questions_jsonl)
        return JSONResponse({"last": study.last_id(), "due": due,
                             "questions_open": sum(q.get("status") == "open" for q in questions),
                             "courses": course_summaries(study)})

    def course_get(request):
        course = request_course(request)
        meta = course.meta()
        materials = []
        for m in meta.get("materials", []):
            index = store.read_json(course.index_json(m["id"]), {}) or {}
            material = course.material(m["id"]) if index else m
            materials.append({"id": m["id"], "title": material.get("title", ""), "short": material.get("short", ""),
                              "type": material.get("type", "pdf"), "page_count": index.get("page_count")})
        return JSONResponse({"course": {"id": course.id, "title": meta["title"], "kind": course.kind,
                                        "rigor": meta.get("rigor", "undergrad"), "materials": materials},
                             "units": _units(course), "bookmark": course.progress().get("bookmark")})

    def lesson_get(request):
        course = request_course(request)
        unit = request.path_params["unit"]
        try:
            entry = _lesson_unit(course, unit)
            path = course.lesson_md(unit)
            md = store.read_text(path)
        except Exception:
            return JSONResponse({"error": "找不到该单元课件，请先保存课件。"}, status_code=404)
        from . import nodes
        try:
            links = [{"id": n.id, "title": n.title} for n in nodes.all_nodes(study)
                     if nodes.belongs_to_unit(n, entry, course.id)]
        except Exception:
            log.exception("课文关联笔记读取失败")
            links = []
        result = {"unit": unit, "title": entry["title"], "md": md, "mtime": path.stat().st_mtime}
        if links:
            result["notes"] = links
        return JSONResponse(result)

    def attempts_get(request):
        course = request_course(request)
        unit = request.path_params["unit"]
        try:
            _lesson_unit(course, unit)
        except Exception:
            return JSONResponse({"error": "找不到该单元。"}, status_code=404)
        from . import attempts
        return JSONResponse({"items": attempts.latest_by_item(course, unit)})

    def material_get(request):
        material_study(request)
        sid = request.path_params["sid"]
        try:
            material, index = _material_index(study, sid)
            return JSONResponse({"sid": sid, "title": material["title"], "short": material["short"],
                                 "page_count": index["page_count"],
                                 "printed": [labels.pdf_to_printed(index, pdf) for pdf in range(1, index["page_count"] + 1)],
                                 "sizes": _material_sizes(study, sid, index)})
        except ImportError:
            return JSONResponse({"error": "页面渲染模块暂不可用。"}, status_code=503)
        except Exception:
            return JSONResponse({"error": "无法读取材料信息或 PDF 页面尺寸。"}, status_code=404)

    def resolve(request):
        material_study(request)
        sid, printed = request.path_params["sid"], request.path_params["printed"]
        try:
            material, index = _material_index(study, sid)
            pdf = labels.printed_to_pdf(index, printed)
            return JSONResponse({"sid": sid, "printed": printed, "pdf": pdf,
                                 "section": labels.section_for_pdf(index, pdf),
                                 "label": labels.cite_label(material, index, printed), "page_count": index["page_count"]})
        except Exception:
            return JSONResponse({"error": "无法解析材料或印刷页码。"}, status_code=404)

    async def page(request):
        material_study(request)
        try:
            sid = request.path_params["sid"]
            _, index = await run_in_threadpool(_material_index, study, sid)
            pdf = _pdf(index, request.path_params["pdf"])
            from . import pages
            # Rendering only uses Course's library paths; root routes need no selected course.
            course = Course(study, request.path_params.get("course", ""))
            image = await run_in_threadpool(pages.render_page, course, sid, pdf)
            return FileResponse(image, media_type="image/png")
        except ImportError:
            return JSONResponse({"error": "页面渲染模块暂不可用。"}, status_code=503)
        except Exception:
            return JSONResponse({"error": "无法读取或渲染该页面。"}, status_code=404)

    def printed(request):
        material_study(request)
        sid = request.path_params["sid"]
        try:
            _, index = _material_index(study, sid)
            pdf = _pdf(index, request.path_params["pdf"])
            return JSONResponse({"sid": sid, "pdf": pdf, "printed": labels.pdf_to_printed(index, pdf)})
        except Exception:
            return JSONResponse({"error": "无法解析材料或 PDF 页码。"}, status_code=404)

    async def attempt(request):
        course = request_course(request)
        try:
            body = await request.json()
            if not isinstance(body, dict) or not all(k in body for k in ("unit", "item", "kind", "answer")):
                raise ValueError("提交需要 unit、item、kind、answer。")
            return await run_in_threadpool(submit, course, body)
        except (ValueError, TypeError):
            return JSONResponse({"error": "作答格式不正确，或题目不在该单元课件中。"}, status_code=400)

    def submit(course, body):
        from . import attempts, lint
        unit, item = body["unit"], body["item"]
        if not isinstance(unit, str) or not isinstance(item, str):
            raise ValueError("单元和题目 id 必须是字符串。")
        try:
            _lesson_unit(course, unit)
        except Exception as exc:
            raise ValueError("未知单元。") from exc
        widget = next(((t, obj) for t, obj, err, _ in lint.extract_widgets(store.read_text(course.lesson_md(unit), ""))
                       if obj and not err and obj.get("id") == item), None)
        if widget is None:
            raise ValueError("未知题目。")
        widget_type, obj = widget
        kind = {"predict": "predict", "lincomb2d": "vector", "rowreduce": "elimination"}.get(widget_type, obj.get("kind"))
        if kind is None:
            raise ValueError("不支持的题目类型。")
        grade = attempts.grade_with_keys(course, unit, item, kind, body["answer"])
        attempts.record(course, unit=unit, item=item, kind=kind, answer=body["answer"], via="viewer", **grade)
        return JSONResponse({"verdict": grade["verdict"], "detail": grade.get("detail")})

    async def events(request):
        course = request_course(request)
        return StreamingResponse(_events(request, course), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    def static(request):
        if "course" in request.path_params:
            request_course(request)
        relative = "assets/" + request.path_params["path"] if "path" in request.path_params else "index.html"
        base = paths.VIEWER_DIST.resolve()
        file = (base / relative).resolve()
        if not file.is_relative_to(base):
            return JSONResponse({"error": "路径不合法。"}, status_code=404)
        if file.is_file():
            return FileResponse(file)
        if relative == "index.html":
            return HTMLResponse("<!doctype html><html lang='zh'><meta charset='utf-8'><title>学习阅读器</title>"
                                "<h1>阅读器尚未构建</h1><p>请运行以下命令后刷新页面：</p>"
                                "<pre>cd harness/viewer &amp;&amp; npm install &amp;&amp; npm run build</pre></html>")
        return JSONResponse({"error": "文件不存在。"}, status_code=404)

    def network_get(request):
        from .nodes import network
        return JSONResponse(network(study))

    def fragments_get(request):
        from . import nodes
        try:
            limit = int(request.query_params.get("limit", "20"))
        except ValueError:
            return JSONResponse({"error": "limit 须为整数。"}, status_code=400)
        try:
            return JSONResponse(nodes.fragment_list(study, max(0, min(limit, 200))))
        except Exception:
            log.exception("碎片列表读取失败")
            return JSONResponse({"error": "碎片列表暂时无法读取。"}, status_code=500)

    async def capture_post(request):
        from mcp.server.mcpserver.exceptions import ToolError
        from . import nodes
        try:
            body = await request.json()
        except Exception:
            return JSONResponse({"error": "请求须为 JSON。"}, status_code=400)
        text = body.get("text") if isinstance(body, dict) else None
        try:
            result = await run_in_threadpool(nodes.capture_fragment, study, text, "desk")
        except ToolError as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)
        except TimeoutError:
            return JSONResponse({"error": "碎片正在被另一个操作写入，请稍后再试。"}, status_code=503)
        try:
            found = await run_in_threadpool(nodes.hints, study, text, result["id"])
        except Exception:
            found = []  # 提示只是附带信息，失败不影响已存下的碎片
        return JSONResponse({"id": result["id"], "status": result["status"], "hints": found})

    def node_get(request):
        from . import nodes
        try:
            return JSONResponse(nodes.node_detail(study, request.path_params["id"]))
        except KeyError:
            return JSONResponse({"error": "找不到这个节点。"}, status_code=404)
        except Exception:
            log.exception("节点读取失败")
            return JSONResponse({"error": "节点暂时无法读取。"}, status_code=500)

    def course_redirect(request):
        course = request_course(request)
        target = f"/c/{quote(course.id, safe='')}/"
        if request.url.query:
            target += "?" + request.url.query
        return RedirectResponse(target, status_code=307)

    routes = [Route("/health", health), Route("/api/courses", courses_get),
              Route("/api/network", network_get), Route("/api/fragments", fragments_get), Route("/api/capture", capture_post, methods=["POST"]),
              Route("/api/node/{id}", node_get)]
    for prefix in ("", "/c/{course}"):
        routes.extend([
            Route(prefix + "/api/materials/{sid}", material_get),
            Route(prefix + "/api/resolve/{sid}/{printed}", resolve),
            Route(prefix + "/api/page/{sid}/{pdf}.png", page),
            Route(prefix + "/api/printed/{sid}/{pdf}", printed),
            Route(prefix + "/assets/{path:path}", static),
        ])
    routes.extend([
        Route("/c/{course}/api/course", course_get), Route("/c/{course}/api/lesson/{unit}", lesson_get),
        Route("/c/{course}/api/attempts/{unit}", attempts_get),
        Route("/c/{course}/api/attempt", attempt, methods=["POST"]), Route("/c/{course}/api/events", events),
        Route("/", static), Route("/c/{course}/", static), Route("/c/{course}", course_redirect),
    ])
    return Starlette(routes=routes)


def _probe(base: str) -> dict | None:
    try:
        with build_opener(ProxyHandler({})).open(base + "/health", timeout=0.5) as response:
            return json.loads(response.read(65536).decode("utf-8"))
    except HTTPError:
        return {}
    except URLError as exc:
        reason = exc.reason
        if isinstance(reason, ConnectionRefusedError) or getattr(reason, "errno", None) in {errno.ECONNREFUSED, 10061}:
            return None
        if isinstance(reason, TimeoutError):
            # Windows may take longer than 0.5 s to reject an unused port.
            try:
                from urllib.parse import urlparse
                parsed = urlparse(base)
                with socket.socket() as probe:
                    probe.bind((parsed.hostname or "127.0.0.1", parsed.port or 80))
                return None
            except OSError:
                pass
        return {}
    except (ValueError, OSError):
        return {}


def ensure_viewer(course_or_study: Course | Study, *, host: str | None = None) -> str:
    """复用同学习库阅读器；空闲端口启动后台服务，冲突时提示 vault.yaml viewer.port。"""
    study = course_or_study.study if isinstance(course_or_study, Course) else course_or_study
    port = study.viewer_port()
    bind_host = (host if host is not None else study.viewer_host()).strip()
    if bind_host == "*":
        bind_host = "0.0.0.0"
    probe_host = "127.0.0.1" if _is_wildcard_host(bind_host) else _format_host(bind_host)
    base = f"http://{probe_host}:{port}"
    expected = _health(study)
    with _start_lock:
        entry = _servers.get(port)
        if entry is not None and entry[1].is_alive() and len(entry) >= 3 and entry[2] != bind_host:
            entry[0].should_exit = True
            entry[1].join(timeout=3)
            _servers.pop(port, None)
            entry = None
        health = _probe(base)
        if health is not None:
            if isinstance(health, dict) and all(health.get(k) == expected[k] for k in ("app", "root")):
                return base
            raise RuntimeError(f"端口 {port} 已由其他服务或学习库占用，请在 vault.yaml 设置不同的 viewer.port。")
        failures = []
        if entry is None or not entry[1].is_alive():
            import uvicorn
            config = uvicorn.Config(create_app(study), host=bind_host, port=port,
                                    log_level="warning", access_log=False, log_config=None)
            server = uvicorn.Server(config)

            def run():
                try:
                    server.run()
                except BaseException as exc:
                    failures.append(exc)
                    log.warning("阅读器启动失败：%s", exc)

            thread = threading.Thread(target=run, name=f"study-viewer-{port}", daemon=True)
            _servers[port] = (server, thread, bind_host)
            thread.start()
        thread = _servers[port][1]
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            if failures:
                raise RuntimeError(f"阅读器在端口 {port} 启动失败：{failures[0]!r}。可在 vault.yaml 设置不同的 viewer.port。")
            health = _probe(base)
            if isinstance(health, dict) and all(health.get(k) == expected[k] for k in ("app", "root")):
                return base
            if health or not thread.is_alive():
                raise RuntimeError(f"阅读器端口 {port} 已被其他服务占用，请在 vault.yaml 设置不同的 viewer.port。")
            time.sleep(0.05)
        raise RuntimeError(f"阅读器在 8 秒内未就绪（端口 {port}），请检查 vault.yaml 的 viewer.port 和本地端口。")
