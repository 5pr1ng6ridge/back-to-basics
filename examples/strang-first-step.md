# u1.1 向量与线性组合

**本节目标**：会按分量计算向量的和与数乘；能用图解释 $c\boldsymbol{v}+d\boldsymbol{w}$；能区分一个线性组合与所有线性组合组成的集合。

课本入口：[§1.1 p.2](cite:strang-ila/2)。本节范围 p.2–11；现在只做下面的热身，后续讲义会随对话逐步展开。

## 1 热身：把两个分量分别算清楚

本页是依据课本记号设计的**原创热身题**。可以先用纸笔，不必预习整节。我们使用列向量：

$$
\boldsymbol{v}=\begin{bmatrix}1\\1\end{bmatrix},\qquad
\boldsymbol{w}=\begin{bmatrix}2\\3\end{bmatrix}.
$$

```widget:quiz
{"v":1,"id":"warmup-add","kind":"vector","prompt":"计算 $\\boldsymbol{v}+\\boldsymbol{w}$。输入两个分量，例如 0, 0。","placeholder":"第一个分量, 第二个分量"}
```

```widget:quiz
{"v":1,"id":"warmup-scale","kind":"vector","prompt":"计算 $-2\\boldsymbol{v}$。再想一想：负号和数字 2 分别会让箭头发生什么变化？","placeholder":"第一个分量, 第二个分量"}
```

算完后回到对话，用一句话说明：**为什么第一题的答案仍有两个分量，而不是把四个数全加成一个数？** 不确定的地方直接说出来。

提交后请在对话中说「热身做完了」。老师会收到作答，再根据你的解释决定下一步；文字解释和推导在对话里审阅。
