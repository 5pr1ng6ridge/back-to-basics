from __future__ import annotations

from copy import deepcopy

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from study_harness import materialmap, schemas, store


@pytest.fixture
def map_data():
    return {"v": 1, "sid": "demo-book", "sections": [
        {"id": "1.1", "title": "向量", "printed": [1, 10], "kind": "core", "concepts": ["vector"]},
        {"id": "1.2", "title": "点积", "printed": [11, 20], "kind": "core", "concepts": ["dot-product"]},
        {"id": "A", "title": "附录", "pdf": [110, 120], "kind": "appendix", "concepts": []},
    ]}


def test_register():
    from mcp.server.mcpserver import MCPServer
    materialmap.register(MCPServer("test-materialmap"))


def test_map_missing_and_roundtrip_without_active_course(vault, map_data, monkeypatch):
    monkeypatch.setattr(type(vault), "active_id", lambda self: None)
    assert materialmap.material_map_get("demo-book") == {"sid": "demo-book", "map": None, "yaml": "", "sections": 0}
    result = materialmap.material_map_save("demo-book", store.dumps_yaml(map_data))
    assert result == {"ok": True, "errors": [], "warnings": [], "sections": 3}
    loaded = materialmap.material_map_get("demo-book")
    assert loaded["map"] == map_data
    assert loaded["sections"] == 3
    assert store.loads_yaml(loaded["yaml"]) == map_data
    assert not schemas.validate_state("map", loaded["map"])
    assert vault.map_yaml("demo-book").is_file()


@pytest.mark.parametrize("change", [
    {"printed": [10, 1]}, {"printed": [1, 101]}, {"pdf": [120, 121]}, {"pdf": [10, 9]},
    {"pdf": [0, 1]}, {"printed": [1, 2], "pdf": [21, 22]}, {},
])
def test_bad_ranges_do_not_overwrite(vault, map_data, change):
    materialmap.material_map_save("demo-book", store.dumps_yaml(map_data))
    original = store.read_text(vault.map_yaml("demo-book"))
    invalid = deepcopy(map_data)
    invalid["sections"][0].pop("printed")
    invalid["sections"][0].update(change)
    result = materialmap.material_map_save("demo-book", store.dumps_yaml(invalid))
    assert not result["ok"]
    assert result["errors"]
    assert store.read_text(vault.map_yaml("demo-book")) == original


def test_duplicate_ids_sid_and_yaml_validation(vault, map_data):
    for value in ("[", "{}", "null"):
        assert not materialmap.material_map_save("demo-book", value)["ok"]
    invalid = deepcopy(map_data)
    invalid["sid"] = "another"
    invalid["sections"][1]["id"] = "1.1"
    result = materialmap.material_map_save("demo-book", store.dumps_yaml(invalid))
    assert not result["ok"] and len(result["errors"]) == 2
    assert not vault.map_yaml("demo-book").exists()
    with pytest.raises(ToolError):
        materialmap.material_map_save("missing", store.dumps_yaml(map_data))


def test_overlap_compares_pdf_indices(vault, map_data):
    # Printed 1..10 corresponds to PDF 21..30, whereas PDF 1..10 is front matter.
    map_data["sections"][1].pop("printed")
    map_data["sections"][1]["pdf"] = [1, 10]
    result = materialmap.material_map_save("demo-book", store.dumps_yaml(map_data))
    assert result["ok"] and not result["warnings"]
    map_data["sections"][1]["pdf"] = [30, 40]
    result = materialmap.material_map_save("demo-book", store.dumps_yaml(map_data))
    assert result["ok"] and len(result["warnings"]) == 1


def test_printed_range_checks_endpoints_and_pdf_order(vault, map_data):
    index = vault.index("demo-book")
    index["labels"] = [{"pdf": [21, 25], "style": "arabic", "start": 1}]
    store.write_json(vault.index_json("demo-book"), index)
    assert not materialmap.material_map_save("demo-book", store.dumps_yaml(map_data))["ok"]
    index["labels"] = [
        {"pdf": [31, 35], "style": "arabic", "start": 1},
        {"pdf": [21, 25], "style": "arabic", "start": 6},
    ]
    store.write_json(vault.index_json("demo-book"), index)
    result = materialmap.material_map_save("demo-book", store.dumps_yaml(map_data))
    assert not result["ok"]


def test_coverage_primary_extra_skips_and_missing_maps(course, map_data):
    map_data["sections"] += [
        {"id": "B", "title": "回顾", "pdf": [100, 105], "kind": "review", "concepts": []},
        {"id": "C", "title": "例子", "pdf": [106, 109], "kind": "example", "concepts": []},
    ]
    assert materialmap.material_map_save("demo-book", store.dumps_yaml(map_data))["ok"]
    second = {**course.index("demo-book"), "id": "second"}
    store.write_json(course.study.index_json("second"), second)
    store.write_yaml(course.outline_yaml, {"v": 1, "course": course.id, "units": [
        {"id": "u1", "title": "向量桥接", "mode": "bridge", "pages": {"sid": "demo-book", "printed": [5, 6]},
         "extra_sources": [{"sid": "demo-book", "printed": [7, 8]}, {"sid": "second", "printed": [1, 2]}]},
        {"id": "u2", "title": "只测点积", "mode": "check", "extra_sources": [{"sid": "demo-book", "printed": [15, 15]}]},
        {"id": "u3", "title": "无页码桥接", "extra_sources": [{"sid": "demo-book", "anchor": "03:50"}]},
    ], "skipped": [
        {"sid": "demo-book", "section": "A", "reason": "暂不学"},
        {"sid": "demo-book", "printed": [80, 85], "reason": "已掌握"},
        {"sid": "demo-book", "section": "1.1", "reason": "冲突时覆盖优先"},
    ]})
    result = materialmap.outline_coverage()
    assert result["summary"] == {"covered": 2, "skipped": 2, "unassigned": 1}
    assert result["no_map"] == ["second"]
    sections = {section["id"]: section for section in result["materials"][0]["sections"]}
    assert sections["1.1"]["units"] == [{"unit": "u1", "mode": "bridge"}]
    assert sections["1.2"]["units"] == [{"unit": "u2", "mode": "check"}]
    assert sections["B"]["status"] == "skipped"
    assert sections["C"]["status"] == "unassigned"
    assert materialmap.outline_coverage("second")["no_map"] == ["second"]


def test_prefixed_roman_labels_and_pdf_ranges(course):
    index = course.index("demo-book")
    index["labels"] = [
        {"pdf": [1, 10], "style": "roman", "start": 1},
        {"pdf": [11, 60], "style": "arabic", "start": 1, "prefix": "1-"},
        {"pdf": [61, 120], "style": "arabic", "start": 1, "prefix": "2-"},
    ]
    store.write_json(course.index_json("demo-book"), index)
    data = {"v": 1, "sid": "demo-book", "sections": [
        {"id": "intro", "title": "前言", "printed": ["i", "x"], "kind": "aside", "concepts": []},
        {"id": "vol2", "title": "第二册", "printed": ["2-1", "2-10"], "kind": "core", "concepts": []},
        {"id": "scan", "title": "扫描补充", "pdf": [70, 72], "kind": "example", "concepts": []},
    ]}
    saved = materialmap.material_map_save("demo-book", store.dumps_yaml(data))
    assert saved["ok"] and len(saved["warnings"]) == 1
    outline = {"v": 1, "course": "demo", "units": [
        {"id": "u1", "title": "第二册", "pages": {"sid": "demo-book", "printed": ["2-5", "2-10"]}},
        {"id": "u2", "title": "前言", "extra_sources": [{"sid": "demo-book", "pdf": [1, 3]}]},
    ]}
    assert not schemas.validate_state("outline", outline)
    store.write_yaml(course.outline_yaml, outline)
    result = materialmap.outline_coverage()
    assert result["summary"] == {"covered": 3, "skipped": 0, "unassigned": 0}
    sections = result["materials"][0]["sections"]
    assert sections[1]["printed"] == ["2-1", "2-10"]
    assert sections[2]["units"] == [{"unit": "u1", "mode": "learn"}]


def test_coverage_unreferenced_map_and_empty_outline(course, map_data):
    materialmap.material_map_save("demo-book", store.dumps_yaml(map_data))
    assert materialmap.outline_coverage() == {"materials": [], "summary": {"covered": 0, "skipped": 0, "unassigned": 0}, "no_map": []}
    assert materialmap.outline_coverage("demo-book")["summary"]["unassigned"] == 3
