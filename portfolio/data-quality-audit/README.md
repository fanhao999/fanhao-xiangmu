# 表格质量检查

逐行检查 CSV 的编号、日期和金额。编号 001 的前导零要保留；遇到重复编号，两条都标出来，不擅自删掉一条。金额用 `Decimal` 核对数量乘单价。

在仓库根目录运行（Python 3.10+）：

```bat
py portfolio/data-quality-audit/run.py
py portfolio/data-quality-audit/run.py --test
py portfolio/data-quality-audit/run.py --issues-csv data-issues-v2.csv
```

自带样表 6 条，1 条通过。把 003 的金额从 99 改成 100 后，应有 2 条通过；002 的重复问题还在。导出的 CSV 保留原表行号，一行列一个问题。一个源记录可能报多个问题，所以问题数不等于异常记录数。程序不会修改原表或覆盖已有导出文件。

参考：[数据质量岗位职责](https://maker.haier.net/client/practicemobile/jobdetail/id/10001477)。
