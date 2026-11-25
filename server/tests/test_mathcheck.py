from __future__ import annotations

import pytest
import sympy as sp
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from study_harness import mathcheck
from study_harness.mathcheck import check, compute


@pytest.mark.parametrize("kind,answer,expected,ok", [
    ("numeric", "1.5", "3/2", True),
    ("numeric", "0.333", "1/3", False),
    ("numeric", r"\frac{3}{2}", "3/2", True),
    ("numeric", r"\dfrac{3}{2}", "1.5", True),
    ("numeric", r"\sqrt{4}\cdot 2", 4, True),
    ("numeric", r"2\times 3", 6, True),
    ("numeric", "（３／２）", "1.5", True),
    ("numeric", "−2", -2, True),
    ("numeric", "sqrt(2)", "1.4142135623730951", True),
    ("vector", "[1,-2]", [1, -2], True),
    ("vector", "(1, -2)", [1, -2], True),
    ("vector", "1, -2", [1, -2], True),
    ("vector", "（１，−２）", [1, -2], True),
    ("vector", r"\begin{pmatrix}1\\-2\end{pmatrix}", [1, -2], True),
    ("matrix", r"\begin{bmatrix}1 & \frac{1}{2} \\ 0 & 1\end{bmatrix}", [[1, "1/2"], [0, 1]], True),
    ("matrix", "[[1/2, 0], [2, 1.5]]", [["1/2", 0], [2, "3/2"]], True),
    ("matrix", [[1, 0]], [[1], [0]], False),
    ("expr", "(x+1)^2", "x^2+2x+1", True),
    ("expr", "2x + x", "3x", True),
    ("expr", r"\frac{x}{2}", "x/2", True),
    ("mcq", ["b", "a"], "a,b", True),
    ("mcq", "a", ["a", "b"], False),
    ("predict", "choice-a", "choice-a", True),
    ("predict", "choice-a", "choice-b", False),
    ("predict", "1.5", "3/2", True),
    ("predict", "3/2", 1.5, True),
])
def test_truth_table(kind, answer, expected, ok):
    result = check(kind, answer, expected)
    assert result["ok"] is ok, result
    assert isinstance(result["partial"], bool)


def test_tolerance_and_partial():
    assert check("numeric", "0.333", "1/3", tol=0.001)["ok"]
    assert check("numeric", "100.01", "100", tol=0.001)["ok"]
    assert check("vector", [1, 0], [1, -2])["partial"]
    assert not check("vector", [0, 0], [1, -2])["partial"]
    assert check("matrix", [[1, 0], [0, 0]], [[1, 0], [0, 1]])["partial"]
    assert check("vector", [1], [1, 2])["detail"] == "维数不对"


def test_negative_counterexample():
    result = check("expr", "sqrt(x^2)", "x", vars=["x"])
    assert result["ok"] is False
    assert sp.Rational(result["counterexample"]["vars"]["x"]) < 0
    assert result["counterexample"]["answer_value"] != result["counterexample"]["expected_value"]


@pytest.mark.parametrize("answer,expected", [
    ("Abs(x)", "sqrt(x^2)"),
    ("abs(x-20)", "20-x"),
])
def test_samples_cannot_prove_equivalence(answer, expected):
    result = check("expr", answer, expected, vars=["x"])
    assert result["ok"] is None
    assert result["partial"] is False
    assert "未能证明" in result["detail"]
    assert "counterexample" not in result


def test_insufficient_sample_domain_is_unresolved():
    result = check("expr", "1/floor(x^2/10000)", "1")
    assert result["ok"] is None
    assert "有效数值检验点不足" in result["detail"]
    assert "counterexample" not in result


def test_invalid_expression_domain():
    assert check("expr", "log(x-x)", "x")["ok"] is False


@pytest.mark.parametrize("answer", [
    '__import__("os").system("echo BAD")', "import os", "lambda x: x", 'open("x")',
    "getattr(x, 'foo')", "eval(1)", "exec(1)", "x.__class__", "[x for x in (1,2)]",
    "'abc'", "().__class__", "a" * 2001, "x;1", "x=1", "nan", None, {}, "",
])
def test_bad_input_never_raises(answer):
    result = check("numeric", answer, "3/2")
    assert not result["ok"]
    assert result["detail"].startswith("无法解析")


@pytest.mark.parametrize("kind,answer,expected,secret", [
    ("numeric", "0", "987654321/17", "987654321"),
    ("vector", [0, 0], ["982391", "-287343"], "982391"),
    ("matrix", [[0]], [["777731"]], "777731"),
    ("expr", "x", "x+993317", "993317"),
    ("numeric", "1", "nonsense!98791", "98791"),
])
def test_detail_does_not_reveal_expected(kind, answer, expected, secret):
    assert secret not in check(kind, answer, expected)["detail"]


A = [[2, 4, -2], [4, 9, -3], [-2, -3, 7]]
B = [2, 8, 10]


def test_strang_elimination_and_solution():
    result = compute("elim", A, B)
    assert [(step["i"], step["j"], step["l"]) for step in result["steps"]] == [(2, 1, "2"), (3, 1, "-1"), (3, 2, "1")]
    assert result["U"] == [["2", "4", "-2"], ["0", "1", "1"], ["0", "0", "4"]]
    assert result["c"] == ["2", "4", "8"]
    assert not result["singular"]
    assert compute("solve", A, B)["x"] == ["-1", "2", "2"]
    assert result["latex"].startswith(r"\begin{bmatrix}")


@pytest.mark.parametrize("matrix", [[[0, 2], [1, 3]], [[1, 1, 0], [2, 2, 1], [3, 4, 1]], [[0, 0, 1], [0, 2, 1], [0, 3, 2]]])
def test_lu_with_exchanges(matrix):
    result = compute("lu", matrix)
    P, L, U = [sp.Matrix(result[key]).applyfunc(sp.Rational) for key in ("P", "L", "U")]
    assert P * sp.Matrix(matrix) == L * U
    assert all(L[i, i] == 1 for i in range(L.rows))
    assert result["exchanges"]
    assert all(step["i"] >= 1 for step in result["steps"])


def test_inverse_and_rref():
    assert compute("inv", [[1, 2], [2, 4]])["result"] is None
    result = compute("inv", [[0, 2], [1, 3]])
    assert sp.Matrix(result["result"]).applyfunc(sp.Rational) * sp.Matrix([[0, 2], [1, 3]]) == sp.eye(2)
    assert compute("rref", [[1, 2], [2, 4]])["result"] == [["1", "2"], ["0", "0"]]


def test_infinite_none_and_other_operations():
    result = compute("solve", [[1, 2, 3], [2, 4, 6]], [1, 2])
    assert result["status"] == "infinite"
    assert result["free_variables"] == ["x2", "x3"]
    particular = sp.Matrix(result["particular"]).applyfunc(sp.Rational)
    assert sp.Matrix([[1, 2, 3], [2, 4, 6]]) * particular == sp.Matrix([1, 2])
    for vec in result["nullspace"]:
        assert sp.Matrix([[1, 2, 3], [2, 4, 6]]) * sp.Matrix(vec).applyfunc(sp.Rational) == sp.zeros(2, 1)
    assert compute("solve", [[1, 2], [2, 4]], [1, 3])["status"] == "none"
    assert compute("det", [["1/2", 0], [0, 0.2]])["result"] == "1/10"
    assert compute("rank", [[1, 2], [2, 4]])["result"] == "1"
    assert compute("nullspace", [[1, 2], [2, 4]])["result"] == [["-2", "1"]]


def test_step_cap_and_bad_matrix():
    matrix = [[sp.Rational(1, i + j + 1).__str__() for j in range(8)] for i in range(8)]
    result = compute("inv", matrix)
    assert len(result["steps"]) == 40
    assert "40" in result["note"]
    with pytest.raises(ToolError):
        compute("solve", [[1, 0]], [1, 2])
    with pytest.raises(ToolError):
        compute("det", [["__import__('os')"]])


def test_tools_register():
    mathcheck.register(MCPServer("test-math"))
