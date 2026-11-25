# 消元：把方程组一步步变简单

这一节只做一件事：用你选择的行变换，把主元下方的数消成零。教材出处 [§2.1 p.5](cite:strang/5)。

## 先预测一个乘数

```widget:predict
{"v":1,"id":"predict-multiplier","kind":"numeric","prompt":"第一行首项是 $2$，第二行首项是 $4$。为了消掉 $4$，你准备减去第一行的多少倍？","reveal":"我们减去第一行的 $2$ 倍，记作 $\\ell_{21}=2$。下一步仍由你来决定。"}
```

## 自己完成消元

从下面的矩阵开始。选行、填入乘数，再应用操作。每一步都用精确分数计算。

```widget:rowreduce
{"v":1,"id":"strang-elimination","title":"三个主元的来历","A":[[2,4,-2],[4,9,-3],[-2,-3,7]],"b":[2,7,6],"goal":"upper","allow":["eliminate","swap","scale"],"showMultipliers":true,"submit":true}
```

```widget:quiz
{"v":1,"id":"last-pivot","kind":"numeric","prompt":"完成上面的消元后，第三个主元是多少？"}
```

## 从阶梯形到简化阶梯形

下面允许缩放行。除了主元下方，还要消去主元上方的数，并把每个主元变成 $1$。

```widget:rowreduce
{"v":1,"id":"small-rref","A":[[1,2],[0,2]],"b":[3,2],"goal":"rref","allow":["scale","eliminate","swap"],"showMultipliers":true}
```

```widget:quiz
{"v":1,"id":"matrix-answer","kind":"matrix","prompt":"写出二阶单位矩阵 $I_2$，每行一行。"}
```

```widget:quiz
{"v":1,"id":"expression","kind":"expr","prompt":"把 $(x+1)^2$ 展开。"}
```

```widget:quiz
{"v":1,"id":"operations","kind":"mcq","multi":true,"prompt":"哪些操作不会改变方程组的解集？可多选。","choices":[{"id":"swap","text":"交换两行"},{"id":"zero","text":"把一行乘以 $0$"},{"id":"subtract","text":"从一行减去另一行的倍数"}]}
```

```widget:quiz
{"v":1,"id":"single-choice","kind":"mcq","prompt":"行交换后，方程组的解集如何变化？","choices":[{"id":"same","text":"保持不变"},{"id":"different","text":"一定改变"}]}
```

```widget:predict
{"v":1,"id":"predict-text","kind":"text","prompt":"如果某一步出现全零行，你认为它在告诉我们什么？","reveal":"它告诉我们有一条方程没有提供新的限制。是否有解，还要一起检查增广列。"}
```

## 回顾

你做的不是机械地“抹掉数字”，而是在保持解集不变的前提下，重新组织方程。[教材 p.8](cite:strang/8) 给出了同一过程的矩阵写法。
