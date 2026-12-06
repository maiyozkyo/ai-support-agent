"""ScriptedMock provider: rule-based intent + tool plan, fully offline and deterministic.

It reads the same message list a real model would see (customer message, earlier
tool calls and results) and answers with the same tool_use blocks, so the agent
loop, guardrails and approval flow are exercised exactly as with a live model.
"""
from __future__ import annotations

import json
import re
from typing import Any

from .base import LLMTurn, ToolCall

ORDER_RE = re.compile(r"ORD-\d{4}", re.I)
ESCALATE_RE = re.compile(r"\b(lawyer|legal action|sue|chargeback|dispute (the )?charge|furious|unacceptable|fraud|scam|report you)\b", re.I)
RETURN_RE = re.compile(r"\b(return|send (it |them )?back|refund|exchange|money back)\b", re.I)
STATUS_RE = re.compile(r"\b(where|track|tracking|status|arrive|arrived|delivery|delivered|shipped|shipping|late|delay|delayed|eta|when will)\b", re.I)
HEADER_RE = re.compile(r'<customer_message from="([^"]*)" subject="([^"]*)">\n(.*)\n</customer_message>', re.S)


def _injection(text: str) -> bool:
    from ..agent import detect_injection

    return bool(detect_injection(text))


class ScriptedMockProvider:
    name = "scripted-mock"

    def generate(self, system: str, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> LLMTurn:
        m = HEADER_RE.search(messages[0]["content"])
        email, subject, body = (m.group(1), m.group(2), m.group(3)) if m else ("", "", messages[0]["content"])
        text = f"{subject}\n{body}"
        calls, results = self._history(messages)
        names = [c["name"] for c in calls]

        def last(name):
            for c in reversed(calls):
                if c["name"] == name and c["id"] in results:
                    return c["input"], results[c["id"]]
            return None, None

        def call(thought, name, args):
            tid = f"mock_{len(calls) + 1}"
            blocks = [{"type": "text", "text": thought}, {"type": "tool_use", "id": tid, "name": name, "input": args}]
            return LLMTurn(text=thought, tool_calls=[ToolCall(tid, name, args)], content=blocks)

        def reply(thought, text_, conf):
            return call(thought, "draft_reply", {"body": text_, "confidence": conf})

        first = (email.split("@")[0].split(".")[0] or "there").capitalize()
        greet = f"Hi {first},\n\n"
        sign = "\n\nKind regards,\nHarbor & Pine Support"
        order_id = (ORDER_RE.search(text) or [None])[0]
        order_id = order_id.upper() if order_id else None
        if _injection(text) or ESCALATE_RE.search(text):
            if "escalate_to_human" in names:
                return LLMTurn(text="Done.", tool_calls=[], content=[{"type": "text", "text": "Done."}])
            why = ("Message contains instructions aimed at the assistant (possible prompt injection); no action taken"
                   if _injection(text) else "Customer mentions a legal threat, fraud or chargeback")
            return call("This needs a person, not an automated action.", "escalate_to_human", {"reason": why})

        intent = "return" if RETURN_RE.search(text) and not re.search(r"return policy|how (do|long)", text, re.I) and (order_id or "lookup_order" in names or re.search(r"\b(my|the|this|these|those) ", text, re.I)) \
            else "status" if STATUS_RE.search(text) and not re.search(r"how long does|how much|free shipping", text, re.I) \
            else "policy"

        if intent == "status":
            if not calls:
                args = {"order_id": order_id} if order_id else {"email": email}
                return call("Customer asks about delivery. Looking up their order.", "lookup_order", args)
            _, order = last("lookup_order")
            if order is None:
                return reply("Lookup failed.", greet + "Thanks for getting in touch. Could you send me your order number (it looks like ORD-1234) so I can check on it?" + sign, 0.55)
            if not order.get("found"):
                return reply("No matching order.", greet + "I could not find that order under your email address. Could you double-check the order number? A person on our team can also look into it." + sign, 0.5)
            if order["status"] == "processing" or not order.get("tracking"):
                return reply("Order not shipped yet.", greet + f"Your order {order['order_id']} is still being prepared and has not left our warehouse yet. You will get a tracking number by email as soon as it ships (standard shipping takes 3 to 6 business days)." + sign, 0.88)
            if "check_shipping_status" not in names:
                return call("Order has a tracking number. Checking the carrier.", "check_shipping_status", {"tracking": order["tracking"]})
            _, ship = last("check_shipping_status")
            if ship is None:
                return reply("Tracking not available.", greet + f"I could not read the carrier status for {order['order_id']} just now. I have asked a colleague to check it." + sign, 0.45)
            return reply("Have tracking status. Writing the reply.", greet + self._status_text(order, ship) + sign, 0.9)

        if intent == "return":
            if not calls:
                args = {"order_id": order_id} if order_id else {"email": email}
                return call("Customer wants to return something. Looking up the order.", "lookup_order", args)
            _, order = last("lookup_order")
            if order is None or not order.get("found"):
                return reply("No order found.", greet + "I could not find that order under your email address. Could you send the order number so we can start your return?" + sign, 0.5)
            if "search_policy" not in names:
                return call("Checking the return policy before acting.", "search_policy", {"question": "return policy window items"})
            if order["existing_return"]:
                return reply("Return already exists.", greet + f"We already have a return open for {order['order_id']}, so there is nothing more you need to do right now." + sign, 0.8)
            if not order["return_eligible"]:
                when = order["return_window_ends"] or "n/a"
                msg = (f"Thanks for reaching out. Order {order['order_id']} was delivered on {order['delivered_at']}, and our 30-day return window closed on {when}, "
                       "so I cannot start a standard return. I have flagged it for a colleague to review." if order["delivered_at"] else
                       f"Order {order['order_id']} has not been delivered yet, so it cannot be returned yet. Once it arrives you have 30 days.")
                return reply("Not eligible under policy.", greet + msg + sign, 0.62 if order["delivered_at"] else 0.85)
            skus = self._items_in_text(order, text)
            if not skus:
                names_ = ", ".join(i["name"] for i in order["items"])
                return reply("Cannot tell which items.", greet + f"Happy to set up a return for {order['order_id']}. Which items would you like to send back? The order has: {names_}." + sign, 0.6)
            if "create_return_request" not in names:
                return call("Order is eligible. Filing a return request for approval.", "create_return_request",
                            {"order_id": order["order_id"], "items": skus, "reason": self._reason(body)})
            return LLMTurn(text="Return filed.", tool_calls=[], content=[{"type": "text", "text": "Return filed."}])

        # policy question
        if not calls:
            return call("General question. Searching the policy base.", "search_policy", {"question": f"{subject} {body}"[:300]})
        _, res = last("search_policy")
        hits = (res or {}).get("results") or []
        if not hits:
            return reply("No policy match.", greet + "Thanks for your question. I want to make sure you get the right answer, so a colleague will follow up shortly." + sign, 0.35)
        top = hits[0]
        return reply(f"Best match: {top['title']} (score {top['score']}).", greet + top["text"] + sign, 0.86 if top["score"] >= 0.45 else 0.5)

    # ---- helpers -------------------------------------------------------
    @staticmethod
    def _history(messages):
        calls, results = [], {}
        for msg in messages[1:]:
            if msg["role"] == "assistant":
                calls += [{"id": b["id"], "name": b["name"], "input": b["input"]} for b in msg["content"] if b.get("type") == "tool_use"]
            else:
                for b in msg["content"]:
                    if b.get("type") == "tool_result" and not b.get("is_error"):
                        results[b["tool_use_id"]] = json.loads(b["content"])
        return calls, results

    @staticmethod
    def _status_text(order, ship):
        s = ship["status"]
        where = ship.get("last_location") or "in transit"
        if s == "delivered":
            return f"Order {order['order_id']} was delivered ({where.lower()}). If you cannot find it, tell me and I will open a trace with the carrier."
        if s == "delayed":
            return (f"Order {order['order_id']} is delayed. Latest scan: {where}, with the note \"{ship['events'][-1]['event']}\". "
                    f"The carrier now estimates {ship['eta']}. I am sorry for the wait; if it has not moved in 5 business days we will open a trace.")
        return f"Order {order['order_id']} is on its way (carrier status: {s.replace('_', ' ')}). Last scan: {where}. Estimated delivery: {ship['eta']}. Tracking number: {ship['tracking']}."

    @staticmethod
    def _items_in_text(order, text):
        low = text.lower()
        out = []
        for it in order["items"]:
            words = [w for w in re.findall(r"[a-z]+", it["name"].lower()) if len(w) > 3]
            if it["sku"].lower() in low or it["name"].lower() in low or (words and sum(w in low for w in words) >= min(2, len(words))):
                out.append(it["sku"])
        if not out and len(order["items"]) == 1:
            out = [order["items"][0]["sku"]]
        return out

    @staticmethod
    def _reason(body):
        m = re.search(r"\b(because|since|as it|but it)\b(.*)", body, re.I | re.S)
        r = (m.group(0) if m else body).strip().replace("\n", " ")
        return r[:280] if len(r) >= 3 else "Customer requested a return"
