# Fanhao 的业务系统作品集

**旗舰项目：[联仓 · 供应链协同平台](flagship/liancang/README.md)**  
从采购审批、供应商比价到破损复核、库存预留、分批发货和客户签收。支持角色切换、SQLite 持久化及 HTTP 验收测试。Windows 双击 `flagship/liancang/run-windows.bat` 启动本地演示。

其他岗位练习见 [岗位作品集](portfolio/README.md)。下方保留原订单对账工具的说明与入口。

# 订单对账工具 / Order Reconciler

在你的电脑上比对订单表和发货表，找出逾期欠发、未到期欠发和超发。一个订单可以有多个明细行，某个明细行也可以分多批发货。文件不上传，不需要帐号、数据库或服务器。本仓库是个人作品，样例数据为虚构。

## Windows 上运行

使用 Python 3.10 或更高版本（需要标准版 Tkinter）。只处理 CSV 可跳过安装依赖；使用 Excel `.xlsx` 时先安装：

```powershell
py -m pip install -r requirements.txt
py app.py
```

没有 `py` 的环境可用 `python`。如果要直接试 CSV，从 `py app.py` 开始，点击「加载样例」。这不是打包好的 EXE。

## 90 秒演示

1. 加载样例。A2 第 1 行订了 100 件，两批发了 40 和 25 件，显示欠发 35 件；第 2 行已发齐，两条明细不会串单。
2. A3 截止日未到，完全没发也不算逾期；A4 超发 2 件。
3. 导出差异。输出为带 UTF-8 BOM 的 CSV，可用 Excel 打开，只包含有差异的订单行。
4. 把样例发货记录复制一行再核对，会指出重复记录并阻止生成不可信的差异清单。

## 表头与规则

- **订单表**：`订单号,行号,订购数量,承诺发货日`
- **发货表**：`发货单号,订单号,行号,发货数量`
- CSV 接受 UTF-8（含 BOM）或 GB18030；XLSX 读取第一张表，首行为表头。请使用明细原值而非公式；有前导 0 的编号请用文本格式。
- 按「订单号＋行号」汇总；同一「发货单号＋订单号＋行号」不能重复。有效批次累加，找不到订单行、非法数量或重复记录时停止导出，不修改原表。
- 检查日严格晚于承诺发货日，且有欠发，才算逾期。工具只核对发货，不判断签收、不替代库存或财务系统。

## 命令行与测试

```bash
python reconcile.py examples/orders.csv examples/shipments.csv --as-of 2026-12-20 --output differences.csv
python -m unittest discover -s tests -v
```

## 其他岗位项目

[按简历方向查看作品集](portfolio/README.md)：ERP 实施、软件测试、AI 应用测试、数据处理、采购助理和订单管理。
