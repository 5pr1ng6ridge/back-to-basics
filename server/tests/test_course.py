import sys
import types

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from study_harness import context, course as courses, schemas, store


def outline_for(course, units=None):
    return {"v": 1, "course": course.id, "units": units or [
        {"id": "u1", "title": "第一单元", "pages": {"sid": "demo-book", "printed": [1, 10]}},
        {"id": "u2", "title": "第二单元", "pages": {"sid": "demo-book", "printed": [11, 20]}, "prereqs": ["u1"]},
        {"id": "u3", "title": "第三单元", "pages": {"sid": "demo-book", "printed": [21, 30]}, "prereqs": ["u1", "u2"]},
    ]}


@pytest.fixture
def services(monkeypatch):
    import study_harness
    for name, attribute, fn in [("viewer_http", "ensure_viewer", lambda c: "http://127.0.0.1:4500"),
                                ("srs", "due_count", lambda s: 3), ("attempts", "pending_count", lambda c: 2)]:
        module = types.ModuleType(f"study_harness.{name}")
        setattr(module, attribute, fn)
        if name == "viewer_http":
            module.viewer_url = lambda c: f"http://127.0.0.1:4500/c/{c.id}/"
        monkeypatch.setitem(sys.modules, f"study_harness.{name}", module)
        monkeypatch.setattr(study_harness, name, module, raising=False)


def test_vault_init_idempotent(tmp_path):
    root = tmp_path / "new-vault"
    first = courses.vault_init(str(root))
    assert first["created"] and not first["skipped"]
    study = context.get_study()
    assert study.root == root
    assert all((root / p).is_dir() for p in study.vault_config()["folders"].values())
    home = root / "学习首页.md"
    store.atomic_write_text(home, "用户笔记\n")
    second = courses.vault_init(str(root))
    assert not second["created"]
    assert "学习首页.md" in second["skipped"]
    assert store.read_text(home) == "用户笔记\n"


def test_vault_init_respects_existing_home_path(vault):
    legacy = vault.root / "00-home.md"
    store.atomic_write_text(legacy, "个人首页")
    courses.vault_init(str(vault.root))
    assert store.read_text(legacy) == "个人首页"
    assert not (vault.root / "学习首页.md").exists()


def test_course_create_and_open(vault, services):
    result = courses.course_create("linear", "线性代数")
    assert result["course"]["id"] == "linear"
    selected = context.get_course()
    assert selected.id == "linear"
    assert selected.meta()["created"] == "2026-10-21"
    assert schemas.validate_state("course", selected.meta()) == []
    assert schemas.validate_state("progress", selected.progress()) == []
    with pytest.raises(ToolError):
        courses.course_create("linear", "重复")
    with pytest.raises(ToolError):
        courses.course_create("../escape", "非法")
    assert courses.course_open(course="demo")["course"]["id"] == "demo"


@pytest.mark.parametrize("error", ["duplicate", "cycle", "badpages", "badsid", "badextra", "course", "missingprereq", "reverse"])
def test_outline_semantics_no_write(course, error):
    outline = outline_for(course)
    if error == "duplicate":
        outline["units"][1]["id"] = "u1"
    elif error == "cycle":
        outline["units"][0]["prereqs"] = ["u3"]
    elif error == "badpages":
        outline["units"][0]["pages"]["printed"] = [1, 1000]
    elif error == "badsid":
        outline["units"][0]["pages"]["sid"] = "missing"
    elif error == "badextra":
        outline["units"][0]["extra_sources"] = [{"sid": "missing"}]
    elif error == "course":
        outline["course"] = "another"
    elif error == "missingprereq":
        outline["units"][0]["prereqs"] = ["u999"]
    elif error == "reverse":
        outline["units"][0]["pages"]["printed"] = [10, 1]
    result = courses.outline_save(store.dumps_yaml(outline))
    assert not result["ok"] and result["errors"]
    assert not course.outline_yaml.exists()
    assert not course.progress_json.exists()


def test_progress_unlock_bookmark_preservation(course):
    result = courses.outline_save(store.dumps_yaml(outline_for(course)))
    assert result == {"ok": True, "errors": [], "units": 3}
    assert [u["state"] for u in courses.get_units(course)] == ["ready", "locked", "locked"]
    store.atomic_write_text(course.lesson_md("u1"), "# 课\n")
    active = courses.progress_update("u1", state="active", anchor="直觉", step="intuition")
    assert active["unit"]["lesson"] == "lessons/u1.md"
    assert active["unit"]["started"] == "2026-10-21T10:00:00+08:00"
    courses.progress_update("u1", note="继续这里")
    assert course.progress()["bookmark"]["anchor"] == "直觉"
    done = courses.progress_update("u1", state="done")
    assert done["unlocked"] == ["u2"]
    assert courses.update_progress(course, "u2", state="done")["unlocked"] == ["u3"]
    assert schemas.validate_state("progress", course.progress()) == []
    # Removing a started unit keeps its history, while unstarted units disappear.
    outline = outline_for(course)
    outline["units"] = [outline["units"][0]]
    assert courses.outline_save(store.dumps_yaml(outline))["ok"]
    assert set(course.progress()["units"]) == {"u1", "u2"}
    assert course.progress()["units"]["u1"]["state"] == "done"
    assert courses.outline_get()["units"] == 1
    assert courses.find_unit(course, "u1")["title"] == "第一单元"
    before = store.read_text(course.progress_json)
    with pytest.raises(ToolError):
        courses.progress_update("u1", step="invalid")
    assert store.read_text(course.progress_json) == before
    with pytest.raises(ToolError):
        courses.find_unit(course, "u999")


def test_course_get_shape_compaction_and_invalid(course, services):
    units = [{"id": f"u{i}", "title": f"单元{i}", "pages": {"sid": "demo-book", "printed": [i, i]}}
             for i in range(1, 61)]
    assert courses.outline_save(store.dumps_yaml(outline_for(course, units)))["ok"]
    courses.progress_update("u30", state="active")
    result = courses.course_get()
    assert set(result) >= {"root", "course", "units", "bookmark", "due", "pending", "invalid", "viewer"}
    assert result["due"] == 3 and result["pending"] == 2
    assert result["invalid"] == []
    assert result["course"]["materials"][0]["page_count"] == 120
    assert result["viewer"] == "http://127.0.0.1:4500/c/demo/"
    assert len(result["units"]) == 11 and result["units_total"] == 60
    assert any(u["id"] == "u30" for u in result["units"])
    assert result["unit_counts"] == {"ready": 59, "active": 1}
    store.atomic_write_text(course.index_json("demo-book"), "{}")
    result = courses.course_get()
    assert any("index.json" in entry["file"] for entry in result["invalid"])


def test_course_get_reports_viewer_error(course, services, monkeypatch):
    import study_harness

    def unavailable(selected):
        raise RuntimeError("viewer port busy")

    monkeypatch.setattr(study_harness.viewer_http, "ensure_viewer", unavailable)
    result = courses.course_get()
    assert result["viewer"] is None
    assert result["viewer_error"] == "viewer port busy"
    # Malformed state should be surfaced instead of aborting the summary.
    store.atomic_write_text(course.outline_yaml, "units: [")
    result = courses.course_get()
    assert any("outline.yaml" in entry["file"] for entry in result["invalid"])


def test_reserved_ids_and_explore_creation(vault, tmp_path):
    for cid in ('library', 'explore'):
        with pytest.raises(ToolError, match='保留'):
            courses.course_create(cid, '不能创建')
    explore = courses.ensure_explore(vault)
    assert explore.is_explore
    assert explore.meta()['title'] == '自由探索'
    assert not explore.outline_yaml.exists()
    assert courses.get_units(explore) == []
    assert schemas.validate_state('course', explore.meta()) == []
    stamp = explore.progress_json.stat().st_mtime_ns
    courses.ensure_explore(vault)
    assert explore.progress_json.stat().st_mtime_ns == stamp
    courses.vault_init(str(tmp_path / 'fresh'))
    assert context.get_study().course('explore').is_explore


def test_course_sessions_pin_current_but_share_last(vault, services):
    courses.course_create('other', '另一门课程')
    courses.course_open(course='demo')
    assert context.get_course().id == 'demo'
    # Simulate another process selecting a different course, then restore session A's globals.
    first_root, first_course = context._current_root, context._current_course
    context.reset_for_tests()
    context.open_root(vault.root)
    vault.set_active('other')
    assert context.get_course().id == 'other'
    assert store.read_json(vault.state_json) == {'last': 'other'}
    context._current_root, context._current_course = first_root, first_course
    assert context.get_course().id == 'demo'
    assert context.get_course('other').id == 'other'
    assert vault.last_id() == 'other'
    rows = courses.course_list()
    assert rows['current'] == 'demo' and rows['last'] == 'other'
    assert {c['id'] for c in rows['courses']} == {'demo', 'other'}


def test_relaxed_outline_skip_unlocks_and_shared_sources(course):
    # A material need not be attached to be usable in any outline source field.
    meta = course.meta()
    meta['materials'] = []
    store.write_yaml(course.course_yaml, meta)
    units = [
        {'id': 'bridge-A', 'title': '记号桥接', 'mode': 'bridge', 'prereqs': ['skip.1'],
         'requires_concepts': ['already-known']},
        {'id': 'skip.1', 'title': '已掌握', 'mode': 'skip', 'skip_reason': '已在别课学过'},
        {'id': 'check2', 'title': '诊断', 'mode': 'check', 'prereqs': ['skip.1', 'bridge-A'],
         'pages': {'sid': 'demo-book', 'pdf': [98, 99]},
         'extra_sources': [{'sid': 'demo-book', 'printed': [1, 2]}]},
    ]
    outline = outline_for(course, units)
    outline['skipped'] = [{'sid': 'demo-book', 'printed': [3, 4], 'reason': '略过'}]
    assert courses.outline_save(store.dumps_yaml(outline))['ok']
    rows = courses.get_units(course)
    assert [u['mode'] for u in rows] == ['bridge', 'skip', 'check']
    assert [u['state'] for u in rows] == ['ready', 'ready', 'locked']
    assert 'pages' not in rows[0]
    assert courses.progress_update('bridge-A', state='done')['unlocked'] == ['check2']
    # Adding skip to an existing outline also unlocks previously locked dependents.
    store.write_json(course.progress_json, {'v': 1, 'units': {'bridge-A': {'state': 'locked'}}})
    assert courses.get_units(course)[0]['state'] == 'ready'
    assert courses.outline_save(store.dumps_yaml(outline))['ok']
    assert course.progress()['units']['bridge-A']['state'] == 'ready'
    outline['skipped'][0]['sid'] = 'missing'
    assert not courses.outline_save(store.dumps_yaml(outline))['ok']
    units[1].pop('skip_reason')
    assert not courses.outline_save(store.dumps_yaml(outline_for(course, units)))['ok']


def test_prefixed_and_pdf_outline_ranges(course):
    index = course.index('demo-book')
    index['labels'] = [{'pdf': [1, 60], 'style': 'arabic', 'start': 1, 'prefix': '1-'},
                       {'pdf': [61, 120], 'style': 'arabic', 'start': 1, 'prefix': '2-'}]
    store.write_json(course.index_json('demo-book'), index)
    outline = outline_for(course, [{'id': 'u1', 'title': '第二卷',
                                  'pages': {'sid': 'demo-book', 'printed': ['2-1', '2-10']}}])
    assert courses.outline_save(store.dumps_yaml(outline))['ok']
    outline['units'][0]['pages']['printed'] = ['2-10', '1-1']
    assert not courses.outline_save(store.dumps_yaml(outline))['ok']
    outline['units'][0]['pages'] = {'sid': 'demo-book', 'pdf': [61, 120]}
    assert courses.outline_save(store.dumps_yaml(outline))['ok']
    outline['units'][0]['pages']['pdf'] = [61, 121]
    assert not courses.outline_save(store.dumps_yaml(outline))['ok']


def test_explore_course_get_and_list(vault, services):
    explore = courses.ensure_explore(vault)
    result = courses.course_open(course='explore')
    assert result['kind'] == 'explore' and not result['upgrade_needed']
    assert result['invalid'] == []
    assert result['others'] == [{'id': 'demo', 'title': '演示课程', 'kind': 'course', 'bookmark': None}]
    row = next(c for c in courses.course_list()['courses'] if c['id'] == explore.id)
    assert row['kind'] == 'explore' and row['units_total'] == 0
