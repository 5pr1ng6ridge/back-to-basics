# Expressions in `widget:figure`

One small grammar, implemented twice: `viewer/src/lib/expr.ts` (the desk draws the figure) and
`server/src/study_harness/figure.py` (lesson_save checks it, and static SVG export evaluates it).
Both implementations must pass `figure-expr.cases.json`.

```
expr    := sum
sum     := product (("+" | "-") product)*
product := unary (("*" | "/") unary)*
unary   := ("+" | "-") unary | power
power   := atom ("^" unary)?          # right-associative: 2^3^2 = 2^9; -2^2 = -4; 2^-1 = 0.5
atom    := number | name | name "(" expr ("," expr)* ")" | "(" expr ")"
number  := digits ["." digits] [("e"|"E") ["+"|"-"] digits] | "." digits ...
name    := letter (letter | digit | "_")* ["." ("x" | "y")]
```

- Whitespace is ignored. Multiplication is always written: `2*x`, not `2x` (error: 「乘号不能省略」).
- Names: the variable of the item (`x` for function/area expressions, `t` for parametric ones), slider names,
  `P.x` / `P.y` for a movable point with id `P`, and the constants `pi` and `e`. Anything else is an
  unknown-name error. Slider and point ids may not be `x`, `t`, `pi`, `e` or a function name.
- Functions (fixed arity): `sin cos tan asin acos atan sinh cosh tanh exp ln log10 log2 sqrt abs floor ceil sign`
  take 1 argument; `atan2(y, x)`, `min(a, b)`, `max(a, b)` and `mod(a, b)` take 2. `log` is not accepted
  (ambiguous: write `ln`, `log10` or `log2`). `mod(a, b)` is `a - b*floor(a/b)` (sign of b).
- Evaluation is IEEE double. Results that are not finite (division by zero, `sqrt(-1)`, `ln(0)`) are not errors:
  the point is simply not drawn (a curve breaks there).
- Errors are reported in Chinese with the offending text, e.g. `未知名称 q`, `乘号不能省略：2x`,
  `sin 需要 1 个参数`, `sin 后面要跟括号`, `括号不配对`, `表达式不完整`, `表达式为空`,
  `无法识别的字符 $`, `逗号只能用在函数参数里`, `未知函数 foo`; for `log` the message names `ln`, `log10`, `log2`.
