import json
import math
import os
import subprocess
import sys
from urllib.parse import quote
from xml.etree import ElementTree as ET

import pytest
from mcp.server.mcpserver.exceptions import ToolError
from starlette.testclient import TestClient

from study_harness import figure, lessons, lint, paths, schemas, store, viewer_http

from .test_nodes import write_note


@pytest.fixture
def fig():
    return {"v": 1, "id": "demo-figure", "x": [-4, 4], "y": [-2, 6],
            "items": [{"type": "function", "y": "x^2"}]}


def test_shared_expression_cases():
    cases = json.loads((paths.SCHEMAS_DIR / "widgets/figure-expr.cases.json").read_text(encoding="utf-8"))
    for case in cases["values"]:
        actual = figure.compile_expr(case["expr"], case["env"])(case["env"])
        if case["value"] is None:
            assert actual is None, case
        else:
            assert actual == pytest.approx(case["value"], rel=1e-12, abs=1e-12), case
    for case in cases["errors"]:
        with pytest.raises(figure.FigureError) as error:
            figure.compile_expr(case["expr"], case["env"])
        assert case["error"] in str(error.value), case
    assert figure.compile_expr(3.5, ())({}) == 3.5
    assert figure.compile_expr(math.inf, ())({}) is None
    assert figure.compile_expr("exp(1000)", ())({}) is None
    assert figure.compile_expr("1/exp(1000)", ())({}) == 0


def test_checks_all_expression_contexts(fig):
    fig["params"] = [{"name": "a", "min": 0, "max": 1, "value": 0.5}]
    fig["items"] = [
        {"type": "function", "y": "x + a + P.x", "domain": ["a", "x"], "labelAt": "x"},
        {"type": "parametric", "x": "t + P.y", "y": "t + x", "t": ["t", 4]},
        {"type": "area", "top": "x + P.y", "bottom": "t", "x": ["x", 1]},
        {"type": "bars", "data": [["P.x", "t"]]},
        {"type": "point", "id": "Q", "at": [0, "Q.x"]},
        {"type": "point", "id": "P", "movable": True, "at": [1, 2]},
        {"type": "vector", "from": ["x", 0], "to": [0, "P.y"]},
        {"type": "segment", "from": [0, 0], "to": ["x", 0]},
        {"type": "line", "through": [[0, "t"], [1, 0]]},
        {"type": "circle", "center": [0, "a"], "r": "t"},
        {"type": "polygon", "points": [[0, 0], [1, "t"], ["P.x", 1]]},
        {"type": "text", "at": ["x", 0], "tex": "hello"},
    ]
    fig["readouts"] = [{"label": "P_x", "value": "P.x"}, {"label": "t", "value": "t"}]
    assert schemas.validate_widget("figure", fig) == []
    errors = figure.check(fig)
    fields = ["domain[1]", "labelAt", "y", "t[0]", "bottom", "x[0]", "data[0][1]", "at[1]",
              "from[0]", "to[0]", "through[0][1]", "r", "points[1][1]", "at[0]", "value"]
    assert len(errors) == len(fields)
    assert all(f"的 {field}：未知名称" in error for field, error in zip(fields, errors, strict=True))


def test_checks_identity_and_ranges(fig):
    fig.update(x=[1, 1], y=[2, 1], params=[
        {"name": "t", "min": 1, "max": 0, "value": 3},
        {"name": "t", "min": 0, "max": 1, "value": 1, "step": 2},
    ], items=[
        {"type": "point", "movable": True, "at": ["1", 2]},
        {"type": "point", "id": "t", "at": [0, 0]},
        {"type": "point", "id": "t", "at": [1, 2]},
        {"type": "point", "id": "sin", "at": [1, 2]},
    ])
    errors = "\n".join(figure.check(fig))
    for message in ("x[0] 必须小于", "y[0] 必须小于", "min 必须小于", "value 必须在", "step 不能大于",
                    "参数名称重复 t", "保留名称 t", "保留名称 sin", "点 id 重复 t", "与参数名称重复 t",
                    "可拖动点必须有 id", "坐标必须是纯数字"):
        assert message in errors


SVG = {"s": "http://www.w3.org/2000/svg"}


def test_svg_all_items_and_determinism(fig):
    fig.update(title="**图示** `$x^2$`", caption="面积 $\\alpha$ & 值", axes=False, grid=False,
               params=[{"name": "a", "value": 1.5, "min": 0, "max": 4}],
               readouts=[{"label": r"P_x", "value": "P.x + a", "digits": 2}],
               items=[
                   {"type": "function", "y": "1/(x-0.031)", "style": "dashed"},
                   {"type": "parametric", "x": "cos(t)", "y": "sin(t)", "t": [0, "2*pi"]},
                   {"type": "area", "top": "1+x^2", "x": [-1, 1]},
                   {"type": "bars", "data": [[2, "a"]]},
                   {"type": "point", "at": [0, 0]},
                   {"type": "point", "at": [1, 2], "movable": True, "id": "P"},
                   {"type": "vector", "to": ["P.x", "P.y"]},
                   {"type": "segment", "from": [-1, -1], "to": [1, 2]},
                   {"type": "line", "through": [[-1, 2], [1, 2]]},
                   {"type": "circle", "center": [0, 2], "r": 1, "fill": True},
                   {"type": "polygon", "points": [[-1, 2], [0, 2], [0, 3]]},
                   {"type": "text", "at": [0, 4], "tex": r"\mathbf{v}<1 & 2"},
               ])
    assert not (schemas.validate_widget("figure", fig) or figure.check(fig))
    svg = figure.render_svg(fig)
    assert svg == figure.render_svg(json.loads(json.dumps(fig)))
    assert "&lt;1 &amp; 2" in svg
    root = ET.fromstring(svg)  # noqa: S314 — generated locally by render_svg
    assert root.attrib["role"] == "img" and root.attrib["width"] == "640"
    assert [child.text for child in root[:2]] == ["图示 x²", "面积 α & 值"]
    groups = root.findall("s:g", SVG)
    assert len(groups) == 1 and groups[0].attrib["clip-path"] == "url(#plot)"
    plot = groups[0]
    func, parametric = plot.findall("s:path", SVG)
    assert func.attrib["d"].count("M") > 1 and func.attrib["stroke-dasharray"] == "6 4"
    assert parametric.attrib["stroke"] == "#2a6fb5"
    area, arrow, polygon = plot.findall("s:polygon", SVG)
    assert area.attrib["fill-opacity"] == "0.18"
    assert len(arrow.attrib["points"].split()) == 3
    assert polygon.attrib["fill-opacity"] == "0.15"
    bar = plot.find("s:rect", SVG)
    assert bar is not None and bar.attrib["stroke-width"] == "1"
    point, movable = plot.findall("s:circle", SVG)
    assert point.attrib["r"] == "4.5" and point.attrib["fill"] == "#2b2720"
    assert movable.attrib["r"] == "6" and movable.attrib["fill"] == "#fbf8f0"
    vector, segment, line = plot.findall("s:line", SVG)
    assert vector.attrib["stroke"] == "#2a6fb5"
    assert segment.attrib["stroke"] == line.attrib["stroke"] == "#2b2720"
    assert line.attrib["x1"] == "0" and line.attrib["x2"] == "640" and line.attrib["stroke-width"] == "1.5"
    ellipse = plot.find("s:ellipse", SVG)
    assert ellipse is not None and ellipse.attrib["rx"] == "80" and ellipse.attrib["ry"] == "40"
    bold = plot.find("s:text/s:tspan", SVG)
    assert bold is not None and bold.attrib["font-weight"] == "700" and bold.text == "v"
    assert any("a = 1.5   Pₓ = 2.50" in "".join(t.itertext()) for t in root.findall("s:text", SVG))


@pytest.mark.parametrize("bounds,height,radius", [
    (([-10, 10], [-10, 10]), "560", "28"),
    (([-10, 10], [-1, 1]), "160", "32"),
    (([-4, 4], [-2, 2]), "320", "80"),
])
def test_equal_axes_expand_symmetrically(fig, bounds, height, radius):
    fig.update(x=bounds[0], y=bounds[1], equal=True, items=[{"type": "circle", "center": [0, 0], "r": 1}])
    root = ET.fromstring(figure.render_svg(fig))  # noqa: S314 — generated locally by render_svg
    assert root.attrib["height"] == height
    ellipse = root.find("s:g/s:ellipse", SVG)
    assert ellipse is not None and ellipse.attrib["rx"] == ellipse.attrib["ry"] == radius
    assert float(ellipse.attrib["cy"]) == float(height) / 2
    assert ellipse.attrib["cx"] == "320"


def test_equal_axes_handle_extreme_finite_bounds(fig):
    fig.update(x=[0, 5e-324], y=[-1e308, 1e308], equal=True)
    assert figure.check(fig) == []
    svg = figure.render_svg(fig)
    assert 'height="560"' in svg
    assert '="nan"' not in svg and '="inf"' not in svg


def test_svg_label_positions(fig):
    fig.update(x=[0, 8], y=[0, 8], axes=False, grid=False, items=[
        {"type": "function", "y": "2", "domain": [0, 4], "label": "f"},
        {"type": "function", "y": "2", "label": "g", "labelAt": 3},
        {"type": "point", "at": [2, 2], "label": "P"},
        {"type": "segment", "from": [1, 1], "to": [3, 3], "label": "S"},
        {"type": "vector", "to": [2, 2], "label": "V"},
        {"type": "circle", "center": [2, 2], "r": 2, "label": "C"},
        {"type": "polygon", "points": [[0, 0], [0, 3], [3, 0]], "label": "Q"},
        {"type": "area", "x": [0, 4], "top": "3", "bottom": "1", "label": "A"},
        {"type": "bars", "data": [[2, 3], [3, 1]], "label": "B"},
    ])
    root = ET.fromstring(figure.render_svg(fig))  # noqa: S314 — generated locally by render_svg
    positions = {el.text: (el.attrib["x"], el.attrib["y"]) for el in root.findall("s:g/s:text", SVG)}
    assert positions == {
        "f": ("268.8", "217.6"), "g": ("240", "217.6"),
        "P": ("179.2", "220.8"), "S": ("179.2", "220.8"), "V": ("179.2", "220.8"),
        "C": ("280", "180"), "Q": ("80", "280"), "A": ("160", "240"), "B": ("160", "177.6"),
    }


@pytest.mark.parametrize("tex,expected", [
    (r"\alpha\Gamma\times\beta\leq\infty", "αΓ×β≤∞"),
    (r"\boldsymbol{v}+\vec{w}", "v+w⃗"),
    (r"x^2+x^{-1}+x^n+x^{ab}+x^{aA}", "x²+x⁻¹+xⁿ+xᵃᵇ+x^(aA)"),
    (r"x_1+x_{ij}+x_{ab}", "x₁+xᵢⱼ+x_(ab)"),
    (r"\sqrt{x}+\sqrt{x+1}+\frac{a}{b}+\frac{x+1}{x^2}", "√x+√(x+1)+a/b+(x+1)/(x²)"),
    (r"\text{hello}\,\mathrm{world}\;\quad\foo{!}", "hello world  foo!"),
    (r"\pi\cdot x\ge\pm1\ne x\approx y", "π· x≥±1≠ x≈ y"),
])
def test_tex_to_text(tex, expected):
    assert figure.tex_to_text(tex) == expected


def test_figure_save(fig, vault, monkeypatch):
    first = figure.figure_save(fig, "../图 A")
    assert first == {"path": "图示/图 A.svg", "embed": "![[图示/图 A.svg]]"}
    path = vault.root / first["path"]
    assert path.read_text(encoding="utf-8") == figure.render_svg(fig)
    timestamp = path.stat().st_mtime_ns
    assert figure.figure_save(fig, "../图 A") == first
    assert path.stat().st_mtime_ns == timestamp
    fig["items"][0]["y"] = "x^3"
    with pytest.raises(ToolError, match="已有同名图.*overwrite=true"):
        figure.figure_save(fig, "../图 A")
    assert path.stat().st_mtime_ns == timestamp
    assert figure.figure_save(fig, "../图 A", overwrite=True) == first
    assert path.read_text(encoding="utf-8") == figure.render_svg(fig)

    monkeypatch.setattr(type(vault), "vault_config", lambda self: {"folders": {"figure": "素材/图"}})
    assert figure.figure_save(fig, "图 B")["path"] == "素材/图/图 B.svg"
    fig["y"] = [1, 0]
    fig["items"][0]["y"] = "unknown"
    with pytest.raises(ToolError) as error:
        figure.figure_save(fig, "图 B")
    assert "y[0]" in str(error.value) and "未知名称 unknown" in str(error.value)
    with pytest.raises(ToolError, match="校验失败"):
        figure.figure_save({"id": "bad"}, "图 C")


def test_figure_save_folder_must_stay_in_vault(fig, vault, monkeypatch):
    monkeypatch.setattr(type(vault), "vault_config", lambda self: {"folders": {"figure": "../outside"}})
    with pytest.raises(ToolError, match="库内相对目录"):
        figure.figure_save(fig, "x")
    assert not (vault.root.parent / "outside").exists()


@pytest.fixture
def lesson(course, monkeypatch):
    store.write_yaml(course.outline_yaml, {"v": 1, "course": course.id, "units": [
        {"id": "u1", "title": "图示", "pages": {"sid": "demo-book", "printed": [78, 80]}},
    ]})
    monkeypatch.setattr(viewer_http, "ensure_viewer", viewer_http.viewer_url)
    return course


def _lesson_md(fig):
    return "# 图示\n\n```widget:figure\n" + store.dumps_json(fig) + "```"


def test_figure_lesson_saves_ungraded(fig, lesson):
    md = _lesson_md(fig)
    assert lessons.lesson_save("u1", md)["ok"]
    assert lessons.lesson_get("u1")["md"] == md
    result = lessons.lesson_save("u1", md, {fig["id"]: {"kind": "numeric", "expected": "2"}})
    assert not result["ok"] and any("kind 与组件类型不兼容" in error for error in result["errors"])


@pytest.mark.parametrize("item,message", [
    ({"type": "circle", "center": [0, 0]}, "L3: 组件不符合 schema"),
    ({"type": "function", "y": "x + q"}, "L3: 图 demo-figure：items[0]（function）的 y：未知名称 q"),
    ({"type": "point", "movable": True, "at": [1, 0]}, "L3: 图 demo-figure：items[0]（point）：可拖动点必须有 id"),
])
def test_figure_lesson_errors(fig, lesson, item, message):
    fig["items"] = [item]
    result = lessons.lesson_save("u1", _lesson_md(fig))
    assert not result["ok"] and any(message in error for error in result["errors"])
    assert not lesson.lesson_md("u1").exists()


def test_figure_lesson_tex_fields(fig, lesson, monkeypatch):
    bad = r"\badfigurecommand"
    fig["title"] = "**$x$**"
    fig["caption"] = f"$x+{bad}$"
    fig["params"] = [{"name": "a", "min": 0, "max": 1, "value": 1, "label": bad}]
    fig["readouts"] = [{"label": bad, "value": "a"}]
    fig["items"][0]["label"] = bad
    fig["items"].append({"type": "text", "at": [1, 1], "tex": bad})
    script = paths.KATEX_LINT
    if not (script.parent.parent / "node_modules" / "katex").is_dir() or not lint.shutil.which("node"):
        # Exercise the same subprocess protocol when KaTeX is absent from the checkout.
        monkeypatch.setattr(lint.shutil, "which", lambda _: sys.executable)
        monkeypatch.setattr(type(script), "is_dir", lambda self: self.name == "katex" or os.path.isdir(self))

        def run(command, *, input, **kwargs):
            segments = json.loads(input)
            assert segments[0] == {"tex": "x", "display": False}
            assert all(not segment["display"] for segment in segments)
            return subprocess.CompletedProcess(command, 0, stdout=json.dumps([
                {"i": i, "error": "Unknown command" if bad in segment["tex"] else None}
                for i, segment in enumerate(segments)
            ]))

        monkeypatch.setattr(lint.subprocess, "run", run)
    result = lessons.lesson_save("u1", _lesson_md(fig))
    assert not result["ok"]
    fields = ("caption", "params[0].label", "readouts[0].label", "items[0].label", "items[1].tex")
    assert len(result["errors"]) == len(fields)
    for field in fields:
        assert any(f"L3: 组件 {field}：KaTeX 公式解析失败" in error for error in result["errors"])


def test_note_embeds_resolve_and_preserve_mermaid(vault):
    for name in ("图示/几何 图.svg", "a/sample.png", "b/sample.png", "long/sample.png", ".study/sample.png", "sample-root.png"):
        store.atomic_write_text(vault.root / name, "image")
    mermaid = '```mermaid\ngraph LR\nA["![[sample.png]]"] --> B["%% comment %%"]\n```'
    write_note(vault, "10-概念与定理", "图像", {"id": "image-note"},
               "![[图示/几何 图.svg|坐标 & 轴]]\n\n![[sample.png|300]]\n\n![[b/sample.png|]]\n\n"
               "![[sample-root.png]]\n\n![[missing.png|图没找到]]\n\n" + mermaid + "\n")
    with TestClient(viewer_http.create_app(vault)) as client:
        md = client.get("/api/node/image-note").json()["md"]
    assert f"![坐标 & 轴](/api/vault-file/{quote('图示/几何 图.svg')})" in md
    assert "![sample](/api/vault-file/a/sample.png)" in md
    assert "![sample](/api/vault-file/b/sample.png)" in md
    assert "![sample-root](/api/vault-file/sample-root.png)" in md
    assert "图没找到" in md and mermaid in md


def test_note_preserves_mermaid_whitespace_and_hides_commented_fences(vault):
    mermaid = '  ```mermaid\n  graph LR\n  A --> B\n  ```  \n'
    hidden_fence = '%%\n```mermaid\ngraph LR\nhidden --> preview\n```\n%%\n\n'
    write_note(vault, "10-概念与定理", "图表", {"id": "diagram-note"}, hidden_fence + mermaid)
    with TestClient(viewer_http.create_app(vault)) as client:
        got = client.get("/api/node/diagram-note")
    assert got.status_code == 200 and got.json()["md"] == mermaid


def test_vault_file_route(vault, tmp_path):
    svg = '<svg xmlns="http://www.w3.org/2000/svg"/>'
    for name in ("图示/几何 图.svg", "图示/note.txt", ".study/hidden.svg", "图示/.hidden.svg"):
        store.atomic_write_text(vault.root / name, svg)
    store.atomic_write_text(tmp_path / "outside.svg", svg)
    with TestClient(viewer_http.create_app(vault)) as client:
        got = client.get(f"/api/vault-file/{quote('图示/几何 图.svg')}")
        assert got.status_code == 200 and got.text == svg
        assert got.headers["content-type"] == "image/svg+xml"
        assert got.headers["cache-control"] == "no-cache"
        assert got.headers["x-content-type-options"] == "nosniff"
        assert got.headers["content-security-policy"] == "default-src 'none'; style-src 'unsafe-inline'; img-src data:"
        for name in ("../outside.svg", "%2e%2e/outside.svg", ".study/hidden.svg", "图示/.hidden.svg",
                     "图示/note.txt", "missing.svg"):
            assert client.get(f"/api/vault-file/{name}").status_code == 404, name


def test_vault_file_rejects_symlink_outside_or_to_hidden_path(vault, tmp_path):
    out = tmp_path / "outside.svg"
    hidden = vault.root / ".study/hidden.svg"
    out.touch()
    hidden.touch()
    try:
        (vault.root / "outside.svg").symlink_to(out)
        (vault.root / "hidden.svg").symlink_to(hidden)
    except (NotImplementedError, OSError):
        pytest.skip("Symlinks unavailable")
    with TestClient(viewer_http.create_app(vault)) as client:
        assert client.get("/api/vault-file/outside.svg").status_code == 404
        assert client.get("/api/vault-file/hidden.svg").status_code == 404
