"""Pure decision rules: no database, no network, no clock. The same input always gives the same answer."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

Payment = Mapping[str, Any]


@dataclass(frozen=True)
class Claim:
    amount_paise: int | None = None
    last4: str | None = None
    utr: str | None = None


@dataclass(frozen=True)
class Decision:
    code: str
    payment: Payment | None = None
    options: tuple[Payment, ...] = ()


def _event_ts(p: Payment) -> float:
    return p["settled_ts"] if p["status"] == "SETTLED" and p["settled_ts"] is not None else p["created_ts"]


def _is_recent(p: Payment, now: float, window: float) -> bool:
    # A payment still open at the bank or in review stays relevant however long it takes.
    return p["status"] in ("DEEMED_APPROVED", "RISK_HOLD") or now - _event_ts(p) <= window


def classify(p: Payment, announced: set[str], in_flight: set[str], bound_vpa: str, now: float,
             window: float) -> Decision:
    if p["payee_vpa"].lower() != bound_vpa.lower():
        return Decision("WRONG_ACCOUNT", p)
    status = p["status"]
    if status == "DEEMED_APPROVED":
        return Decision("PENDING", p)
    if status == "RISK_HOLD":
        return Decision("RISK", p)
    if status != "SETTLED":
        return Decision("FAILED", p)
    if p["settled_ts"] is None or now - p["settled_ts"] > window:
        return Decision("STALE", p)
    if p["rrn"] in announced:
        return Decision("ALREADY", p)
    if p["rrn"] in in_flight:
        return Decision("IN_FLIGHT", p)
    return Decision("DELIVER", p)


def decide(claim: Claim, payments: Sequence[Payment], *, merchant_id: str, bound_vpa: str,
           announced: set[str], in_flight: set[str], now: float, window: float) -> Decision:
    """Match a spoken or receipt claim to exactly one payment, or refuse with a reason.

    Evidence that contradicts the ledger is never ignored.
    """
    def one(p: Payment) -> Decision:
        return classify(p, announced, in_flight, bound_vpa, now, window)

    mine = [p for p in payments if p["merchant_id"] == merchant_id]

    if claim.utr:
        match = next((p for p in payments if p["rrn"] == claim.utr), None)
        if match is None:
            return Decision("NOT_FOUND")
        if match["merchant_id"] != merchant_id:
            return Decision("OTHER_SHOP")
        if claim.amount_paise is not None and claim.amount_paise != match["amount_paise"]:
            return Decision("AMOUNT_MISMATCH", match)
        if claim.last4 and not match["rrn"].endswith(claim.last4):
            return Decision("DIGITS_MISMATCH")
        return one(match)

    if claim.amount_paise is None and not claim.last4:
        return Decision("NEED_AMOUNT")

    matches = [p for p in mine if claim.amount_paise is None or p["amount_paise"] == claim.amount_paise]
    if not matches:
        return Decision("NOT_FOUND")
    if claim.last4:
        matches = [p for p in matches if p["rrn"].endswith(claim.last4)]
        if not matches:
            return Decision("DIGITS_MISMATCH")

    recent = sorted((p for p in matches if _is_recent(p, now, window)), key=_event_ts, reverse=True)
    if not recent:
        return Decision("STALE", max(matches, key=_event_ts))
    if len(recent) > 1:
        return Decision("WHICH_ONE", options=tuple(recent[:4]))
    return one(recent[0])
