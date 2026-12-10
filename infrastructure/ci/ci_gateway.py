"""Test-only Razorpay transport, mounted by the isolated CI overlay only."""
from types import SimpleNamespace
from uuid import uuid4

from app.config import settings
from app.gateway import RazorpayGateway
from app.main import app

if settings.razorpay_key_id != "rzp_test_ci_fixture":
    raise RuntimeError("The fixture gateway requires the isolated CI key")

orders = {}


def create_order(payload):
    gateway_id = f"order_ci_{uuid4().hex}"
    orders[gateway_id] = payload
    return {"id": gateway_id, **payload}


def fetch_payment(payment_id):
    order_id = payment_id.removeprefix("pay_ci_")
    return {"id": payment_id, "order_id": order_id, "status": "captured", **orders[order_id]}


def initialise(gateway):
    # The real signature verifier remains active. This client has no external transport.
    gateway._client = SimpleNamespace(
        order=SimpleNamespace(create=create_order),
        payment=SimpleNamespace(fetch=fetch_payment),
    )


RazorpayGateway.__init__ = initialise
