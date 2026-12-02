"""Pricing helpers for the extended benchmark."""


def subtotal_cents(price_cents: int, quantity: int) -> int:
    return price_cents * quantity


def apply_discount(subtotal: int, percent: int) -> int:
    return subtotal - subtotal * percent // 100
