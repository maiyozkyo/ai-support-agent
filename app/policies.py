"""Small policy knowledge base for the fictional store, with keyword search."""
from __future__ import annotations

import re

STORE = "Harbor & Pine"

POLICIES = [
    {"id": "returns", "title": "Return policy",
     "text": "Items can be returned within 30 days of delivery if unused and in their original packaging. Start a return by telling us the order number and which items you are sending back. Gift cards and personalised items cannot be returned."},
    {"id": "damaged", "title": "Damaged or defective items",
     "text": "If an item arrives damaged or defective, tell us within 30 days of delivery. We replace or refund it and do not charge for return shipping. A photo of the damage helps but is not required."},
    {"id": "refunds", "title": "Refunds",
     "text": "Refunds go back to the original payment method within 5 to 7 business days after we receive the returned items. Original shipping costs are refunded only for damaged or defective items."},
    {"id": "shipping", "title": "Shipping times and costs",
     "text": "Standard shipping takes 3 to 6 business days and express shipping takes 1 to 2 business days. Shipping is free on orders over $75. A tracking number is emailed once the order leaves our warehouse."},
    {"id": "delays", "title": "Delayed or lost parcels",
     "text": "If tracking has not moved for 5 business days, contact us and we open a trace with the carrier. A parcel that is not found after the trace is reshipped or refunded."},
    {"id": "regions", "title": "Where we ship",
     "text": "We ship to addresses in the United States and Canada. Duties and import taxes for Canada are collected at checkout."},
]

_STOP = set("a an the is are was be to of in on for and or my i me we you your it its do does how what when can will with about from this that".split())


def tokens(text: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9]+", text.lower()) if t not in _STOP and len(t) > 1}


def _stem(t: str) -> str:
    return re.sub(r"(ing|ed|es|s)$", "", t) if len(t) > 4 else t


def search(question: str, limit: int = 2) -> list[dict]:
    q = {_stem(t) for t in tokens(question)}
    if not q:
        return []
    scored = []
    for p in POLICIES:
        title = {_stem(t) for t in tokens(p["title"])}
        body = {_stem(t) for t in tokens(p["text"])}
        score = (2 * len(q & title) + len(q & body)) / (len(q) + 1)
        if score > 0:
            scored.append({"id": p["id"], "title": p["title"], "text": p["text"], "score": round(min(score, 1.0), 2)})
    scored.sort(key=lambda r: r["score"], reverse=True)
    return scored[:limit]
