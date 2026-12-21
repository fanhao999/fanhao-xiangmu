# 订单发货对账与跟单

按订单号和行号对齐订单及发货记录。样例 A2 第 1 行订购 100 件，两批分别发出 40 和 25 件，欠发 35 件，且已过承诺发货日。第 2 行单独算。重复的发货明细要先核实，不会直接加到总数里。

[桌面工具安装说明](../../README.md#windows-上运行)。在仓库根目录也可以运行：

```bat
py reconcile.py examples/orders.csv examples/shipments.csv --as-of 2026-12-20 --output differences.csv
py portfolio/order-management/followup.py --output followup-v2.csv
```

第一条做对账；第二条仅用内置样例生成跟进清单，标出欠发、超发时应找谁核对。这里不判断签收；要演示「已发出，待签收」，看[联仓](../../flagship/liancang/)的「库存与履约」。

参考：[订单交付岗位职责](https://maker.haier.net/client/job/detail/id/10232952)。
