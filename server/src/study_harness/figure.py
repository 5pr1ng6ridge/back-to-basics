"""Figure expression checking, static SVG export and the figure_save MCP tool."""

from __future__ import annotations

import math
import operator
import re
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass
from decimal import Context, Decimal, localcontext
from pathlib import Path
from xml.etree import ElementTree as ET

from mcp.server.mcpserver.exceptions import ToolError

from . import context, paths, schemas, store


class FigureError(ValueError):
    pass


_Expression = Callable[[Mapping[str, float]], float]
_CONSTANTS = {"pi": math.pi, "e": math.e}


def _divide(a: float, b: float) -> float:
    if b != 0:
        return a / b
    if a == 0 or math.isnan(a):
        return math.nan
    return math.copysign(math.inf, math.copysign(1, a) * math.copysign(1, b))


def _power(a: float, b: float) -> float:
    if math.isinf(b) and abs(a) == 1:
        return math.nan
    if a == 0 and b < 0:
        return _divide(math.copysign(1, a) if b % 2 == 1 else 1, a * a)
    try:
        return math.pow(a, b)
    except OverflowError:
        return -math.inf if a < 0 and b % 2 == 1 else math.inf
    except ValueError:
        return math.nan


def _math_function(function: Callable[[float], float]) -> Callable[[float], float]:
    """Use IEEE values for poles and domain errors, including intermediate results."""
    def apply(value: float) -> float:
        if function in (math.floor, math.ceil):
            if not math.isfinite(value) or value == 0:
                return value
            return math.copysign(float(function(value)), value)
        if function in (math.log, math.log10, math.log2) and value == 0:
            return -math.inf
        try:
            return function(value)
        except OverflowError:
            return math.copysign(math.inf, value) if function is math.sinh else math.inf
        except ValueError:
            return math.nan

    return apply


def _sign(value: float) -> float:
    return value if value == 0 or math.isnan(value) else math.copysign(1, value)


def _mod(a: float, b: float) -> float:
    return a - b * _UNARY["floor"](_divide(a, b))


_UNARY: dict[str, Callable[[float], float]] = {function.__name__: _math_function(function) for function in (
    math.sin, math.cos, math.tan, math.asin, math.acos, math.atan,
    math.sinh, math.cosh, math.tanh, math.exp, math.log10, math.log2,
    math.sqrt, math.floor, math.ceil,
)}
_UNARY.update({"ln": _math_function(math.log), "abs": math.fabs, "sign": _sign})
_BINARY = {
    "atan2": math.atan2,
    "min": lambda a, b: math.nan if math.isnan(a) or math.isnan(b) else min(a, b, key=lambda n: (n, math.copysign(1, n))),
    "max": lambda a, b: math.nan if math.isnan(a) or math.isnan(b) else max(a, b, key=lambda n: (n, math.copysign(1, n))),
    "mod": _mod,
}
_RESERVED = {"x", "t", *_CONSTANTS, *_UNARY, *_BINARY}
_SUM = {"+": operator.add, "-": operator.sub}
_PRODUCT = {"*": operator.mul, "/": _divide}
_TOKEN = re.compile(
    r"(?P<number>(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?)"
    r"|(?P<name>[A-Za-z][A-Za-z0-9_]*(?:\.[xy])?)|(?P<symbol>[+*/^(),-])|\s+"
)


def _tokens(source: str) -> Iterator[tuple[str, str]]:
    offset = 0
    while offset < len(source):
        match = _TOKEN.match(source, offset)
        if match is None:
            raise FigureError(f"无法识别的字符 {source[offset]}")
        if match.lastgroup:
            yield match.lastgroup, match[0]
        offset = match.end()
    yield "end", ""


class _Parser:
    def __init__(self, source: str, names: Iterable[str]):
        self.source = source
        self.names = set(names)
        self.tokens = iter(_tokens(source))
        self.advance()

    def advance(self) -> None:
        self.kind, self.lexeme = next(self.tokens)

    def unexpected(self) -> FigureError:
        if self.kind in {"number", "name"} or self.lexeme == "(":
            return FigureError(f"乘号不能省略：{self.source.strip()}")
        if self.lexeme == ")":
            return FigureError("括号不配对")
        if self.lexeme == ",":
            return FigureError("逗号只能用在函数参数里")
        return FigureError("表达式不完整")

    def parse(self) -> _Expression:
        if self.kind == "end":
            raise FigureError("表达式为空")
        expression = self.sum()
        if self.kind != "end":
            raise self.unexpected()
        return expression

    def sum(self) -> _Expression:
        return self.chain(self.product, _SUM)

    def product(self) -> _Expression:
        return self.chain(self.unary, _PRODUCT)

    def chain(self, operand, operators) -> _Expression:
        first = operand()
        rest = []
        while self.lexeme in operators:
            operation = operators[self.lexeme]
            self.advance()
            rest.append((operation, operand()))
        if not rest:
            return first

        def evaluate(env):
            value = first(env)
            for operation, expression in rest:
                value = operation(value, expression(env))
            return value

        return evaluate

    def unary(self) -> _Expression:
        if self.lexeme in _SUM:
            negate = self.lexeme == "-"
            self.advance()
            expression = self.unary()
            return (lambda env: -expression(env)) if negate else expression
        base = self.atom()
        if self.lexeme == "^":
            self.advance()
            exponent = self.unary()
            return lambda env: _power(base(env), exponent(env))
        return base

    def close(self) -> None:
        if self.kind == "end":
            raise FigureError("括号不配对")
        if self.lexeme != ")":
            raise self.unexpected()
        self.advance()

    def atom(self) -> _Expression:
        kind, lexeme = self.kind, self.lexeme
        if kind == "number":
            self.advance()
            number = float(lexeme)
            return lambda env: number
        if kind == "name":
            self.advance()
            if lexeme in _UNARY or lexeme in _BINARY:
                if self.lexeme != "(":
                    raise FigureError(f"{lexeme} 后面要跟括号")
                return self.call(lexeme)
            if lexeme in _CONSTANTS:
                return lambda env: _CONSTANTS[lexeme]
            if lexeme in self.names:
                return lambda env: env[lexeme]
            if self.lexeme == "(":
                if lexeme == "log":
                    raise FigureError("未知函数 log，请用 ln、log10 或 log2")
                raise FigureError(f"未知函数 {lexeme}")
            raise FigureError(f"未知名称 {lexeme}")
        if lexeme == "(":
            self.advance()
            if self.kind == "end":
                raise FigureError("括号不配对")
            expression = self.sum()
            self.close()
            return expression
        raise self.unexpected()

    def call(self, name: str) -> _Expression:
        self.advance()
        args = []
        if self.kind == "end":
            raise FigureError("括号不配对")
        if self.lexeme != ")":
            args.append(self.sum())
            while self.lexeme == ",":
                self.advance()
                if self.kind == "end" or self.lexeme in {",", ")"}:
                    raise FigureError("表达式不完整")
                args.append(self.sum())
        self.close()
        arity = 1 if name in _UNARY else 2
        if len(args) != arity:
            raise FigureError(f"{name} 需要 {arity} 个参数")
        function = _UNARY[name] if arity == 1 else _BINARY[name]
        return lambda env: function(*(expr(env) for expr in args))


def compile_expr(src: str | int | float, names: Iterable[str]) -> Callable[[Mapping[str, float]], float | None]:
    if not isinstance(src, str):
        try:
            value = float(src)
        except OverflowError:
            return lambda env: None
        return lambda env: value if math.isfinite(value) else None
    try:
        expression = _Parser(src, names).parse()
    except RecursionError:
        raise FigureError("表达式嵌套过深") from None

    def evaluate(env: Mapping[str, float]) -> float | None:
        try:
            value = expression(env)
            return value if math.isfinite(value) else None
        except (ArithmeticError, ValueError, RecursionError):
            return None

    return evaluate


# Expression fields grouped by item type after schema validation.
_FIELDS = {
    "function": ("y", "domain", "labelAt"),
    "parametric": ("x", "y", "t"),
    "area": ("top", "bottom", "x"),
    "bars": ("data",),
    "point": ("at",),
    "vector": ("from", "to"),
    "segment": ("from", "to"),
    "line": ("through",),
    "circle": ("center", "r"),
    "polygon": ("points",),
    "text": ("at",),
}
_VARIABLE = {
    ("function", "y"): "x", ("area", "top"): "x", ("area", "bottom"): "x",
    ("parametric", "x"): "t", ("parametric", "y"): "t",
}


def _expression_strings(field: str, value) -> Iterator[tuple[str, str]]:
    if isinstance(value, str):
        yield field, value
    elif isinstance(value, list):
        for i, element in enumerate(value):
            yield from _expression_strings(f"{field}[{i}]", element)


def check(fig: dict) -> list[str]:
    """Check semantics of a schema-validated figure."""
    errors = []
    for axis in ("x", "y"):
        lo, hi = fig[axis]
        if not lo < hi:
            errors.append(f"{axis}：{axis}[0] 必须小于 {axis}[1]")
        elif not all(math.isfinite(_env_number(number)) for number in (lo, hi)):
            errors.append(f"{axis}：范围须为有限数值")

    param_names = set()
    for i, param in enumerate(fig.get("params", [])):
        name, lo, hi, value = (param[key] for key in ("name", "min", "max", "value"))
        where = f"params[{i}]（{name}）"
        if name in param_names:
            errors.append(f"{where}：参数名称重复 {name}")
        if name in _RESERVED:
            errors.append(f"{where}：不能使用保留名称 {name}")
        if not lo < hi:
            errors.append(f"{where}：min 必须小于 max")
        if not lo <= value <= hi:
            errors.append(f"{where}：value 必须在 min 和 max 之间")
        if "step" in param and param["step"] > hi - lo:
            errors.append(f"{where}：step 不能大于 max − min")
        param_names.add(name)

    point_ids = set()
    names = set(param_names)
    for i, item in enumerate(fig["items"]):
        if item["type"] != "point":
            continue
        where = f"items[{i}]（point）"
        point_id = item.get("id")
        if point_id:
            if point_id in point_ids:
                errors.append(f"{where} 的 id：点 id 重复 {point_id}")
            if point_id in param_names:
                errors.append(f"{where} 的 id：与参数名称重复 {point_id}")
            if point_id in _RESERVED:
                errors.append(f"{where} 的 id：不能使用保留名称 {point_id}")
            point_ids.add(point_id)
        if item.get("movable"):
            if point_id:
                names.update((f"{point_id}.x", f"{point_id}.y"))
            else:
                errors.append(f"{where}：可拖动点必须有 id")
            if any(type(value) not in (int, float) for value in item["at"]):
                errors.append(f"{where} 的 at：可拖动点的坐标必须是纯数字")

    def compile_field(where: str, expression: str, available: set[str]) -> None:
        try:
            compile_expr(expression, available)
        except FigureError as exc:
            errors.append(f"{where}：{exc}")

    for i, item in enumerate(fig["items"]):
        kind = item["type"]
        for key in _FIELDS[kind]:
            extra = _VARIABLE.get((kind, key))
            available = names | {extra} if extra else names
            for field, expression in _expression_strings(key, item.get(key)):
                compile_field(f"items[{i}]（{kind}）的 {field}", expression, available)
    for i, readout in enumerate(fig.get("readouts", [])):
        for field, expression in _expression_strings("value", readout["value"]):
            compile_field(f"readouts[{i}] 的 {field}", expression, names)
    return errors


_GREEK_NAMES = (
    "alpha", "beta", "gamma", "delta", "epsilon", "zeta", "eta", "theta", "iota", "kappa", "lambda", "mu",
    "nu", "xi", "omicron", "pi", "rho", "sigma", "tau", "upsilon", "phi", "chi", "psi", "omega",
)
_TEX_SYMBOLS: dict[str, str] = dict(zip(_GREEK_NAMES, "αβγδεζηθικλμνξοπρστυφχψω", strict=True))
_TEX_SYMBOLS.update(zip((name.title() for name in _GREEK_NAMES), "ΑΒΓΔΕΖΗΘΙΚΛΜΝΞΟΠΡΣΤΥΦΧΨΩ", strict=True))
_TEX_SYMBOLS.update({
    "varepsilon": "ϵ", "vartheta": "ϑ", "varpi": "ϖ", "varrho": "ϱ", "varsigma": "ς", "varphi": "ϕ",
    "cdot": "·", "times": "×", "le": "≤", "leq": "≤", "ge": "≥", "geq": "≥",
    "ne": "≠", "neq": "≠", "approx": "≈", "infty": "∞", "pm": "±",
    ",": " ", ";": " ", "quad": " ", "qquad": "  ",
})
_SUPER = dict(zip("0123456789+-=()abcdefghijklmnopqrstuvwxyz", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ᵃᵇᶜᵈᵉᶠᵍʰⁱʲᵏˡᵐⁿᵒᵖ𐞥ʳˢᵗᵘᵛʷˣʸᶻ", strict=True))
_SUB = dict(zip("0123456789+-=()aehijklmnoprstuvxβγρφχ", "₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎ₐₑₕᵢⱼₖₗₘₙₒₚᵣₛₜᵤᵥₓᵦᵧᵨᵩᵪ", strict=True))
_TEX_TOKEN = re.compile(r"\\(?:[A-Za-z]+|[\s\S])|[\s\S]")
_MATH = re.compile(r"(?<!\\)(\${1,2})(?!\$)(.+?)(?<!\\)\1(?!\$)", re.S)
_XML_CONTROL = re.compile(r"[^\x09\x0a\x0d\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]")
_Runs = list[tuple[str, bool]]


def _plain(runs: _Runs) -> str:
    return "".join(text for text, _ in runs)


def _parenthesized(runs: _Runs, bold: bool) -> _Runs:
    return [("(", bold), *runs, (")", bold)]


class _Tex:
    def __init__(self, tex: str):
        self.tokens = iter(_TEX_TOKEN.findall(tex))
        self.lexeme = next(self.tokens, "")

    def advance(self) -> str:
        lexeme = self.lexeme
        self.lexeme = next(self.tokens, "")
        return lexeme

    def runs(self, bold: bool = False, grouped: bool = False) -> _Runs:
        runs = []
        while self.lexeme and not (grouped and self.lexeme == "}"):
            runs.extend(self.atom(bold))
        if grouped:
            self.advance()
        return runs

    def argument(self, bold: bool) -> _Runs:
        while self.lexeme and self.lexeme.isspace():
            self.advance()
        return self.atom(bold) if self.lexeme and self.lexeme != "}" else []

    def atom(self, bold: bool) -> _Runs:
        lexeme = self.advance()
        if lexeme == "{":
            return self.runs(bold, grouped=True)
        if lexeme == "}":
            return []
        if lexeme in {"^", "_"}:
            script = self.argument(bold)
            alphabet = _SUPER if lexeme == "^" else _SUB
            if all(letter in alphabet for text, _ in script for letter in text):
                return [("".join(alphabet[letter] for letter in text), weight) for text, weight in script]
            return [(lexeme, bold), *_parenthesized(script, bold)]
        if not lexeme.startswith("\\"):
            return [(lexeme, bold)]
        command = lexeme[1:]
        if command in {"boldsymbol", "mathbf", "text", "mathrm"}:
            return self.argument(bold or command in {"boldsymbol", "mathbf"})
        if command == "vec":
            return [*self.argument(bold), ("\u20d7", bold)]
        if command == "sqrt":
            root = self.argument(bold)
            return [("√", bold), *(_parenthesized(root, bold) if len(_plain(root)) > 1 else root)]
        if command == "frac":
            numerator, denominator = self.argument(bold), self.argument(bold)

            def fraction_part(part):
                text = _plain(part)
                return part if len(text) <= 1 or re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", text) else _parenthesized(part, bold)

            return [*fraction_part(numerator), ("/", bold), *fraction_part(denominator)]
        return [(_TEX_SYMBOLS.get(command, command), bold)]


def _tex_runs(tex: str) -> _Runs:
    try:
        return _Tex(tex).runs()
    except RecursionError:
        return [(tex.replace("{", "").replace("}", "").replace("\\", ""), False)]


def tex_to_text(tex: str) -> str:
    """Convert a TeX label to readable Unicode text for static export."""
    return _plain(_tex_runs(tex))


def _markdown_runs(markdown: str) -> _Runs:
    runs = []
    offset = 0
    for match in _MATH.finditer(markdown):
        runs.append((re.sub(r"[*`]", "", markdown[offset:match.start()]), False))
        runs.extend(_tex_runs(match[2]))
        offset = match.end()
    runs.append((re.sub(r"[*`]", "", markdown[offset:]), False))
    return runs


_WIDTH = 640
_CARD = "#fbf8f0"
_GRID = "#e0d5bf"
_INK = "#2b2720"
_MUTED = "#6c6455"
_COLORS = {"blue": "#2a6fb5", "red": "#b8432f", "green": "#3d6a3a", "orange": "#c26a1a",
           "ink": _INK, "accent": "#6a4e3b", "muted": _MUTED}
_MATH_FONT = "'Cambria Math','STIX Two Math','Times New Roman',serif"
_SANS_FONT = "Inter,'Noto Sans SC','PingFang SC','Microsoft YaHei',sans-serif"
_Point = tuple[float, float]


def _px(number: float) -> str:
    rounded = f"{number:.2f}".rstrip("0").rstrip(".")
    return "0" if rounded == "-0" else rounded


def _number(number: float) -> str:
    return format(number, ".10g") if number else "0"


def _tick_text(number: Decimal) -> str:
    if not number:
        return "0"
    return _number(float(number)) if Decimal("0.0001") <= abs(number) < Decimal("1e10") else format(number.normalize(), ".10g")


def _element(parent: ET.Element, tag: str, **attributes) -> ET.Element:
    return ET.SubElement(parent, tag, {key.replace("_", "-"): str(value) for key, value in attributes.items()})


def _append_text(element: ET.Element, runs: _Runs) -> None:
    parts: _Runs = []
    for text, bold in runs:
        clean = _XML_CONTROL.sub("", text)
        if parts and parts[-1][1] == bold:
            parts[-1] = (parts[-1][0] + clean, bold)
        else:
            parts.append((clean, bold))
    last = None
    for text, bold in parts:
        if bold:
            last = _element(element, "tspan", font_weight=700)
            last.text = text
        elif last is None:
            element.text = text
        else:
            last.tail = text


def _text(parent: ET.Element, x: float, y: float, runs: _Runs, **attributes) -> None:
    _append_text(_element(parent, "text", x=_px(x), y=_px(y), **attributes), runs)


@dataclass(frozen=True)
class _Range:
    # The viewport may grow beyond double precision limits when equal axes are requested.
    lo: Decimal
    hi: Decimal

    @classmethod
    def from_values(cls, lo: int | float, hi: int | float) -> _Range:
        return cls(Decimal(str(lo)), Decimal(str(hi)))

    @property
    def span(self) -> Decimal:
        return self.hi - self.lo

    def fraction(self, value: float | Decimal) -> float:
        number = value if isinstance(value, Decimal) else Decimal(str(value))
        return float((number - self.lo) / self.span)

    def widen(self, span: Decimal) -> _Range:
        center = (self.lo + self.hi) / 2
        return _Range(center - span / 2, center + span / 2)

    def ticks(self) -> Iterator[Decimal]:
        ideal = self.span / 8
        scale = Decimal(1).scaleb(ideal.adjusted())
        step = next(scale * n for n in (1, 2, 5, 10) if scale * n >= ideal)
        first, last = math.ceil(self.lo / step), math.floor(self.hi / step)
        for i in range(first, last + 1):
            yield i * step

    def samples(self) -> Iterator[float]:
        step = self.span / 400
        for i in range(401):
            yield float(self.lo + i * step)

    def intersect(self, pair: _Point) -> _Range:
        domain = _Range.from_values(*pair)
        return _Range(max(self.lo, domain.lo), min(self.hi, domain.hi))


@dataclass(frozen=True)
class _Plot:
    x: _Range
    y: _Range
    top: int
    height: float

    @property
    def bottom(self) -> float:
        return self.top + self.height

    def pixel(self, point: _Point) -> _Point | None:
        x, y = self.x.fraction(point[0]), self.y.fraction(point[1])
        if math.isfinite(x) and math.isfinite(y):
            # Keep far-off-screen coordinates within browser SVG number limits.
            x = min(1e6, max(-1e6, x))
            y = min(1e6, max(-1e6, y))
            return x * _WIDTH, self.bottom - y * self.height
        return None

    def visible(self, point: _Point) -> bool:
        x, y = (Decimal(str(value)) for value in point)
        return self.x.lo <= x <= self.x.hi and self.y.lo <= y <= self.y.hi


def _plot(fig: dict, top: int) -> _Plot:
    x, y = (_Range.from_values(*fig[axis]) for axis in ("x", "y"))
    height = fig.get("height", 320)
    if fig.get("equal"):
        ideal = _WIDTH * y.span / x.span
        height = float(min(560, max(160, ideal)))
        if ideal > 560:
            x = x.widen(_WIDTH * y.span / 560)
        elif ideal < 160:
            y = y.widen(160 * x.span / _WIDTH)
    return _Plot(x, y, top, height)


def _grid_and_axes(root: ET.Element, plot: _Plot, grid: bool, axes: bool) -> None:
    if not grid and not axes:
        return
    xticks = [(value, _WIDTH * plot.x.fraction(value)) for value in plot.x.ticks()]
    yticks = [(value, plot.bottom - plot.height * plot.y.fraction(value)) for value in plot.y.ticks()]
    if grid:
        lines = _element(root, "g", stroke=_GRID, stroke_width="0.6")
        for _, x in xticks:
            _line(lines, (x, plot.top), (x, plot.bottom))
        for _, y in yticks:
            _line(lines, (0, y), (_WIDTH, y))
    if not axes:
        return
    ox = _WIDTH * min(1, max(0, plot.x.fraction(0)))
    oy = plot.bottom - plot.height * min(1, max(0, plot.y.fraction(0)))
    lines = _element(root, "g", stroke=_MUTED, stroke_width=1)
    _line(lines, (ox, plot.top), (ox, plot.bottom))
    _line(lines, (0, oy), (_WIDTH, oy))
    labels = _element(root, "g", fill=_MUTED, font_family=_SANS_FONT, font_size=11)
    for value, x in xticks:
        if x < 14 or x > _WIDTH - 14:
            continue
        _text(labels, x, oy - 5 if oy > plot.bottom - 16 else oy + 14, [(_tick_text(value), False)], text_anchor="middle")
    for value, y in yticks:
        if y < plot.top + 11 or y > plot.bottom - 4 or abs(y - oy) < 8:
            continue
        right = ox > _WIDTH - 50
        _text(labels, ox - 5 if right else ox + 5, y + 4, [(_tick_text(value), False)],
              text_anchor="end" if right else "start")


def _line(parent: ET.Element, a: _Point, b: _Point, **attrs) -> None:
    _element(parent, "line", x1=_px(a[0]), y1=_px(a[1]), x2=_px(b[0]), y2=_px(b[1]), **attrs)


def _points(points: Iterable[_Point]) -> str:
    return " ".join(f"{_px(x)},{_px(y)}" for x, y in points)


def _stroke(color: str, dashed: bool = False) -> dict:
    attrs = {"stroke": color, "stroke_width": 2, "stroke_linecap": "round", "stroke_linejoin": "round"}
    if dashed:
        attrs["stroke_dasharray"] = "6 4"
    return attrs


def _curve(parent: ET.Element, points: list[_Point | None], stroke: dict, jump: float = math.inf) -> None:
    commands = []
    previous = None
    for point in points:
        if point is not None:
            move = previous is None or abs(point[1] - previous[1]) > jump
            commands.append(f"{'M' if move else 'L'}{_points([point])}")
        previous = point
    if commands:
        _element(parent, "path", d=" ".join(commands), fill="none", **stroke)


def _extended_line(plot: _Plot, a: _Point, b: _Point) -> tuple[_Point, _Point] | None:
    dx, dy = b[0] - a[0], b[1] - a[1]
    if dx == dy == 0:
        return None
    start, end = -math.inf, math.inf
    for origin, delta, lo, hi in ((a[0], dx, 0, _WIDTH), (a[1], dy, plot.top, plot.bottom)):
        if delta:
            enter, leave = sorted(((lo - origin) / delta, (hi - origin) / delta))
            start, end = max(start, enter), min(end, leave)
        elif not lo <= origin <= hi:
            return None
    if start <= end:
        return (a[0] + start * dx, a[1] + start * dy), (a[0] + end * dx, a[1] + end * dy)
    return None


def _pair(x: float | None, y: float | None) -> _Point | None:
    return (x, y) if x is not None and y is not None else None


class _Draw:
    def __init__(self, root: ET.Element, plot: _Plot, env: dict[str, float]):
        self.root, self.plot, self.env = root, plot, env

    def value(self, src: str | int | float) -> float | None:
        return compile_expr(src, self.env)(self.env)

    def pair(self, pair: list) -> _Point | None:
        return _pair(self.value(pair[0]), self.value(pair[1]))

    def pixel(self, pair: list) -> _Point | None:
        point = self.pair(pair)
        return self.plot.pixel(point) if point is not None else None

    def series(self, item: dict, key: str, variable: str) -> Callable[[float], float | None]:
        fn = compile_expr(item.get(key, 0), {*self.env, variable})
        env = self.env.copy()

        def evaluate(value):
            env[variable] = value
            return fn(env)

        return evaluate

    def function(self, item: dict, stroke: dict) -> _Point | None:
        plot = self.plot
        domain = plot.x
        if "domain" in item:
            limits = self.pair(item["domain"])
            if limits is None:
                return None
            domain = domain.intersect(limits)
        if domain.lo > domain.hi:
            return None
        evaluate = self.series(item, "y", "x")
        values = [_pair(x, evaluate(x)) for x in domain.samples()]
        pixels = [plot.pixel(point) if point is not None else None for point in values]
        _curve(self.root, pixels, stroke, 2 * plot.height)
        x = self.value(item["labelAt"]) if "labelAt" in item else float(domain.hi - Decimal("0.08") * plot.x.span)
        point = _pair(x, evaluate(x)) if x is not None and math.isfinite(x) else None
        return self.label_offset(plot.pixel(point) if point is not None else None, 0, 0.07)

    def parametric(self, item: dict, stroke: dict) -> _Point | None:
        limits = self.pair(item["t"])
        if limits is None:
            return None
        x, y = (self.series(item, key, "t") for key in ("x", "y"))
        points = [_pair(x(t), y(t)) for t in _Range.from_values(*limits).samples()]
        pixels = [self.plot.pixel(point) if point is not None else None for point in points]
        _curve(self.root, pixels, stroke)
        return next((pixel for point, pixel in reversed(list(zip(points, pixels, strict=True)))
                     if point is not None and self.plot.visible(point)), None)

    def area(self, item: dict, color: str) -> _Point | None:
        limits = self.pair(item["x"])
        if limits is None:
            return None
        domain = self.plot.x.intersect(limits)
        if domain.lo > domain.hi:
            return None
        top, bottom = (self.series(item, key, "x") for key in ("top", "bottom"))
        upper, lower = [], []

        def flush():
            if len(upper) > 1:
                _element(self.root, "polygon", points=_points([*upper, *reversed(lower)]),
                         fill=color, fill_opacity="0.18")
            upper.clear()
            lower.clear()

        for x in domain.samples():
            a, b = _pair(x, top(x)), _pair(x, bottom(x))
            pa = self.plot.pixel(a) if a is not None else None
            pb = self.plot.pixel(b) if b is not None else None
            if pa is None or pb is None:
                flush()
                continue
            upper.append(pa)
            lower.append(pb)
        flush()
        middle = float((domain.lo + domain.hi) / 2)
        a, b = top(middle), bottom(middle)
        return self.plot.pixel((middle, a / 2 + b / 2)) if a is not None and b is not None else None

    def bars(self, item: dict, color: str) -> _Point | None:
        half = item.get("width", 0.8) / 2
        label = None
        tallest = -math.inf
        for data in item["data"]:
            point = self.pair(data)
            if point is None:
                continue
            x, height = point
            a = self.plot.pixel((x - half, 0))
            b = self.plot.pixel((x + half, height))
            if a is not None and b is not None:
                _element(self.root, "rect", x=_px(a[0]), y=_px(min(a[1], b[1])), width=_px(b[0] - a[0]),
                         height=_px(abs(a[1] - b[1])), fill=color, fill_opacity="0.55", stroke=color, stroke_width=1)
                if height > tallest:
                    tallest = height
                    label = self.plot.pixel(point)
        return self.label_offset(label, 0, 0.07)

    def linear(self, item: dict, stroke: dict) -> _Point | None:
        kind = item["type"]
        ends = item["through"] if kind == "line" else [item.get("from", [0, 0]), item["to"]]
        a, b = (self.pixel(point) for point in ends)
        if a is None or b is None:
            return None
        if kind == "line":
            extended = _extended_line(self.plot, a, b)
            if extended is None:
                return None
            a, b = extended
        _line(self.root, a, b, **stroke)
        if kind == "vector":
            dx, dy = b[0] - a[0], b[1] - a[1]
            length = math.hypot(dx, dy)
            if length:
                ux, uy = dx / length, dy / length
                size = min(11, length)
                tail = (b[0] - size * ux, b[1] - size * uy)
                corner = size * 0.42
                arrow = [b, (tail[0] - corner * uy, tail[1] + corner * ux),
                         (tail[0] + corner * uy, tail[1] - corner * ux)]
                _element(self.root, "polygon", points=_points(arrow), fill=stroke["stroke"])
        if kind == "segment":
            return self.label_offset(((a[0] + b[0]) / 2, (a[1] + b[1]) / 2), 0.03, 0.06)
        return self.label_offset(b, 0.03, 0.06)

    def circle(self, item: dict, stroke: dict) -> _Point | None:
        center = self.pixel(item["center"])
        radius = self.value(item["r"])
        if center is None or radius is None or radius < 0:
            return None
        cx, cy = center

        def pixel_radius(axis: _Range, length: float) -> float:
            return min(1e9, float(Decimal(str(radius)) / axis.span) * length)

        rx = pixel_radius(self.plot.x, _WIDTH)
        ry = pixel_radius(self.plot.y, self.plot.height)
        fill = stroke["stroke"] if item.get("fill") else "none"
        _element(self.root, "ellipse", cx=_px(cx), cy=_px(cy), rx=_px(rx), ry=_px(ry),
                 fill=fill, fill_opacity="0.15", **stroke)
        return cx + 0.75 * rx, cy - 0.75 * ry

    def polygon(self, item: dict, stroke: dict) -> _Point | None:
        points = [self.pixel(pair) for pair in item["points"]]
        finite = [point for point in points if point is not None]
        if len(finite) != len(points):
            return None
        fill = stroke["stroke"] if item.get("fill", True) else "none"
        _element(self.root, "polygon", points=_points(finite), fill=fill, fill_opacity="0.15", **stroke)
        return sum(p[0] for p in finite) / len(finite), sum(p[1] for p in finite) / len(finite)

    def label_offset(self, point: _Point | None, xspan: float, yspan: float) -> _Point | None:
        if point is None:
            return None
        return point[0] + xspan * _WIDTH, point[1] - yspan * self.plot.height

    def item(self, item: dict) -> None:
        kind = item["type"]
        color = _COLORS[item.get("color", "ink" if kind in {"point", "segment", "line", "text"} else "blue")]
        stroke = _stroke(color, item.get("style") == "dashed")
        if kind == "line":
            stroke["stroke_width"] = 1.5
        if kind == "function":
            label = self.function(item, stroke)
        elif kind == "parametric":
            label = self.parametric(item, stroke)
        elif kind == "area":
            label = self.area(item, color)
        elif kind == "bars":
            label = self.bars(item, color)
        elif kind in {"vector", "segment", "line"}:
            label = self.linear(item, stroke)
        elif kind == "circle":
            label = self.circle(item, stroke)
        elif kind == "polygon":
            label = self.polygon(item, stroke)
        else:
            label = self.pixel(item["at"])
            if label is not None and kind == "point":
                x, y = label
                attrs = {"fill": _CARD, "stroke": color, "stroke_width": 2} if item.get("movable") else {"fill": color}
                _element(self.root, "circle", cx=_px(x), cy=_px(y), r=6 if item.get("movable") else 4.5, **attrs)
                label = self.label_offset(label, 0.03, 0.06)
        tex = item.get("tex") if kind == "text" else item.get("label")
        if tex and label is not None:
            x, y = label
            anchor = "end" if kind != "text" and x > _WIDTH - 70 else "start"
            _text(self.root, x, y, _tex_runs(tex), fill=color, font_family=_MATH_FONT, font_size=14, text_anchor=anchor)


def render_svg(fig: dict) -> str:
    """Render the initial state of a checked figure as a standalone SVG."""
    # Keep viewport arithmetic independent of the caller's decimal context.
    with localcontext(Context(prec=340)):
        return _render_svg(fig)


def _render_svg(fig: dict) -> str:
    title = _markdown_runs(fig.get("title", ""))
    caption = _markdown_runs(fig.get("caption", ""))
    params, readouts = fig.get("params", []), fig.get("readouts", [])
    plot = _plot(fig, 31 if _plain(title) else 0)
    height = plot.bottom + (24 if params or readouts else 0) + (25 if _plain(caption) else 0)
    root = ET.Element("svg", {"xmlns": "http://www.w3.org/2000/svg", "viewBox": f"0 0 {_WIDTH} {_px(height)}",
                              "width": str(_WIDTH), "height": _px(height), "role": "img"})
    _element(root, "title").text = _XML_CONTROL.sub("", _plain(title) or fig["id"])
    _element(root, "desc").text = _XML_CONTROL.sub("", _plain(caption))
    _element(root, "rect", x="0.5", y="0.5", width=_WIDTH - 1, height=_px(height - 1), rx=6, fill=_CARD, stroke=_GRID)
    clip = _element(_element(root, "defs"), "clipPath", id="plot")
    _element(clip, "rect", x=0, y=plot.top, width=_WIDTH, height=_px(plot.height))
    _grid_and_axes(root, plot, fig.get("grid", True), fig.get("axes", True))

    env = {param["name"]: _env_number(param["value"]) for param in params}
    for item in fig["items"]:
        if item["type"] == "point" and item.get("movable"):
            for axis, value in zip(("x", "y"), item["at"], strict=True):
                env[f"{item['id']}.{axis}"] = _env_number(value)
    draw = _Draw(_element(root, "g", clip_path="url(#plot)"), plot, env)
    for item in fig["items"]:
        draw.item(item)

    if _plain(title):
        _text(root, 12, 20, title, fill=_INK, font_family=_SANS_FONT, font_size=14, font_weight=700)
    foot = plot.bottom
    if params or readouts:
        values: _Runs = []
        for param in params:
            values.extend([*_tex_runs(param.get("label", param["name"])), (f" = {_number(env[param['name']])}   ", False)])
        for readout in readouts:
            value = draw.value(readout["value"])
            digits = int(readout.get("digits", 3))
            shown = f"{value:.{digits}f}" if value is not None else "—"
            values.extend([*_tex_runs(readout["label"]), (f" = {shown}   ", False)])
        text = _element(root, "text", x=12, y=_px(foot + 17), fill=_MUTED, font_family=_MATH_FONT, font_size=14)
        text.set("xml:space", "preserve")
        _append_text(text, values)
        foot += 24
    if _plain(caption):
        _text(root, 12, foot + 17, caption, fill=_MUTED, font_family=_SANS_FONT, font_size=12)
    return ET.tostring(root, encoding="unicode") + "\n"


def _env_number(value: int | float) -> float:
    try:
        return float(value)
    except OverflowError:
        return -math.inf if value < 0 else math.inf


def figure_save(figure: dict, name: str, overwrite: bool = False) -> dict:
    """为 Obsidian 中的笔记、碎片和课程路线保存 SVG；课件请直接写 ```widget:figure``` 围栏。"""
    errors = schemas.validate_widget("figure", figure) or check(figure)
    if errors:
        raise ToolError("图示校验失败：\n" + "\n".join(errors))
    study = context.get_study()
    setting = (study.vault_config().get("folders") or {}).get("figure", "图示")
    try:
        if not isinstance(setting, str) or not setting or Path(setting).is_absolute():
            raise ValueError
        folder = paths.resolve_inside(study.root, setting)
        filename = paths.sanitize_filename(paths.sanitize_filename(name).lstrip("."))
        path = folder / f"{filename}.svg"
        paths.resolve_inside(folder, path)
        lock = path.with_name(f".{path.name}")
        if lock.with_name(lock.name + ".lock").is_symlink():
            raise ValueError
    except (OSError, ValueError, RuntimeError) as exc:
        raise ToolError("vault.yaml 的 folders.figure 须为库内相对目录，图示文件也须在该目录内。") from exc
    svg = render_svg(figure).encode("utf-8")
    with store.file_lock(lock):
        existing = path.read_bytes() if path.exists() else None
        if existing != svg:
            if existing is not None and not overwrite:
                raise ToolError(f"已有同名图「{path.name}」：换个名字，或用 overwrite=true 覆盖。")
            store.atomic_write_bytes(path, svg)
    relative = path.relative_to(study.root.resolve()).as_posix()
    return {"path": relative, "embed": f"![[{relative}]]"}


def register(mcp) -> None:
    mcp.tool()(figure_save)
