"""Exact answer checking and elementary row operations; no model judgement involved."""

from __future__ import annotations

import math
import random
import re
import tokenize
import unicodedata
from io import StringIO
from typing import Any

import sympy as sp
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from sympy.parsing.latex import parse_latex
from sympy.parsing.sympy_parser import (
    convert_xor,
    implicit_multiplication_application,
    parse_expr,
    rationalize,
    standard_transformations,
)

_TRANSFORMS = standard_transformations + (implicit_multiplication_application, convert_xor, rationalize)
_FUNCTIONS = {name: getattr(sp, name) for name in (
    "sqrt", "sin", "cos", "tan", "asin", "acos", "atan", "sinh", "cosh", "tanh",
    "exp", "log", "ln", "Abs", "abs", "sign", "floor", "ceiling",
) if hasattr(sp, name)}
_FUNCTIONS["abs"] = sp.Abs
_CONSTANTS = {"pi": sp.pi, "E": sp.E, "I": sp.I}
_GLOBALS = {"__builtins__": {}, "Symbol": sp.Symbol, "Integer": sp.Integer,
            "Rational": sp.Rational, "Float": sp.Float}
_BAD = re.compile(r"__|import|lambda|exec|eval|open|getattr", re.I)
_MATRIX_LATEX = re.compile(r"\\begin\{(bmatrix|pmatrix)\}(.*?)\\end\{\1\}", re.S)


def _normalize(value: str) -> str:
    if len(value) > 2000 or _BAD.search(value):
        raise ValueError("不允许的表达式")
    text = unicodedata.normalize("NFKC", value).replace("−", "-").replace("×", "*").strip()
    if _BAD.search(text):
        raise ValueError("不允许的表达式")
    if text.startswith("$$") and text.endswith("$$"):
        text = text[2:-2].strip()
    elif text.startswith("$") and text.endswith("$"):
        text = text[1:-1].strip()
    return text


def _parse(value: Any, variables: list[str] | None = None):
    if isinstance(value, bool) or value is None:
        raise ValueError("请输入数学表达式")
    if isinstance(value, (int, float)):
        if isinstance(value, float) and not math.isfinite(value):
            raise ValueError("需要有限数")
        return sp.Rational(str(value))
    if not isinstance(value, str):
        raise ValueError("请输入数学表达式")
    text = _normalize(value)
    if not text:
        raise ValueError("空表达式")
    if "\\" in text:
        matrix = _MATRIX_LATEX.fullmatch(text)
        if matrix:
            rows = [row.strip() for row in re.split(r"\\\\(?:\s*\[[^\]]*\])?", matrix[2]) if row.strip()]
            return sp.Matrix([[_parse(cell, variables) for cell in row.split("&")] for row in rows])
        text = text.replace(r"\dfrac", r"\frac").replace(r"\times", r"\cdot")
        result = parse_latex(text, backend="lark")
        if not isinstance(result, (sp.Expr, sp.MatrixBase)):
            raise ValueError("表达式有歧义")
        return result.xreplace({f: sp.Rational(str(f)) for f in result.atoms(sp.Float)})
    # parse_expr uses eval internally. Only arithmetic tokens enter it; strings,
    # attributes, subscripts on objects, comprehensions and Python keywords cannot.
    for tok in tokenize.generate_tokens(StringIO(text).readline):
        if tok.type == tokenize.NAME:
            if not re.fullmatch(r"[^\W\d]\w*", tok.string, re.UNICODE) or tok.string in {
                "for", "in", "if", "else", "and", "or", "not", "True", "False", "None",
            }:
                raise ValueError("不允许的名称")
        elif tok.type == tokenize.OP and tok.string not in {"+", "-", "*", "/", "**", "^", "(", ")", "[", "]", ","}:
            raise ValueError("只接受数学运算")
        elif tok.type not in {tokenize.NAME, tokenize.OP, tokenize.NUMBER, tokenize.NEWLINE,
                               tokenize.NL, tokenize.ENDMARKER}:
            raise ValueError("只接受数学运算")
    local = {**_FUNCTIONS, **_CONSTANTS}
    for name in variables or []:
        name = _normalize(name)
        if not name.isidentifier() or name in local:
            raise ValueError("变量名不合法")
        local[name] = sp.Symbol(name)
    return parse_expr(text, local_dict=local, global_dict=dict(_GLOBALS), transformations=_TRANSFORMS)


def _scalar(value, variables=None) -> sp.Expr:
    value = value if isinstance(value, sp.Expr) else _parse(value, variables)
    if not isinstance(value, sp.Expr) or value.has(sp.nan, sp.zoo, sp.oo, -sp.oo):
        raise ValueError("需要有限标量")
    return value


def _numeric(value) -> sp.Expr:
    value = _scalar(value)
    if value.free_symbols or value.is_finite is not True:
        raise ValueError("需要有限数")
    return value


def _equal_number(a: sp.Expr, b: sp.Expr, tol: float | None) -> bool:
    if a == b:
        return True
    if a.is_Rational and b.is_Rational and tol is None:
        return False
    tolerance = 1e-9 if tol is None else tol
    delta = abs(complex(sp.N(a - b, 30)))
    scale = max(1.0, abs(complex(sp.N(b, 30))))
    return math.isfinite(delta) and delta <= tolerance * scale


def _array(value, vector: bool) -> sp.Matrix:
    if isinstance(value, str):
        value = _parse(value)
    if isinstance(value, sp.MatrixBase):
        result = sp.Matrix(value)
        if vector:
            if result.cols == 1:
                pass
            elif result.rows == 1:
                result = result.T
            else:
                raise ValueError("需要向量")
    elif isinstance(value, (list, tuple, sp.Tuple)):
        if vector:
            if any(isinstance(v, (list, tuple, sp.MatrixBase)) for v in value):
                raise ValueError("需要一维向量")
            result = sp.Matrix([_numeric(v) for v in value])
        else:
            if not value or any(not isinstance(row, (list, tuple, sp.Tuple)) for row in value):
                raise ValueError("需要矩阵行")
            result = sp.Matrix([[_numeric(cell) for cell in row] for row in value])
    else:
        raise ValueError("需要向量或矩阵")
    if not result.rows or not result.cols:
        raise ValueError("矩阵不能为空")
    for cell in result:
        if cell.free_symbols or cell.is_finite is not True:
            raise ValueError("需要有限数")
    return result


def _choices(value) -> set[str]:
    if isinstance(value, str):
        value = _normalize(value)
        values = [s for s in re.split(r"[,，;\s]+", value.strip("[]()")) if s]
    elif isinstance(value, (list, tuple)):
        values = value
    else:
        raise ValueError("选项须为字符串或列表")
    if not values or any(not isinstance(v, str) or not v.strip() for v in values):
        raise ValueError("请选择选项")
    return {v.strip() for v in values}


def _verdict(ok: bool | None, detail: str, partial: bool = False, **extra) -> dict:
    return {"ok": ok, "partial": bool(partial), "detail": detail, **extra}


def check(kind: str, answer, expected, *, vars: list[str] | None = None, tol: float | None = None) -> dict:
    """按类型精确判题；未能证明等价时 ok 为 None，反例仅供代理使用。"""
    try:
        if isinstance(answer, str):
            _normalize(answer)
        if tol is not None and (isinstance(tol, bool) or not math.isfinite(tol) or tol < 0):
            raise ValueError("容差须为非负有限数")
        if kind == "mcq":
            ok = _choices(answer) == _choices(expected)
            return _verdict(ok, "选择正确" if ok else "选择不正确")
        if kind == "predict":
            try:
                if _choices(answer) == _choices(expected):
                    return _verdict(True, "预测正确")
            except ValueError:
                pass
            try:
                ok = _equal_number(_numeric(answer), _numeric(expected), tol)
            except Exception:
                ok = False
            return _verdict(ok, "预测正确" if ok else "预测不正确")
        if kind == "numeric":
            ok = _equal_number(_numeric(answer), _numeric(expected), tol)
            return _verdict(ok, "数值正确" if ok else "数值不正确")
        if kind in {"vector", "matrix"}:
            a, b = _array(answer, kind == "vector"), _array(expected, kind == "vector")
            if a.shape != b.shape:
                return _verdict(False, "维数不对" if kind == "vector" else "矩阵形状不对")
            wrong = [(i, j) for i in range(a.rows) for j in range(a.cols)
                     if not _equal_number(a[i, j], b[i, j], tol)]
            if not wrong:
                return _verdict(True, "各分量正确")
            positions = ", ".join(str(i + 1) if kind == "vector" else f"({i + 1},{j + 1})" for i, j in wrong[:8])
            return _verdict(False, f"第 {positions} 个分量不正确", len(wrong) < len(a))
        if kind == "expr":
            a, b = _scalar(answer, vars), _scalar(expected, vars)
            difference = sp.simplify(a - b)
            if difference == 0:
                return _verdict(True, "表达式等价")
            symbols = sorted(a.free_symbols | b.free_symbols, key=str)
            if not symbols:
                ok = _equal_number(a, b, tol)
                return _verdict(ok, "数值检验等价" if ok else "表达式不等价")
            rng = random.Random(0)
            valid = 0
            for attempt in range(100):
                # First probe negative values (notably sqrt(x^2) versus x),
                # then reproducible random rational points in both half-lines.
                values = {s: sp.Rational(-2 - i) if attempt == 0 else sp.Rational(
                    rng.randint(-10, 10), rng.randint(1, 7)) for i, s in enumerate(symbols)}
                av, bv = a.subs(values), b.subs(values)
                if (av.free_symbols or bv.free_symbols or av.is_finite is not True or bv.is_finite is not True):
                    continue
                valid += 1
                if not _equal_number(av, bv, tol):
                    return _verdict(False, "表达式不等价", counterexample={
                        "vars": {str(k): str(v) for k, v in values.items()},
                        "answer_value": str(av), "expected_value": str(bv),
                    })
                if valid == 20:
                    return _verdict(None, "数值采样未发现反例，但未能证明表达式等价，请导师审阅。")
            return _verdict(None, "有效数值检验点不足，无法判定表达式等价，请导师检查定义域。")
        return _verdict(False, "无法解析：不支持的判题类型")
    except Exception:
        # Never echo a parser exception: it could contain the expected expression.
        return _verdict(False, "无法解析：请检查输入格式和数学表达式")


def _strings(matrix: sp.MatrixBase) -> list[list[str]]:
    return [[str(matrix[i, j]) for j in range(matrix.cols)] for i in range(matrix.rows)]


def _latex(matrix: sp.MatrixBase) -> str:
    return r"\begin{bmatrix}" + r" \\ ".join(" & ".join(sp.latex(matrix[i, j]) for j in range(matrix.cols))
                                               for i in range(matrix.rows)) + r"\end{bmatrix}"


class _Steps:
    def __init__(self):
        self.items: list[dict] = []
        self.total = 0

    def add(self, op: str, matrix: sp.MatrixBase, **fields):
        self.total += 1
        if len(self.items) < 40:
            self.items.append({"op": op, **fields, "matrix": _strings(matrix)})

    def output(self) -> dict:
        result = {"steps": self.items}
        if self.total > 40:
            result["note"] = f"共 {self.total} 步，仅显示前 40 步；结果为完整计算。"
        return result


def _forward(A: sp.Matrix, b: sp.Matrix | None, steps: _Steps):
    m, n = A.shape
    work = A.row_join(b) if b is not None else A.copy()
    L, P = sp.eye(m), sp.eye(m)
    pivots, exchanges = [], []
    row = 0
    for col in range(n):
        if row == m:
            break
        candidates = [i for i in range(row, m) if work[i, col] != 0]
        if not candidates:
            continue
        selected = candidates[0]
        if selected != row:
            work.row_swap(row, selected)
            P.row_swap(row, selected)
            for k in range(row):
                L[row, k], L[selected, k] = L[selected, k], L[row, k]
            exchanges.append([row + 1, selected + 1])
            steps.add("exchange", work, i=row + 1, j=selected + 1)
        pivot = work[row, col]
        pivots.append({"i": row + 1, "j": col + 1, "value": str(pivot)})
        for i in range(row + 1, m):
            multiplier = work[i, col] / pivot
            if multiplier == 0:
                continue
            L[i, row] = multiplier
            work.row_op(i, lambda value, k: value - multiplier * work[row, k])
            steps.add("eliminate", work, i=i + 1, j=row + 1, l=str(multiplier))
        row += 1
    return work, L, P, pivots, exchanges


def _gauss_jordan(A: sp.Matrix, pivot_columns: int, steps: _Steps):
    work = A.copy()
    row, pivots = 0, []
    for col in range(pivot_columns):
        if row == work.rows:
            break
        selected = next((i for i in range(row, work.rows) if work[i, col] != 0), None)
        if selected is None:
            continue
        if selected != row:
            work.row_swap(row, selected)
            steps.add("exchange", work, i=row + 1, j=selected + 1)
        pivot = work[row, col]
        if pivot != 1:
            work.row_op(row, lambda value, _: value / pivot)
            steps.add("scale", work, i=row + 1, l=str(1 / pivot))
        for i in range(work.rows):
            if i == row or work[i, col] == 0:
                continue
            multiplier = work[i, col]
            work.row_op(i, lambda value, k: value - multiplier * work[row, k])
            steps.add("eliminate", work, i=i + 1, j=row + 1, l=str(multiplier))
        pivots.append(col)
        row += 1
    return work, pivots


def compute(op: str, A, b=None) -> dict:
    """用有理数计算矩阵；行号从 1 开始，返回字符串结果和 LaTeX。"""
    try:
        matrix = _array(A, False)
        if any(not cell.is_Rational for cell in matrix):
            raise ValueError("矩阵元素须为整数、小数或分数")
        rhs = None if b is None else _array(b, True)
        if rhs is not None and (rhs.rows != matrix.rows or any(not cell.is_Rational for cell in rhs)):
            raise ValueError("右端向量维数或元素不合法")
        steps = _Steps()
        if op in {"elim", "lu"}:
            work, L, P, pivots, exchanges = _forward(matrix, rhs, steps)
            U = work[:, :matrix.cols]
            result = {"result": _strings(U), "latex": _latex(U), "L": _strings(L), "U": _strings(U),
                      "P": _strings(P), "pivots": pivots, "exchanges": exchanges,
                      "singular": len(pivots) < min(matrix.shape), **steps.output()}
            if rhs is not None:
                result["c"] = [str(v) for v in work[:, matrix.cols]]
            return result
        if op == "rref":
            work = matrix if rhs is None else matrix.row_join(rhs)
            result, pivots = _gauss_jordan(work, work.cols, steps)
            return {"result": _strings(result), "latex": _latex(result),
                    "pivots": [i + 1 for i in pivots], **steps.output()}
        if op == "inv":
            if matrix.rows != matrix.cols:
                raise ValueError("求逆需要方阵")
            result, pivots = _gauss_jordan(matrix.row_join(sp.eye(matrix.rows)), matrix.cols, steps)
            if len(pivots) != matrix.cols:
                return {"result": None, "latex": None, "singular": True,
                        "detail": "矩阵奇异，没有逆矩阵", **steps.output()}
            inverse = result[:, matrix.cols:]
            return {"result": _strings(inverse), "latex": _latex(inverse), "singular": False, **steps.output()}
        if op == "det":
            if matrix.rows != matrix.cols:
                raise ValueError("行列式需要方阵")
            result = matrix.det()
            return {"result": str(result), "latex": sp.latex(result), "steps": []}
        if op == "rank":
            result = matrix.rank()
            return {"result": str(result), "latex": str(result), "steps": []}
        if op == "nullspace":
            basis = matrix.nullspace()
            basis_matrix = sp.Matrix.hstack(*basis) if basis else sp.zeros(matrix.cols, 0)
            return {"result": [[str(v) for v in vec] for vec in basis], "latex": _latex(basis_matrix), "steps": []}
        if op == "solve":
            if rhs is None:
                raise ValueError("解方程需要右端向量 b")
            reduced, pivots = _gauss_jordan(matrix.row_join(rhs), matrix.cols, steps)
            if any(all(reduced[i, j] == 0 for j in range(matrix.cols)) and reduced[i, -1] != 0
                   for i in range(matrix.rows)):
                return {"result": {"status": "none"}, "status": "none", "latex": None, **steps.output()}
            particular = sp.zeros(matrix.cols, 1)
            for row, col in enumerate(pivots):
                particular[col] = reduced[row, -1]
            if len(pivots) == matrix.cols:
                data = {"status": "unique", "x": [str(v) for v in particular]}
            else:
                free = [j for j in range(matrix.cols) if j not in pivots]
                data = {"status": "infinite", "particular": [str(v) for v in particular],
                        "nullspace": [[str(v) for v in vec] for vec in matrix.nullspace()],
                        "free_variables": [f"x{j + 1}" for j in free]}
            return {"result": data, **data, "latex": _latex(particular), **steps.output()}
        raise ValueError("op 须为 elim、rref、lu、inv、det、solve、nullspace 或 rank")
    except ToolError:
        raise
    except Exception as exc:
        raise ToolError("无法计算：请检查矩阵形状，使用整数、小数或 a/b 分数；解方程请提供同维数的 b。") from exc


def register(mcp: MCPServer) -> None:
    @mcp.tool()
    def math_check(kind: str, answer: Any, expected: Any, vars: list[str] | None = None,
                   tol: float | None = None) -> dict:
        """精确判题：kind 为 numeric/vector/matrix/expr/mcq/predict；vars 指定变量，tol 可设相对容差。未能证明等价时 ok 为 null，交导师审阅；反例仅供代理。"""
        return check(kind, answer, expected, vars=vars, tol=tol)

    @mcp.tool()
    def math_compute(op: str, A: Any, b: Any = None) -> dict:
        """精确矩阵计算：op 为 elim/rref/lu/inv/det/solve/nullspace/rank；A 为二维数组，b 为右端向量，支持分数字符串；行号从 1 开始。"""
        return compute(op, A, b)
