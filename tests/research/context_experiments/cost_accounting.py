"""Pure, provider-neutral token price scenarios. No billing rules or prices assumed."""
from dataclasses import dataclass
from decimal import Decimal


def tokens(value, *, optional=False):
    if value is None and optional:
        return None
    if type(value) is not int or value < 0:
        raise ValueError("Token counts must be nonnegative integers or explicitly unknown")
    return value


def number(value):
    if isinstance(value, bool):
        raise ValueError("Invalid decimal")
    result = Decimal(str(value))
    if not result.is_finite() or result < 0:
        raise ValueError("Price must be finite and nonnegative")
    return result


@dataclass(frozen=True)
class Pricing:
    label: str
    currency: str
    per_tokens: int
    input_price: Decimal
    output_price: Decimal
    cached_input_price: Decimal | None = None

    @classmethod
    def from_config(cls, config):
        if not config.get("label") or not config.get("currency") or tokens(config["per_tokens"]) == 0:
            raise ValueError("Explicit price label, currency and positive token unit required")
        return cls(config["label"], config["currency"], config["per_tokens"],
                   number(config["input_price"]), number(config["output_price"]),
                   None if config.get("cached_input_price") is None else number(config["cached_input_price"]))


def quote(pricing, *, input_tokens, output_tokens, cached_input_tokens=0):
    """Input includes cached tokens. Unknown components never become zero usage.

    Linear, token-only hypothetical pricing. Excludes minimum fees, compute time,
    storage, cache writes and provider-specific rounding. Reservations are not input.
    """
    inp = tokens(input_tokens, optional=True)
    out = tokens(output_tokens, optional=True)
    cached = tokens(cached_input_tokens, optional=True)
    if cached is not None and inp is not None and cached > inp:
        raise ValueError("Cached input exceeds total input")
    input_cost = None
    if inp is not None and cached is not None:
        if cached == 0 or pricing.cached_input_price is not None:
            input_cost = ((inp - cached) * pricing.input_price
                          + cached * (pricing.cached_input_price or Decimal(0))) / pricing.per_tokens
    output_cost = None if out is None else out * pricing.output_price / pricing.per_tokens
    known = sum((c for c in (input_cost, output_cost) if c is not None), Decimal(0))
    complete = input_cost is not None and output_cost is not None
    return {"pricing": pricing.label, "currency": pricing.currency,
            "input_cost": None if input_cost is None else str(input_cost),
            "output_cost": None if output_cost is None else str(output_cost),
            "known_component_cost": str(known), "complete": complete,
            "total_cost": str(known) if complete else None}
