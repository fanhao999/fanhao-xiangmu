# 回答与引用回归

用相同的五条样例比较两版模拟答复。能不能回答、引用有没有指到正确来源，分开判。缺少资料时应说明资料不足，不能随便给个出处。

```bat
py portfolio/ai-answer-eval/run.py
py portfolio/ai-answer-eval/run.py --test
```

在仓库根目录运行（Python 3.10+）。基线通过 1 条，候选通过 4 条。E5 给了答复，但引用错了，所以仍失败。输出分别列出已修复、新增失败和未修复的用例，不用总通过数替代逐条检查。

可在 `cases.json` 把 E5 的候选引用从 S1 改成 S2，再运行第一条命令，候选应变为 5/5；原始自测按原题数据断言，练完记得还原。

这套练习只回放固定样例，不调用模型，也不以五条结果代表真实模型效果。参考：[AI 评测岗位职责](https://maker.haier.net/client/job/detail/id/10233270/recommend_record/1)。
