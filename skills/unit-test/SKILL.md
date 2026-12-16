---
name: unit-test
description: 为订单服务的金额和输入校验补充回归测试。
---

先复现问题，再修改实现。用字符串构造 Decimal，覆盖多商品、空列表和非法数量。
从工作区根运行 python -m pytest -q，按退出码判断结果，保留失败断言。
