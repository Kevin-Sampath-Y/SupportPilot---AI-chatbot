"""Deterministic synthetic seed data. All people, emails and orders are fictional (@example.com).

Eight edge-case orders are hard-coded because the test scenarios depend on them; dates are relative
to today so "delivered 45 days ago" stays true on any run date. 30 filler orders use Faker seed 42.
"""

import random
from datetime import date, datetime, timedelta
from decimal import Decimal

from faker import Faker
from sqlalchemy.orm import Session

from supportpilot.constants import DEFAULT_SEED
from supportpilot.db.models import (
    Agent,
    ChatLog,
    Counter,
    Customer,
    Escalation,
    Order,
    OrderItem,
    OtpCode,
    ReturnRequest,
    Ticket,
)

FIXED_CUSTOMERS = [
    ("CUST-0001", "Asha Rao", "asha.rao@example.com"),
    ("CUST-0002", "Ravi Kumar", "ravi.kumar@example.com"),
    ("CUST-0003", "Meera Iyer", "meera.iyer@example.com"),
    ("CUST-0004", "John Mathew", "john.mathew@example.com"),
    ("CUST-0005", "Priya Nair", "priya.nair@example.com"),
    ("CUST-0006", "Arjun Das", "arjun.das@example.com"),
    ("CUST-0007", "Sara Khan", "sara.khan@example.com"),
]

PRODUCTS = [
    ("SKU-MOUSE", "Wireless Mouse", "29.99"),
    ("SKU-KEYB", "Mechanical Keyboard", "59.00"),
    ("SKU-HDMI", "HDMI Cable", "9.99"),
    ("SKU-BOTTLE", "Steel Water Bottle", "14.50"),
    ("SKU-LAMP", "Desk Lamp", "24.00"),
    ("SKU-BAG", "Laptop Backpack", "39.00"),
    ("SKU-HEAD", "Headphones", "79.00"),
    ("SKU-STAND", "Phone Stand", "7.50"),
]

DEMO_AGENTS = [
    ("AGT-001", "priya", "Priya Menon", "agent"),
    ("AGT-002", "rahul", "Rahul Verma", "agent"),
    ("AGT-003", "dana", "Dana Fernandes", "supervisor"),
]


def ensure_demo_agents(session: Session, force: bool = False) -> int:
    """Create the demo staff accounts when none exist (never in prod unless forced). Returns how many were added."""
    from supportpilot.config import get_settings
    from supportpilot.services.agent_auth import create_agent

    settings = get_settings()
    if settings.APP_ENV == "prod" and not force:
        return 0
    if session.query(Agent).count() > 0:
        return 0
    for agent_id, username, name, role in DEMO_AGENTS:
        create_agent(session, agent_id, username, name, role, settings.DEMO_AGENT_PASSWORD)
    return len(DEMO_AGENTS)


STATUSES = ["placed", "shipped", "delivered", "delayed", "cancelled", "refund_pending"]


def _d(days: int) -> date:
    """Date `days` from today (negative = past)."""
    return date.today() + timedelta(days=days)


STREETS = ["MG Road", "Park Street", "Lake View Lane", "Residency Road", "Brigade Road", "Marine Drive"]
CITIES = ["Bengaluru 560001", "Kolkata 700016", "Mumbai 400001", "Chennai 600002", "Pune 411001", "Kochi 682001"]


def _address(index: int) -> str:
    """Deterministic fictional shipping address."""
    return f"{10 + index * 3} {STREETS[index % len(STREETS)]}, {CITIES[index % len(CITIES)]}"


def _fixed_orders() -> list[dict]:
    return [
        dict(
            order_id="QC-10001",
            customer_id="CUST-0001",
            status="shipped",
            order_date=_d(-4),
            shipped_date=_d(-2),
            expected_delivery_date=_d(3),
            total="59.99",
            carrier="BlueDart",
            tracking="BD1000100",
            items=[("SKU-MOUSE", "Wireless Mouse", 1, "59.99")],
        ),
        dict(
            order_id="QC-10002",
            customer_id="CUST-0001",
            status="delivered",
            order_date=_d(-16),
            shipped_date=_d(-14),
            delivered_date=_d(-12),
            total="84.50",
            carrier="DTDC",
            tracking="DT1000200",
            items=[("SKU-LAMP", "Desk Lamp", 2, "24.00"), ("SKU-BOTTLE", "Steel Water Bottle", 1, "36.50")],
        ),
        dict(
            order_id="QC-10003",
            customer_id="CUST-0002",
            status="delivered",
            order_date=_d(-50),
            shipped_date=_d(-48),
            delivered_date=_d(-45),
            total="39.00",
            carrier="DTDC",
            tracking="DT1000300",
            items=[("SKU-BAG", "Laptop Backpack", 1, "39.00")],
        ),
        dict(
            order_id="QC-10004",
            customer_id="CUST-0003",
            status="delayed",
            order_date=_d(-12),
            shipped_date=_d(-9),
            expected_delivery_date=_d(-3),
            total="129.00",
            carrier="BlueDart",
            tracking="BD1000400",
            delay_reason="Carrier hub congestion",
            items=[("SKU-KEYB", "Mechanical Keyboard", 1, "59.00"), ("SKU-HEAD", "Headphones", 1, "70.00")],
        ),
        dict(
            order_id="QC-10005",
            customer_id="CUST-0004",
            status="cancelled",
            order_date=_d(-6),
            total="24.00",
            items=[("SKU-LAMP", "Desk Lamp", 1, "24.00")],
        ),
        dict(
            order_id="QC-10006",
            customer_id="CUST-0005",
            status="refund_pending",
            order_date=_d(-20),
            delivered_date=_d(-10),
            total="72.00",
            carrier="DTDC",
            tracking="DT1000600",
            items=[("SKU-HEAD", "Headphones", 1, "72.00")],
        ),
        dict(
            order_id="QC-10007",
            customer_id="CUST-0006",
            status="delivered",
            order_date=_d(-9),
            delivered_date=_d(-5),
            total="249.00",
            carrier="BlueDart",
            tracking="BD1000700",
            items=[("SKU-KEYB", "Mechanical Keyboard", 3, "59.00"), ("SKU-STAND", "Phone Stand", 1, "72.00")],
        ),
        dict(
            order_id="QC-10008",
            customer_id="CUST-0007",
            status="placed",
            order_date=_d(-1),
            expected_delivery_date=_d(6),
            total="19.99",
            items=[("SKU-HDMI", "HDMI Cable", 2, "9.995")],
        ),
        dict(  # demo: cancellable order for the multi-order account (Asha)
            order_id="QC-10009",
            customer_id="CUST-0001",
            status="placed",
            order_date=_d(-1),
            expected_delivery_date=_d(6),
            total="118.00",
            items=[("SKU-HEAD", "Headphones", 1, "79.00"), ("SKU-BAG", "Laptop Backpack", 1, "39.00")],
        ),
        dict(  # demo: recently delivered, refund above the high-value threshold -> human approval
            order_id="QC-10010",
            customer_id="CUST-0001",
            status="delivered",
            order_date=_d(-12),
            shipped_date=_d(-10),
            delivered_date=_d(-8),
            total="138.00",
            carrier="BlueDart",
            tracking="BD1001000",
            items=[("SKU-KEYB", "Mechanical Keyboard", 1, "59.00"), ("SKU-HEAD", "Headphones", 1, "79.00")],
        ),
    ]


def _add_order(session: Session, spec: dict) -> None:
    order = Order(
        order_id=spec["order_id"],
        customer_id=spec["customer_id"],
        status=spec["status"],
        order_date=spec["order_date"],
        shipped_date=spec.get("shipped_date"),
        delivered_date=spec.get("delivered_date"),
        expected_delivery_date=spec.get("expected_delivery_date"),
        carrier=spec.get("carrier"),
        tracking_number=spec.get("tracking"),
        total_amount=Decimal(spec["total"]),
        currency="USD",
        delay_reason=spec.get("delay_reason"),
        shipping_address=_address(int(spec["order_id"][-2:])),
    )
    session.add(order)
    session.flush()
    for sku, name, qty, price in spec["items"]:
        session.add(
            OrderItem(
                order_id=order.order_id,
                sku=sku,
                product_name=name,
                quantity=qty,
                unit_price=Decimal(price).quantize(Decimal("0.01")),
            )
        )


def _filler(session: Session, seed: int) -> None:
    fake = Faker()
    Faker.seed(seed)
    rng = random.Random(seed)
    for i in range(30):
        cust_id = f"CUST-{8 + i:04d}"
        first, last = fake.first_name(), fake.last_name()
        email = f"{first}.{last}@example.com".lower().replace(" ", "").replace("'", "")
        email = email if "@" in email else f"user{i}@example.com"
        session.add(
            Customer(
                customer_id=cust_id,
                full_name=f"{first} {last}",
                email=email,
                created_at=datetime.now() - timedelta(days=rng.randint(30, 400)),
            )
        )
        session.flush()
        status = rng.choice(STATUSES)
        order_date = _d(-rng.randint(1, 60))
        shipped = order_date + timedelta(days=2) if status in ("shipped", "delivered", "delayed") else None
        delivered = (shipped + timedelta(days=3)) if status in ("delivered",) and shipped else None
        picks = rng.sample(PRODUCTS, rng.randint(1, 3))
        items = [(sku, name, rng.randint(1, 2), price) for sku, name, price in picks]
        total = sum(Decimal(p) * q for _, _, q, p in items)
        expected = _d(rng.randint(-3, 7)) if status in ("placed", "shipped", "delayed") else None
        session.add(
            Order(
                order_id=f"QC-{10101 + i}",
                customer_id=cust_id,
                status=status,
                order_date=order_date,
                shipped_date=shipped,
                delivered_date=delivered,
                expected_delivery_date=expected,
                carrier=rng.choice(["BlueDart", "DTDC"]) if shipped else None,
                tracking_number=f"TRK{rng.randint(1000000, 9999999)}" if shipped else None,
                total_amount=total,
                currency="USD",
                delay_reason="Weather disruption" if status == "delayed" else None,
                shipping_address=_address(i),
            )
        )
        session.flush()
        for sku, name, qty, price in items:
            session.add(
                OrderItem(
                    order_id=f"QC-{10101 + i}",
                    sku=sku,
                    product_name=name,
                    quantity=qty,
                    unit_price=Decimal(price),
                )
            )


def seed_database(session: Session, seed: int = DEFAULT_SEED, reset: bool = True) -> dict[str, int]:
    """Create (and optionally wipe first) the synthetic dataset. Returns row counts."""
    if reset:
        for model in (ChatLog, OtpCode, Agent, ReturnRequest, Counter, Escalation, Ticket, OrderItem, Order, Customer):
            session.query(model).delete()
        session.commit()
    for cid, name, email in FIXED_CUSTOMERS:
        session.add(
            Customer(
                customer_id=cid,
                full_name=name,
                email=email.lower(),
                created_at=datetime.now() - timedelta(days=200),
            )
        )
    session.flush()
    for spec in _fixed_orders():
        _add_order(session, spec)
    _filler(session, seed)
    session.commit()
    ensure_demo_agents(session)
    return {
        "customers": session.query(Customer).count(),
        "orders": session.query(Order).count(),
        "items": session.query(OrderItem).count(),
    }
