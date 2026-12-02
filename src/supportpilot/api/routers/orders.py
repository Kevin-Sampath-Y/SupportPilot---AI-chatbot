"""Order lookup endpoint. Wrong email and unknown id return the SAME 404 body (no enumeration)."""

import re
from datetime import date

from fastapi import APIRouter, Depends, Query

from supportpilot.api.deps import get_fault, get_repo, require_api_key
from supportpilot.api.errors import AppError
from supportpilot.constants import ORDER_ID_PATTERN
from supportpilot.db.models import Order
from supportpilot.db.repository import LookupStatus, SupportRepository
from supportpilot.schemas import OrderItemOut, OrderOut

router = APIRouter(prefix="/v1/orders", dependencies=[Depends(require_api_key)])


def to_order_out(order: Order, return_status: str | None = None) -> OrderOut:
    """Map an ORM order to the API schema, computing days_since_delivery."""
    days = (date.today() - order.delivered_date).days if order.delivered_date else None
    return OrderOut(
        order_id=order.order_id,
        customer_name=order.customer.full_name,
        status=order.status,
        order_date=order.order_date,
        shipped_date=order.shipped_date,
        delivered_date=order.delivered_date,
        expected_delivery_date=order.expected_delivery_date,
        carrier=order.carrier,
        tracking_number=order.tracking_number,
        total_amount=float(order.total_amount),
        currency=order.currency,
        delay_reason=order.delay_reason,
        days_since_delivery=days,
        shipping_address=order.shipping_address,
        return_status=return_status,
        items=[
            OrderItemOut(sku=i.sku, product_name=i.product_name, quantity=i.quantity, unit_price=float(i.unit_price))
            for i in order.items
        ],
    )


@router.get("/{order_id}", response_model=OrderOut)
def get_order(
    order_id: str,
    email: str = Query(...),
    repo: SupportRepository = Depends(get_repo),
    fault: str | None = Depends(get_fault),
) -> OrderOut:
    """Return an order only when id and email both match."""
    if fault == "orders_down":
        raise AppError(503, "SERVICE_UNAVAILABLE", "Order service temporarily unavailable")
    normalised = order_id.strip().upper()
    if re.fullmatch(r"QC\d{5}", normalised):
        normalised = f"QC-{normalised[2:]}"
    if not re.fullmatch(ORDER_ID_PATTERN.replace(r"\b", ""), normalised):
        raise AppError(422, "INVALID_ORDER_ID", "Order id must look like QC-12345")
    result = repo.get_order_for_customer(normalised, email)
    if result.status != LookupStatus.OK or result.order is None:
        raise AppError(404, "ORDER_NOT_FOUND", "No order found for that order id and email")
    ret = repo.get_return_for_order(result.order.order_id)
    return to_order_out(result.order, ret.status if ret else None)


@router.get("/{order_id}/return-eligibility")
def guest_eligibility(order_id: str, email: str = Query(...), repo: SupportRepository = Depends(get_repo)) -> dict:
    """Read-only return-policy verdict for a guest who proved the order id + email pair."""
    normalised = order_id.strip().upper()
    if re.fullmatch(r"QC\d{5}", normalised):
        normalised = f"QC-{normalised[2:]}"
    result = repo.get_order_for_customer(normalised, email)
    if result.status != LookupStatus.OK or result.order is None:
        raise AppError(404, "ORDER_NOT_FOUND", "No order found for that order id and email")
    return repo.return_eligibility(result.order)
