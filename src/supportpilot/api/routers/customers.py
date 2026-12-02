"""Authenticated customer endpoints: order history and self-service actions."""

from fastapi import APIRouter, Depends

from supportpilot.api.deps import get_customer, get_repo, require_api_key
from supportpilot.api.errors import AppError
from supportpilot.api.routers.orders import to_order_out
from supportpilot.db.models import Customer, Order
from supportpilot.db.repository import SupportRepository
from supportpilot.schemas import AddressIn, OrderOut, ReturnIn

router = APIRouter(prefix="/v1/me", dependencies=[Depends(require_api_key)])


def _own_order(repo: SupportRepository, customer: Customer, order_id: str) -> Order:
    """Order owned by the caller; others' orders look exactly like unknown ones."""
    order = repo.session.get(Order, order_id.strip().upper())
    if order is None or order.customer_id != customer.customer_id:
        raise AppError(404, "ORDER_NOT_FOUND", "No order found for that order id")
    return order


def _out(repo: SupportRepository, order: Order) -> OrderOut:
    ret = repo.get_return_for_order(order.order_id)
    return to_order_out(order, ret.status if ret else None)


@router.get("")
def me(customer: Customer = Depends(get_customer)) -> dict:
    """Profile of the logged-in customer."""
    return {"customer_id": customer.customer_id, "full_name": customer.full_name, "email": customer.email}


@router.get("/orders", response_model=list[OrderOut])
def my_orders(
    customer: Customer = Depends(get_customer), repo: SupportRepository = Depends(get_repo)
) -> list[OrderOut]:
    """Order history of the logged-in customer, newest first."""
    return [_out(repo, o) for o in repo.list_orders(customer.customer_id)]


@router.get("/orders/{order_id}", response_model=OrderOut)
def my_order(
    order_id: str, customer: Customer = Depends(get_customer), repo: SupportRepository = Depends(get_repo)
) -> OrderOut:
    """One order of the logged-in customer."""
    return _out(repo, _own_order(repo, customer, order_id))


@router.get("/orders/{order_id}/return-eligibility")
def eligibility(
    order_id: str, customer: Customer = Depends(get_customer), repo: SupportRepository = Depends(get_repo)
) -> dict:
    """Deterministic return-policy verdict for an order."""
    return repo.return_eligibility(_own_order(repo, customer, order_id))


@router.post("/orders/{order_id}/cancel")
def cancel(
    order_id: str, customer: Customer = Depends(get_customer), repo: SupportRepository = Depends(get_repo)
) -> dict:
    """Cancel an order that has not shipped."""
    return repo.cancel_order(_own_order(repo, customer, order_id))


@router.patch("/orders/{order_id}/address")
def change_address(
    order_id: str,
    body: AddressIn,
    customer: Customer = Depends(get_customer),
    repo: SupportRepository = Depends(get_repo),
) -> dict:
    """Change the shipping address of an order that has not shipped."""
    return repo.update_address(_own_order(repo, customer, order_id), body.address)


@router.post("/orders/{order_id}/return")
def request_return(
    order_id: str,
    body: ReturnIn,
    customer: Customer = Depends(get_customer),
    repo: SupportRepository = Depends(get_repo),
) -> dict:
    """Open a return/refund request (high-value refunds wait for human approval)."""
    return repo.create_return(_own_order(repo, customer, order_id), body.reason, body.session_id)
