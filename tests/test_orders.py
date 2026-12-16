from fastapi import FastAPI
from fastapi.testclient import TestClient
from decimal import Decimal
from app.orders import router

app = FastAPI()
app.include_router(router)
client = TestClient(app)


def test_decimal_quote():
    items = [{"price": "10.50", "quantity": 2}, {"price": "5.25", "quantity": 3}]
    response = client.post("/orders/quote", json=items)
    assert response.status_code == 200
    assert Decimal(response.json()["total"]) == Decimal("36.75")


def test_invalid_quantity():
    assert client.post("/orders/quote", json=[{"price": "3.50", "quantity": "bad"}]).status_code == 422
