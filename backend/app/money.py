"""Rupee formatting the way Indian businesses read it: Rs 1,78,000."""

from decimal import Decimal


def inr(amount) -> str:
    n = Decimal(str(amount)).quantize(Decimal("1"))
    sign, digits = ("-" if n < 0 else ""), str(abs(int(n)))
    if len(digits) > 3:
        head, tail = digits[:-3], digits[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        digits = ",".join(groups + [tail])
    return f"Rs {sign}{digits}"
