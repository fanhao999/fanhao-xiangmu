# 供应商比价

要在 12 月 25 日前收齐 100 件。甲单价低，但含运费总价 1080 元；乙总价 1050 元，排第一。丙报价更便宜但交期来不及，丁供不齐，都不进入排序。

```bat
py portfolio/supplier-quote-compare/run.py
py portfolio/supplier-quote-compare/run.py --test
py portfolio/supplier-quote-compare/run.py --deadline 2026-12-22
```

在仓库根目录运行（Python 3.10+）。默认推荐乙，备选甲，差 30 元。把交期提前到 12 月 22 日后，若没有合格方案就留给人工复核。可用 `--qty 120` 改需求量。

报价按同一含税口径比较，假设一家公司能供齐。不处理拆单、账期和质量打分，也不自动下单。参考：[采购岗位职责](https://maker.haier.net/client/practicemobile/jobdetail/id/10001793)。
