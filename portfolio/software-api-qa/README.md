# 订单接口回归

接口允许订购 1–100 件。1 和 100 应返回 201；0、101、缺少数量、布尔值和字符串应返回 400。测试同时核对状态码和响应字段，避免错误原因写错却没被发现。

从仓库根目录运行，需要 Python 3.10+：

```bat
py portfolio/software-api-qa/run.py
py portfolio/software-api-qa/run.py --test
py portfolio/software-api-qa/run.py --simulate-regression --report defects-v2.json
```

最后一条命令故意把接口上限改成 99。数量为 100 的 QA-02 应失败，报告记录请求、预期和实际响应，程序返回非零。报告不会覆盖已有同名文件。

接口在本机临时启动，用完即退出。不连生产服务，不测性能。参考：[接口与功能测试岗位职责](https://maker.haier.net/client/campus/deliverfirst/id/60/fid/7/rid/467.html)。
