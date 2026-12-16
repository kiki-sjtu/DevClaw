---
name: fastapi-endpoint
description: 修改订单服务的 FastAPI 路由和请求模型。
---

先读 app/orders.py 中的请求体与响应模型。保持金额字段为 Decimal，区分 JSON 数组和对象。
用 TestClient 发一条正常请求和一条校验失败请求，在提交说明中写出实际返回码。
