import json
import shutil
import subprocess

import pytest

from study_harness import lint, paths, store


@pytest.fixture
def outlined(course):
    store.write_yaml(course.outline_yaml, {"v": 1, "course": course.id, "units": [
        {"id": "u1", "title": "消元", "pages": {"sid": "demo-book", "printed": [78, 80]},
         "extra_sources": [{"sid": "demo-book", "printed": [82, 83]}]},
    ]})
    return course


def test_delimiters_and_display(course, monkeypatch):
    monkeypatch.setattr(lint, "_katex", lambda *args: None)
    result = lint.lint_markdown(course, "正文\\(x\\) 与 \\[y\\]\n$$x\n+ y")
    assert len(result["errors"]) == 5
    assert all(s.startswith("L") for s in result["errors"])
    assert "L2:" in result["errors"][-1]
    assert not lint.lint_markdown(course, "$$x\n+y$$")['errors']


def test_code_and_escaped_dollars_are_ignored(course, monkeypatch):
    calls = []
    monkeypatch.setattr(lint, "_katex", lambda segments, *args: calls.extend(segments))
    md = r'''`\(x\)` and ``a ` \[y\] $bad`` and \$5
~~~~python
\(x\) $$ unclosed
```widget:quiz
{}
```
~~~~~
````
\[y\] $$
````
'''
    result = lint.lint_markdown(course, md)
    assert result == {"errors": [], "warnings": []}
    assert calls == []
    assert lint.extract_widgets(md) == []


def test_pandoc_and_warnings(course, monkeypatch):
    segments = []
    monkeypatch.setattr(lint, "_katex", lambda values, *args: segments.extend(values))
    result = lint.lint_markdown(course, "$ x$ and $x $ and $x$5\n$5 元\n| 数值 | $|x|$ |\n$$a\nb$$\n$x$ and $y$")
    assert any("金额" in w for w in result["warnings"])
    assert any("\\vert" in w and "\\mid" in w for w in result["warnings"])
    assert [s['tex'] for s in segments][-4:] == ['|x|', 'a\nb', 'x', 'y']


def test_widget_json_schema_duplicates_and_transcript(course):
    md = '''```widget:quiz
{'v':1,}
```
~~~widget:quiz
{"v":1,"id":"q","prompt":"题目","kind":"text"}
~~~
```widget:quiz
{"v":1,"id":"q","prompt":"题目","kind":"text"}
```
```widget:unknown
{}
```
'''
    widgets = lint.extract_widgets(md)
    assert widgets[0][3] == 1
    assert "第 2 行" in widgets[0][2] and "列" in widgets[0][2]
    assert "尾逗号" in widgets[0][2] and "单引号" in widgets[0][2]
    errors = lint.lint_markdown(course, md)["errors"]
    assert any("重复" in e for e in errors)
    assert any("schema" in e for e in errors)
    assert len(lint.lint_markdown(course, md, kind="transcript")["errors"]) == 4
    assert "未闭合" in lint.extract_widgets("```widget:quiz\n{}")[0][2]
    assert "对象" in lint.extract_widgets("```widget:quiz\n[]\n```")[0][2]


@pytest.mark.parametrize("prefix, continuation", [
    ("> ", "> "),
    ("> > ", "> > "),
    ("> " * 25, "> " * 25),
    ("- ", "  "),
    ("1. ", "   "),
    ("> - ", ">   "),
    ("- > ", "  > "),
    ("- parent\n\n  - ", "    "),
])
def test_nested_widgets_are_extracted_and_validated(course, prefix, continuation):
    def wrap(body):
        lines = ("```widget:quiz\n" + body + "\n```").splitlines()
        return prefix + lines[0] + "\n" + "\n".join(continuation + line for line in lines[1:])

    obj = {"v": 1, "id": "nested", "prompt": "题目", "kind": "text"}
    md = "## 练习\n\n" + wrap(json.dumps(obj))
    line = md[:md.index("```widget:")].count("\n") + 1
    assert lint.extract_widgets(md) == [("quiz", obj, None, line)]
    assert lint.lint_markdown(course, md)["errors"] == []
    errors = lint.lint_markdown(course, md + "\n\n" + wrap(json.dumps(obj)))["errors"]
    assert any("重复" in error for error in errors)
    errors = lint.lint_markdown(course, wrap('{"v":1,"id":"nested"}'))["errors"]
    assert any("schema" in error for error in errors)
    errors = lint.lint_markdown(course, wrap("{bad}"))["errors"]
    assert any("JSON 解析失败" in error for error in errors)
    assert any("转录" in error for error in lint.lint_markdown(course, md, kind="transcript")["errors"])


@pytest.mark.parametrize("md", [
    "````markdown\n> ```widget:quiz\n> {}\n> ```\n````",
    "> ````markdown\n> ```widget:quiz\n> {}\n> ```\n> ````",
    "- ~~~markdown\n  ```widget:quiz\n  {}\n  ```\n  ~~~",
    "    ```widget:quiz\n    {}\n    ```",
    "- example\n\n      ```widget:quiz\n      {}\n      ```",
    "<pre>\n```widget:quiz\n{}\n```\n</pre>",
])
def test_literal_widget_fences_in_nonwidget_code_are_ignored(course, md):
    assert lint.extract_widgets(md) == []
    assert lint.lint_markdown(course, md)["errors"] == []


@pytest.mark.parametrize("opening, closing", [
    ("```widget:quiz", "```"),
    ("  ~~~~widget:quiz", "  ~~~~~"),
    ("```widget:quiz title=exercise", "```"),
    ("~~~widget&#58;quiz", "~~~"),
])
def test_supported_widget_fence_forms(course, opening, closing):
    obj = {"v": 1, "id": "q", "prompt": "题目", "kind": "text"}
    md = "标题\r\n\r\n" + opening + "\r\n" + json.dumps(obj) + "\r\n" + closing
    assert lint.extract_widgets(md) == [("quiz", obj, None, 3)]
    assert lint.lint_markdown(course, md)["errors"] == []


@pytest.mark.parametrize("md", [
    "> ```widget:quiz\n> {}\n\noutside",
    "- ```widget:quiz\n  {}\n\noutside",
    "> > ```widget:quiz\n> > {}",
])
def test_nested_widget_fences_still_require_explicit_close(md):
    assert "未闭合" in lint.extract_widgets(md)[0][2]


def test_cites(outlined):
    md = "[出处](cite:demo-book/78) [补充](cite:demo-book/82)\n[越界](cite:demo-book/81)\n[未知](cite:no-book/78)\n[页码](cite:demo-book/999)\ncite:demo-book/78\n`cite:bad/1`"
    result = lint.lint_markdown(outlined, md, unit="u1")
    assert len(result["errors"]) == 2
    assert len(result["warnings"]) == 2
    assert any(w.startswith("L2:") for w in result["warnings"])
    assert lint.labels.printed_to_pdf(outlined.index('demo-book'), 78) == 98
    meta = outlined.meta()
    meta['materials'].append({'id': 'unindexed', 'type': 'pdf', 'title': '没有索引'})
    store.write_yaml(outlined.course_yaml, meta)
    assert lint.lint_markdown(outlined, '[来源](cite:unindexed/1)')['errors']


def test_katex_single_batch_and_failure(course, monkeypatch, tmp_path):
    script = tmp_path / 'viewer/scripts/katex-lint.mjs'
    script.parent.mkdir(parents=True)
    (script.parent.parent / 'node_modules/katex').mkdir(parents=True)
    store.atomic_write_text(script, '')
    monkeypatch.setattr(paths, 'KATEX_LINT', script)
    monkeypatch.setattr(shutil, 'which', lambda _: 'node')
    calls = []

    def run(args, **kwargs):
        calls.append((args, kwargs))
        return subprocess.CompletedProcess(args, 0, '[{"i":1,"error":"bad tex"}]', '')

    monkeypatch.setattr(subprocess, 'run', run)
    result = lint.lint_markdown(course, '$x$\n$$bad$$')
    assert len(calls) == 1
    assert json.loads(calls[0][1]['input']) == [{'tex': 'x', 'display': False}, {'tex': 'bad', 'display': True}]
    assert calls[0][1]['timeout'] == 20
    assert 'L2:' in result['errors'][0]

    def fail(*args, **kwargs):
        raise subprocess.TimeoutExpired('node', 20)

    monkeypatch.setattr(subprocess, 'run', fail)
    result = lint.lint_markdown(course, '$x$ $y$')
    assert result['errors'] == []
    assert len(result['warnings']) == 1 and '未做 KaTeX 校验' in result['warnings'][0]
    monkeypatch.setattr(shutil, 'which', lambda _: None)
    assert len(lint.lint_markdown(course, '$x$')['warnings']) == 1


def test_library_cites_pdf_ranges_and_tracks(outlined):
    from study_harness import pages, tracks

    meta = outlined.meta()
    meta['materials'] = []
    store.write_yaml(outlined.course_yaml, meta)
    assert lint.lint_markdown(outlined, '[库中材料](cite:demo-book/78)', unit='u1') == {
        'errors': [], 'warnings': []}
    index = outlined.index('demo-book')
    index['labels'] = [{'pdf': [1, 60], 'style': 'arabic', 'start': 1, 'prefix': '1-'},
                       {'pdf': [61, 120], 'style': 'arabic', 'start': 1, 'prefix': '2-'}]
    store.write_json(outlined.index_json('demo-book'), index)
    store.write_yaml(outlined.outline_yaml, {'v': 1, 'course': outlined.id, 'units': [
        {'id': 'u1', 'title': 'PDF 范围', 'pages': {'sid': 'demo-book', 'pdf': [61, 62]},
         'extra_sources': [{'sid': 'demo-book', 'printed': ['2-4', '2-5']}]},
    ]})
    result = lint.lint_markdown(outlined, '[页](cite:demo-book/2-1) [补充](cite:demo-book/2-4)', unit='u1')
    assert result == {'errors': [], 'warnings': []}
    assert lint.lint_markdown(outlined, '[外](cite:demo-book/2-3)', unit='u1')['warnings']
    tracks.track_create('sidebar', '支线', '扩展阅读', ['举例'])
    track = outlined.study.course('sidebar')
    outline = track.outline()
    outline['units'][0]['pages'] = {'sid': 'demo-book', 'pdf': [61, 62]}
    store.write_yaml(track.outline_yaml, outline)
    assert lint.lint_markdown(track, '[任意页](cite:demo-book/2-3)', unit='s1') == {'errors': [], 'warnings': []}
    assert lint.lint_markdown(track, '[不存在](cite:missing/1)', unit='s1')['errors']
    pages.source_attach('demo-book')
    tracks.track_update(promote=True)
    assert lint.lint_markdown(track, '[外](cite:demo-book/2-3)', unit='s1')['warnings']


def test_real_katex(course):
    if not shutil.which('node') or not paths.KATEX_LINT.is_file() or not (paths.KATEX_LINT.parent.parent / 'node_modules/katex').is_dir():
        pytest.skip('node/KaTeX 尚未安装')
    result = lint.lint_markdown(course, r'$\frac{1}{2}$ and $\notARealCommand{x}$')
    assert len(result['errors']) == 1
    assert 'KaTeX' in result['errors'][0]
    assert result['warnings'] == []


def test_widget_text_math_is_checked(course, monkeypatch):
    segments = []
    monkeypatch.setattr(lint, "_katex", lambda values, *args: segments.extend(values))
    good = {"v": 1, "id": "q", "kind": "mcq", "prompt": r"求 $\frac{1}{2}+x$", "reveal": r"因为 $\ell_{21}$",
            "choices": [{"id": "a", "text": r"$\boldsymbol{v}$"}, {"id": "b", "text": "无"}]}
    md = "正文 $y$\n\n```widget:predict\n" + json.dumps(good, ensure_ascii=False) + "\n```\n"
    result = lint.lint_markdown(course, md)
    assert result["errors"] == []
    assert [s["tex"] for s in segments] == ["y", r"\frac{1}{2}+x", r"\ell_{21}", r"\boldsymbol{v}"]
    assert segments[1]["line"] == 3
    # Single backslashes in JSON silently become control characters: \f, \t, \n …
    body = r'{"v":1,"id":"q","kind":"text","prompt":"$\frac{1}{2} \times x \neq 0$ 与 \\(x\\)"}'
    errors = lint.lint_markdown(course, "```widget:quiz\n" + body + "\n```\n")["errors"]
    assert any("反斜杠" in e and e.startswith("L1:") for e in errors)
    assert any(r"\(" in e for e in errors)
    plain = r'{"v":1,"id":"q","kind":"text","prompt":"第一行\n第二行 $x$"}'
    assert lint.lint_markdown(course, "```widget:quiz\n" + plain + "\n```\n")["errors"] == []
    norms = r'{"v":1,"id":"q","kind":"text","prompt":"按 $\\|\\boldsymbol{v}\\|$、$\\|\\boldsymbol{w}\\|$ 输入"}'
    assert lint.lint_markdown(course, "```widget:quiz\n" + norms + "\n```\n") == {"errors": [], "warnings": []}
