# 向量与线性组合

两个数字排成一列，不只是一个记号。它也可以表示平面上的一次移动：向右多少，再向上多少。

本节我们把一个方程组读成一幅图。教材出处 [§1.1 p.1](cite:strang/1)。

## 先看列向量

设 $v_1=(2,1)$，$v_2=(-1,2)$。改变它们的系数，就是改变沿这两个方向走多远。

$$c_1v_1+c_2v_2=b.$$

> 先预测，再移动滑块。你觉得两个不平行的方向，能不能到达平面上任意一点？

```widget:predict
{"v":1,"id":"prediction","prompt":"$v_1$ 与 $v_2$ 不平行。它们的线性组合能到达哪里？","kind":"mcq","choices":[{"id":"line","text":"一条直线"},{"id":"plane","text":"整个平面"}],"reveal":"两个不平行的向量张成整个平面。每个目标 $b$ 都能写成它们的线性组合。参见 [p.2](cite:strang/2)。"}
```

```widget:lincomb2d
{"v":1,"id":"combination","title":"用两个方向到达 b","vectors":[{"name":"v_1","value":[2,1]},{"name":"v_2","value":[-1,2]}],"target":[3,4],"showSpan":true,"submit":true,"range":6}
```

细虚线表示原向量；深色线段把缩放后的向量首尾相接。蓝色箭头从原点直接指向终点。

## 再看退化的情形

如果 $w_2=2w_1$，滑块仍有两个，可终点永远留在同一条直线上。这就是“方向不够”。

```widget:lincomb2d
{"v":1,"id":"dependent","vectors":[{"name":"w_1","value":[1,1]},{"name":"w_2","value":[2,2]}],"showSpan":true,"range":5}
```

## 检查你的理解

```widget:quiz
{"v":1,"id":"vector-answer","prompt":"计算 $2(2,1)+(-1,2)$。输入结果向量。","kind":"vector","placeholder":"例如：3, 4"}
```

```widget:quiz
{"v":1,"id":"reflection","prompt":"用自己的话解释：为什么两个平行向量不能张成平面？","kind":"text"}
```

| 观察 | 代数语言 |
| --- | --- |
| 两个方向不平行 | 线性无关 |
| 所有终点落在一条直线上 | 张成空间是一条直线 |

- [x] 观察向量的首尾相接
- [ ] 在对话里解释你的发现

## 组件错误示例

下面两处故意写坏，用来检查课文是否仍然可读。

```widget:quiz
{"v":1,"id":"broken-json","prompt":
```

```widget:lincomb2d
{"v":1,"id":"broken-schema","vectors":[]}
```

这段正文应当始终显示。回到 [教材 p.3](cite:strang/3)，对照图形再想一遍。
