class InvalidStateTransitionError(Exception):
    """Raised when an invalid order or payment state transition is attempted."""


ORDER_TRANSITIONS: dict[str, set[str]] = {
    "pending": {"paid", "failed", "cancelled"},
    "paid": {"refunded"},
    "failed": set(),
    "cancelled": set(),
    "refunded": set(),
}

PAYMENT_TRANSITIONS: dict[str, set[str]] = {
    "initiated": {"authorized", "succeeded", "failed"},
    "authorized": {"succeeded", "failed"},
    "succeeded": {"refunded"},
    "failed": set(),
    "refunded": set(),
}


def validate_order_transition(current_status: str, next_status: str) -> None:
    if current_status == next_status:
        return
    allowed = ORDER_TRANSITIONS.get(current_status, set())
    if next_status not in allowed:
        raise InvalidStateTransitionError(
            f"Cannot transition order from '{current_status}' to '{next_status}'."
        )


def validate_payment_transition(current_status: str, next_status: str) -> None:
    if current_status == next_status:
        return
    allowed = PAYMENT_TRANSITIONS.get(current_status, set())
    if next_status not in allowed:
        raise InvalidStateTransitionError(
            f"Cannot transition payment from '{current_status}' to '{next_status}'."
        )
