"""Supplier provider interface and normalized part record."""
from __future__ import annotations

import re
from dataclasses import dataclass, field, asdict


@dataclass
class PriceBreak:
    qty: int
    price: float
    currency: str = "USD"


@dataclass
class SupplierPart:
    provider: str
    pn: str                      # supplier part number
    mpn: str
    manufacturer: str
    description: str = ""
    datasheet: str = ""
    image: str = ""
    url: str = ""
    stock: int | None = None
    price_breaks: list[PriceBreak] = field(default_factory=list)
    lifecycle: str = ""
    package: str = ""
    category: str = ""
    params: dict[str, str] = field(default_factory=dict)
    rohs: str = ""
    moq: int | None = None
    extra: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)

    def price_at(self, qty: int) -> float | None:
        best = None
        for b in sorted(self.price_breaks, key=lambda b: b.qty):
            if b.qty <= qty:
                best = b.price
        if best is None and self.price_breaks:
            best = sorted(self.price_breaks, key=lambda b: b.qty)[0].price
        return best


class ProviderError(RuntimeError):
    pass


class Provider:
    name = "base"

    def available(self) -> bool:
        return True

    def search(self, q: str, limit: int = 10) -> list[SupplierPart]:
        raise NotImplementedError

    def get(self, pn: str) -> SupplierPart | None:
        raise NotImplementedError


def money(s) -> float:
    if isinstance(s, (int, float)):
        return float(s)
    m = re.search(r"[\d.,]+", str(s) or "")
    if not m:
        return 0.0
    v = m.group(0)
    if "," in v and "." in v:
        v = v.replace(",", "")
    elif "," in v:
        v = v.replace(",", ".")
    try:
        return float(v)
    except ValueError:
        return 0.0
