from __future__ import annotations

import re

import pytest
from hypothesis import HealthCheck, given, settings, strategies as st
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from study_harness import notes, store


def _create(vault, id="column-space", title="列空间", **kwargs):
    return notes.note_upsert("concept", id, title, **kwargs)


def _outline(course):
    store.write_yaml(course.outline_yaml, {"v": 1, "course": course.id, "units": [
        {"id": "u1", "title": "向量", "chapter": "第一章", "pages": {"sid": "demo-book", "printed": [1, 2]}, "concepts": ["column-space", "missing"]},
        {"id": "u2", "title": "消元", "chapter": "第二章", "pages": {"sid": "demo-book", "printed": [3, 4]}},
        {"id": "u3", "title": "求逆", "chapter": "第二章", "pages": {"sid": "demo-book", "printed": [5, 6]}},
        {"id": "u4", "title": "行列式", "chapter": "第三章", "pages": {"sid": "demo-book", "printed": [7, 8]}},
    ]})
    store.write_json(course.progress_json, {"v": 1, "units": {"u1": {"state": "done"}, "u2": {"state": "active"},
                      "u3": {"state": "ready"}, "u4": {"state": "locked"}},
                      "bookmark": {"unit": "u2", "anchor": "第二步", "note": "继续练习", "at": "2026-10-21T10:00:00+08:00"}})


def test_create_merge_and_lookup(vault):
    result = _create(vault, sections={"一句话直觉": "列向量的所有线性组合", "个人扩展": "我的额外段落"})
    assert result["created"]
    assert result["path"] == "10-概念与定理/列空间.md"
    got = notes.note_get("column-space")
    assert got["frontmatter"]["courses"] == ["demo"]
    assert got["frontmatter"]["understanding"] == "empty"
    assert not got["protected_filled"]
    assert "%% 用自己的话写…… %%" in got["sections"]["我的理解"]
    result = _create(vault, fields={"aliases": ["Col A", "Column space"], "compute": 3},
                     sections={"形式定义": "定义正文"}, expected_sha=got["sha"])
    assert not result["created"]
    merged = notes.note_get("column-space")
    assert "列向量" in merged["sections"]["一句话直觉"]
    assert "我的额外段落" in merged["sections"]["个人扩展"]
    assert notes.note_find("c OL a")["matches"][0]["id"] == "column-space"
    assert notes.note_find("定义 正文")["matches"][0]["id"] == "column-space"
    assert notes.note_find("列空间", kind="exercise")["matches"] == []


def test_sha_conflict_and_title_collision(vault):
    original = _create(vault)
    _create(vault, sections={"形式定义": "第二版"})
    path = vault.root / original["path"]
    before = store.read_text(path)
    with pytest.raises(ToolError, match="当前 sha="):
        _create(vault, expected_sha=original["sha"])
    assert store.read_text(path) == before
    with pytest.raises(ToolError, match="占用"):
        _create(vault, id="another")


def test_protected_and_round_trip_format(vault):
    result = _create(vault, sections={"我的理解": "代写内容"})
    assert result["warnings"]
    path = vault.root / result["path"]
    text = store.read_text(path)
    text = text.replace("title: 列空间", 'title: "列空间"  # keep this comment')
    text = text.replace("# 列空间\n\n", "# 列空间\n\n个人前言  \n\n")
    text = text.replace("%% 用自己的话写…… %%", "用户的理解  \n\t\n```python\n## 我的解答\n```\n  ")
    store.atomic_write_text(path, text)
    before = dict(notes._split_body(notes._FM.match(text).string[notes._FM.match(text).end():])[1])["我的理解"]
    _create(vault, fields={"status": "drafted"}, sections={"我的理解": "不允许", "AI 审阅": "请补充例子"})
    after = store.read_text(path)
    assert before in after
    assert 'title: "列空间"  # keep this comment' in after
    assert "个人前言  \n" in after
    got = notes.note_get("column-space")
    assert got["protected_filled"]
    assert got["frontmatter"]["understanding"] == "submitted"
    assert "## 我的解答" in got["sections"]["我的理解"]


@settings(max_examples=45, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(user_text=st.text(alphabet=st.characters(blacklist_categories=("Cs",)), max_size=400),
       edits=st.lists(st.tuples(st.sampled_from(["形式定义", "AI 审阅", "个人补充"]),
                                st.text(alphabet=st.characters(blacklist_categories=("Cs",)), max_size=80)), max_size=5),
       score=st.integers(min_value=0, max_value=5))
def test_protected_section_byte_exact_property(vault, user_text, edits, score):
    # A fence longer than every run in arbitrary text keeps embedded headings,
    # backticks and unmatched fences inside this user-owned section.
    fence = "`" * (max([len(run) for run in re.findall(r"`+", user_text)] + [2]) + 1)
    protected = "## 我的理解\n\n" + fence + "\n" + user_text + "\n" + fence + "\n  \t"
    path = vault.root / "10-概念与定理" / "性质测试.md"
    store.atomic_write_text(path, "---\nid: property\nkind: concept\ntitle: 性质测试\nunderstanding: empty\n"
                                 "understand: 0\ncompute: 0\nprove: 0\nstatus: skeleton\ncourses: []\n---\n"
                                 "个人前言\n\n## 形式定义\n\n原定义\n\n" + protected)
    for name, content in edits or [("AI 审阅", "")]:
        content_fence = "`" * (max([len(run) for run in re.findall(r"`+", content)] + [2]) + 1)
        safe_content = content_fence + "\n" + content + "\n" + content_fence
        notes.note_upsert("concept", "property", "性质测试", fields={"compute": score},
                          sections={name: safe_content, "我的理解": "不得覆盖"})
        actual = store.read_text(path).encode("utf-8")
        assert protected.encode("utf-8") in actual
        assert "个人前言\n\n".encode() in actual


def test_exercise_protected_answer(vault):
    result = notes.note_upsert("exercise", "exercise1", "习题一", sections={"我的解答": "代写"})
    assert result["warnings"]
    assert "%%" in notes.note_get("exercise1")["sections"]["我的解答"]


def test_cites_and_unknown_cite_atomic(vault):
    result = _create(vault, cites=[{"sid": "demo-book", "printed": 78}])
    got = notes.note_get("column-space")
    expected = "[[demo-book.pdf#page=98|Demo §2.3 p.78]]"
    assert got["frontmatter"]["cites"] == [expected]
    assert expected in got["sections"]["出处"]
    before = store.read_text(vault.root / result["path"])
    with pytest.raises(ToolError, match="引用无法解析"):
        _create(vault, cites=[{"sid": "missing", "printed": 1}])
    assert store.read_text(vault.root / result["path"]) == before


def test_map_home_and_log_preserve_markers(vault, course):
    _create(vault)
    _outline(course)
    moc = vault.root / "40-课程" / "演示课程" / "MOC.md"
    store.atomic_write_text(moc, "私人的开头  \n<!-- study:moc:start -->\n旧内容\n<!-- study:moc:end -->\n末尾不动\t")
    notes.moc_regen(course)
    text = store.read_text(moc)
    assert text.startswith("私人的开头  \n") and text.endswith("\n末尾不动\t")
    assert "- [x] u1 向量" in text and "- [ ] u2 消元 ▶" in text and "u4 行列式 🔒" in text
    assert "[[列空间]]" in text and "missing（未建）" in text
    assert "### 第一章" in text and "### 10-概念与定理" in text
    home = vault.root / "00-home.md"
    store.atomic_write_text(home, "前言\n<!-- study:home:start -->旧<!-- study:home:end -->\n个人尾巴  ")
    notes.home_update(vault)
    text = store.read_text(home)
    assert text.startswith("前言\n") and text.endswith("\n个人尾巴  ")
    for content in ["当前主线", "上次停在", "第二步", "继续练习", "今日复习", "下一步", "u3 求逆", f"http://127.0.0.1:{course.viewer_port()}/c/demo/#/lesson/u2"]:
        assert content in text
    result = notes.log_append("今天理解了消元", unit="u2")
    notes.log_append("补记")
    log = store.read_text(vault.root / result["path"])
    assert log.startswith("# 2026-10-21 学习日志")
    assert "## 10:00 · 演示课程 · u2 消元" in log
    assert "今天理解了消元" in log and "补记" in log


def test_missing_markers_creation_and_invalid_markers(vault, course):
    _outline(course)
    result = notes.moc_regen(course)
    assert store.read_text(vault.root / result["path"]).startswith("# 演示课程 课程地图")
    home = vault.root / "00-home.md"
    store.atomic_write_text(home, "个人内容")
    notes.home_update(vault)
    assert store.read_text(home).startswith("个人内容")
    store.atomic_write_text(home, "<!-- study:home:start -->")
    with pytest.raises(ToolError, match="标记"):
        notes.home_update(vault)


def test_crlf_protected_span_and_section_order(vault):
    path = vault.root / "10-概念与定理" / "手写.md"
    protected = "## 我的理解  \r\n\r\n真实理解\t \r\n \t\r\n"
    text = "---\r\nid: handwritten\r\nkind: concept\r\ntitle: 手写\r\nunderstanding: empty\r\n" \
           "understand: 0\r\ncompute: 0\r\nprove: 0\r\nstatus: skeleton\r\ncourses: []\r\n---\r\n" \
           "前言  \r\n\r\n## 用户前段\r\n\r\n前段\r\n\r\n" + protected + "## 用户后段\r\n\r\n后段\r\n"
    store.atomic_write_text(path, text)
    notes.note_upsert("concept", "handwritten", "手写", sections={"AI 审阅": "审阅", "形式定义": "定义"})
    updated = store.read_text(path)
    assert protected.encode("utf-8") in updated.encode("utf-8")
    assert updated.index("## 用户前段") < updated.index("## 我的理解") < updated.index("## 用户后段")
    assert notes.note_get("handwritten")["frontmatter"]["understanding"] == "submitted"


@pytest.mark.parametrize("body", ["正文\n## 我的理解\n覆盖", "```python\n未闭合", "~~~\n未闭合"])
def test_section_boundary_validation_is_atomic(vault, body):
    result = _create(vault)
    path = vault.root / result["path"]
    before = store.read_text(path)
    with pytest.raises(ToolError, match="段落正文"):
        _create(vault, sections={"形式定义": body})
    assert store.read_text(path) == before


def test_register():
    notes.register(MCPServer("test-notes"))


def test_cites_merge_replace_and_library_material(vault):
    index = vault.index('demo-book')
    store.write_json(vault.library_dir / 'other' / 'index.json', {**index, 'id': 'other', 'short': 'Other', 'pdf': '来源/other.pdf'})
    _create(vault, cites=[{'sid': 'demo-book', 'printed': 78}])
    _create(vault, cites=[{'sid': 'other', 'printed': 79}, {'sid': 'demo-book', 'printed': 78}])
    got = notes.note_get('column-space')
    expected = ['[[demo-book.pdf#page=98|Demo §2.3 p.78]]', '[[other.pdf#page=99|Other §2.3 p.79]]']
    assert got['frontmatter']['cites'] == expected
    assert got['sections']['出处'].strip() == '\n'.join('- ' + link for link in expected)
    _create(vault, cites=[])
    assert notes.note_get('column-space')['frontmatter']['cites'] == expected
    _create(vault, cites=[{'sid': 'other', 'printed': 79}], cites_mode='replace')
    assert notes.note_get('column-space')['frontmatter']['cites'] == expected[1:]
    _create(vault, cites=[], cites_mode='replace')
    assert notes.note_get('column-space')['frontmatter']['cites'] == []
    assert not notes.note_get('column-space')['sections']['出处'].strip()
    with pytest.raises(ToolError, match='cites_mode'):
        _create(vault, cites_mode='invalid')


@pytest.mark.parametrize('kind', ['concept', 'definition', 'theorem'])
def test_optional_notation_section_order(vault, kind):
    notes.note_upsert(kind, 'notation', '记号')
    assert '记号与材料对照' not in notes.note_get('notation')['sections']
    notes.note_upsert(kind, 'notation', '记号', sections={'记号与材料对照': 'A 与 T'})
    order = list(notes.note_get('notation')['sections'])
    assert 'AI 审阅' not in order
    assert order.index('用途') < order.index('记号与材料对照') < order.index('相关链接')


def test_home_lists_regular_courses_and_unfinished_tracks(vault, course):
    from study_harness import context, nodes, tracks
    _outline(course)
    other = context.Course(vault, 'calculus')
    store.write_yaml(other.course_yaml, {**course.meta(), 'id': 'calculus', 'title': '微积分'})
    store.write_yaml(other.outline_yaml, {'v': 1, 'course': 'calculus', 'units': [{'id': 'u1', 'title': '极限'}]})
    tracks.track_create('a-paused', '矩阵', '理解矩阵', ['定义'])
    tracks.track_update(status='paused')
    fragment = nodes.capture('维数是什么')
    tracks.track_create('b-active', '维数', '理解维数', ['定义', '例子'], origin={'fragment': fragment['id']})
    tracks.track_create('c-done', '导数', '理解导数', ['定义'])
    tracks.track_update(status='done')
    result = notes.home_update(vault)
    text = store.read_text(vault.root / result['path'])
    assert '演示课程' in text and '微积分' in text and '进度：1/4' in text
    assert '下一步：u1 极限' in text and '开放问题' not in text
    assert '/c/demo/#/lesson/u2' in text and '/c/calculus/' in text
    main, branches = text.split('## 支线')
    assert '[[40-课程/维数/MOC|维数]] · 0/2 站 · 起点 [[维数是什么]]' in branches
    assert '[[40-课程/矩阵/MOC|矩阵]] · 0/1 站 · 已搁置' in branches
    assert branches.index('/c/b-active/') < branches.index('/c/a-paused/')
    assert '/c/a-paused/' not in main and '/c/b-active/' not in main and '/c/c-done/' not in text
    moc = notes.moc_regen(course)
    assert '/c/demo/' in store.read_text(vault.root / moc['path'])


def test_home_empty_vault(vault, course):
    course.course_yaml.unlink()
    result = notes.home_update(vault)
    assert '尚无课程' in store.read_text(vault.root / result['path'])
