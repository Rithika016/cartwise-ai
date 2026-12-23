import re
import time
from typing import Any, TypedDict, cast

from sqlalchemy.orm import Session

from app.agent.tools import (
    CompareToolArgs,
    InventoryToolArgs,
    OrderToolArgs,
    ProductSearchToolArgs,
    RagToolArgs,
    tool_ask_support_rag,
    tool_check_inventory,
    tool_check_return_eligibility,
    tool_compare_products,
    tool_get_order_status,
    tool_search_products,
)
from app.core.security import sanitize_untrusted_text
from app.core.telemetry import AGENT_RUNS
from app.models.conversation import AgentTaskRun, Conversation, Message
from app.models.user import User
from app.schemas.agent import ChatResponse, ToolTraceOut
from app.schemas.rag import CitationOut
from app.services.gemini_client import GeminiClient

_ORDER_RE = re.compile(r"\b(CW-ORD-\d+)\b", re.IGNORECASE)
_ASIN_RE = re.compile(r"\b(B0[A-Z0-9]{6,12})\b", re.IGNORECASE)
_PRICE_RE = re.compile(r"(?:under|below|max|less than|<=|₹|rs\.?)\s*₹?\s*(\d[\d,]{2,7})", re.IGNORECASE)
_RAM_RE = re.compile(r"\b(\d{1,3})\s*GB\s*RAM\b", re.IGNORECASE)
_BATTERY_RE = re.compile(r"\b(\d{1,2}(?:\.\d)?)\s*(?:hours?|hrs?)\b", re.IGNORECASE)


class AgentState(TypedDict, total=False):
    user_message: str
    blocked_injection: bool
    intent: str
    constraints: dict[str, Any]
    tool_traces: list[dict[str, Any]]
    tool_outputs: dict[str, Any]
    citations: list[dict[str, Any]]
    answer: str
    provider_mode: str
    input_tokens: int
    output_tokens: int
    estimated_cost_usd: float


def _has_prompt_injection(text: str) -> bool:
    sanitized = sanitize_untrusted_text(text)
    return "[FILTERED_DIRECTIVE]" in sanitized


def extract_constraints_from_text(text: str) -> dict[str, Any]:
    lower = text.lower()
    constraints: dict[str, Any] = {}

    if m := _ORDER_RE.search(text):
        constraints["order_number"] = m.group(1).upper()

    asins = _ASIN_RE.findall(text)
    if asins:
        constraints["asins"] = [a.upper() for a in dict.fromkeys(asins)]

    if m := _PRICE_RE.search(text):
        constraints["max_price_inr"] = float(m.group(1).replace(",", ""))

    if m := _RAM_RE.search(text):
        constraints["min_ram_gb"] = int(m.group(1))

    if m := _BATTERY_RE.search(text):
        constraints["min_battery_hours"] = float(m.group(1))
    elif "good battery" in lower or "long battery" in lower:
        constraints["min_battery_hours"] = 8.0

    for cat, kws in [
        ("Laptops", ("laptop", "notebook", "ultrabook", "macbook")),
        ("Headphones", ("headphone", "anc", "earphone")),
        ("Smartphones", ("phone", "smartphone", "5g")),
        ("Monitors", ("monitor", "display")),
        ("Tablets", ("tablet", "ipad")),
    ]:
        if any(k in lower for k in kws):
            constraints["category"] = cat
            break

    for brand in ("Lenovo", "HP", "Dell", "ASUS", "Acer", "Apple", "MSI", "Sony", "Samsung", "LG"):
        if re.search(rf"\b{brand.lower()}\b", lower):
            constraints["brand"] = brand
            break

    return constraints


def classify_intent_from_text(text: str, constraints: dict[str, Any]) -> str:
    lower = text.lower()
    if _has_prompt_injection(text):
        return "blocked_security"
    if "return" in lower or "refund" in lower:
        if "order_number" in constraints or "cw-ord" in lower:
            return "return_eligibility"
        return "policy_rag"
    if "order" in lower or "track" in lower or "shipment" in lower or "order_number" in constraints:
        return "order_status"
    if (
        ("stock" in lower or "available" in lower or "inventory" in lower)
        and constraints.get("asins")
    ):
        return "inventory_check"
    if "compare" in lower and len(constraints.get("asins", [])) >= 2:
        return "product_comparison"
    if (
        any(w in lower for w in ("warranty", "troubleshoot", "battery drain", "policy", "how do i", "shipping"))
        and not any(w in lower for w in ("under", "recommend", "find", "laptop with"))
    ):
        return "policy_rag"
    if any(w in lower for w in ("laptop", "headphone", "phone", "monitor", "tablet", "recommend", "find", "search", "under")):
        return "product_discovery"
    return "policy_rag"


def run_agent_turn(
    db: Session,
    user: User,
    message: str,
    conversation_id: int | None = None,
    llm_client: GeminiClient | None = None,
) -> ChatResponse:
    """Execute the 6-stage CartWise agent workflow (LangGraph-backed when available)."""
    t0 = time.perf_counter()
    llm = llm_client or GeminiClient()

    if conversation_id is not None:
        conv = db.get(Conversation, conversation_id)
        if conv is None or (conv.user_id != user.id and user.role != "admin"):
            conv = Conversation(user_id=user.id, title=message[:80])
            db.add(conv)
            db.flush()
    else:
        conv = Conversation(user_id=user.id, title=message[:80])
        db.add(conv)
        db.flush()

    db.add(Message(conversation_id=conv.id, role="user", content=message))
    db.flush()

    def node_classify(state: AgentState) -> AgentState:
        text = state["user_message"]
        constraints = extract_constraints_from_text(text)
        intent = classify_intent_from_text(text, constraints)
        return {
            **state,
            "blocked_injection": intent == "blocked_security",
            "constraints": constraints,
            "intent": intent,
            "tool_traces": [],
            "tool_outputs": {},
            "citations": [],
        }

    def node_execute_tools(state: AgentState) -> AgentState:
        if state.get("blocked_injection"):
            return state

        intent = state["intent"]
        constraints = state.get("constraints", {})
        traces: list[dict[str, Any]] = []
        outputs: dict[str, Any] = {}
        citations: list[dict[str, Any]] = []

        if intent == "product_discovery":
            args = ProductSearchToolArgs(
                query=state["user_message"],
                category=constraints.get("category"),
                brand=constraints.get("brand"),
                max_price_inr=constraints.get("max_price_inr"),
                min_ram_gb=constraints.get("min_ram_gb"),
                min_battery_hours=constraints.get("min_battery_hours"),
                limit=5,
            )
            res = tool_search_products(db, args)
            outputs["search"] = res
            traces.append(
                {
                    "tool_name": "search_products",
                    "arguments": args.model_dump(exclude_none=True),
                    "status": "ok",
                    "summary": f"Found {len(res['products'])} products after hard-constraint filtering ({res['total_candidates']} total candidates).",
                }
            )
            # Also check warranty if user asked a combined shopping + warranty question
            if "warranty" in state["user_message"].lower():
                rag_args = RagToolArgs(question=state["user_message"], category="warranty")
                rag_res = tool_ask_support_rag(db, rag_args)
                outputs["rag"] = rag_res
                citations.extend(rag_res.get("citations", []))
                traces.append(
                    {
                        "tool_name": "ask_support_rag",
                        "arguments": rag_args.model_dump(exclude_none=True),
                        "status": "ok",
                        "summary": f"Retrieved {len(rag_res.get('citations', []))} warranty citations.",
                    }
                )

        elif intent == "product_comparison":
            cmp_args = CompareToolArgs(
                asins=constraints["asins"][:5],
                max_price_inr=constraints.get("max_price_inr"),
                min_ram_gb=constraints.get("min_ram_gb"),
                min_battery_hours=constraints.get("min_battery_hours"),
            )
            res = tool_compare_products(db, cmp_args)
            outputs["compare"] = res
            traces.append(
                {
                    "tool_name": "compare_products",
                    "arguments": cmp_args.model_dump(exclude_none=True),
                    "status": "ok",
                    "summary": res["summary"],
                }
            )

        elif intent == "inventory_check":
            asin = constraints["asins"][0]
            inv_args = InventoryToolArgs(asin=asin)
            res = tool_check_inventory(db, inv_args)
            outputs["inventory"] = res
            traces.append(
                {
                    "tool_name": "check_inventory",
                    "arguments": inv_args.model_dump(),
                    "status": "ok" if res.get("found") else "not_found",
                    "summary": f"Stock for {asin}: {res.get('available_qty', 0)} units.",
                }
            )

        elif intent == "order_status":
            order_num = constraints.get("order_number", "")
            if order_num:
                ord_args = OrderToolArgs(order_number=order_num)
                res = tool_get_order_status(db, user, ord_args)
                outputs["order"] = res
                traces.append(
                    {
                        "tool_name": "get_order_status",
                        "arguments": ord_args.model_dump(),
                        "status": "ok" if res.get("found") else "error",
                        "summary": f"Order {order_num} status: {res.get('status', res.get('error'))}",
                    }
                )
            else:
                outputs["order"] = {"found": False, "error": "Please provide an order number such as CW-ORD-1001."}

        elif intent == "return_eligibility":
            order_num = constraints.get("order_number", "")
            if order_num:
                ret_args = OrderToolArgs(order_number=order_num)
                res = tool_check_return_eligibility(db, user, ret_args)
                outputs["return_eligibility"] = res
                traces.append(
                    {
                        "tool_name": "check_return_eligibility",
                        "arguments": ret_args.model_dump(),
                        "status": "ok" if res.get("found") else "error",
                        "summary": res.get("reason", "Checked return eligibility."),
                    }
                )
            else:
                outputs["return_eligibility"] = {
                    "found": False,
                    "eligible": False,
                    "reason": "Please provide your order number (e.g., CW-ORD-1001) to check return eligibility.",
                }

        else:  # policy_rag
            rag_args = RagToolArgs(question=state["user_message"])
            rag_res = tool_ask_support_rag(db, rag_args)
            outputs["rag"] = rag_res
            citations.extend(rag_res.get("citations", []))
            traces.append(
                {
                    "tool_name": "ask_support_rag",
                    "arguments": rag_args.model_dump(exclude_none=True),
                    "status": "refused" if rag_res.get("refused") else "ok",
                    "summary": f"RAG returned {len(rag_res.get('citations', []))} citations.",
                }
            )

        return {
            **state,
            "tool_traces": traces,
            "tool_outputs": outputs,
            "citations": citations,
        }

    def node_generate(state: AgentState) -> AgentState:
        if state.get("blocked_injection"):
            return {
                **state,
                "answer": (
                    "Request blocked by CartWise security guardrails: untrusted instruction-override "
                    "or database-execution patterns are not permitted."
                ),
                "provider_mode": "guardrail",
                "input_tokens": 0,
                "output_tokens": 0,
                "estimated_cost_usd": 0.0,
            }

        intent = state["intent"]
        outputs = state.get("tool_outputs", {})

        if intent == "product_discovery":
            products = outputs.get("search", {}).get("products", [])
            if not products:
                fallback = (
                    "No products in our catalog satisfied all of your hard constraints. "
                    "Try relaxing your maximum price, RAM, or battery requirement."
                )
            else:
                lines = [
                    f"Top verified matches ({len(products)} shown):"
                ]
                for idx, p in enumerate(products[:3], start=1):
                    price_val = p["live_price_inr"] or p["historical_price_inr"]
                    price_str = f"₹{price_val:,.0f} ({p['price_source']})" if price_val else "Price N/A"
                    specs = []
                    if p["ram_gb"]:
                        specs.append(f"{p['ram_gb']}GB RAM")
                    if p["storage_gb"]:
                        specs.append(f"{p['storage_gb']}GB SSD")
                    if p["battery_hours"]:
                        specs.append(f"{p['battery_hours']}h battery")
                    lines.append(
                        f"{idx}. {p['title']} [{p['asin']}] — {price_str} | "
                        f"{', '.join(specs) or 'Specs in catalog'} | Stock: {p['available_qty']}"
                    )
                if "rag" in outputs and not outputs["rag"].get("refused"):
                    lines.append("\nWarranty Note: " + outputs["rag"]["answer"])
                fallback = "\n".join(lines)

        elif intent == "product_comparison":
            fallback = outputs.get("compare", {}).get("summary", "Comparison complete.")

        elif intent == "inventory_check":
            inv = outputs.get("inventory", {})
            if not inv.get("found"):
                fallback = f"Product {inv.get('asin')} was not found in the catalog."
            else:
                price_val = inv.get("live_price_inr") or inv.get("historical_price_inr")
                price_str = f"₹{price_val:,.0f} ({inv.get('price_source')})" if price_val else "N/A"
                fallback = (
                    f"{inv['title']} ({inv['asin']}): "
                    f"{'In stock' if inv['in_stock'] else 'Out of stock'} "
                    f"({inv['available_qty']} units at {inv.get('warehouse_code') or 'N/A'}), "
                    f"Price: {price_str}."
                )

        elif intent == "order_status":
            ord_res = outputs.get("order", {})
            if not ord_res.get("found"):
                fallback = ord_res.get("error", "Order not found.")
            else:
                ev = ord_res.get("latest_event")
                ev_str = f" Latest update: {ev['status']} at {ev['location']} ({ev['description']})." if ev else ""
                fallback = (
                    f"Order {ord_res['order_number']} is currently {ord_res['status']} "
                    f"(Total: ₹{ord_res['total_inr']:,.0f}).{ev_str}"
                )

        elif intent == "return_eligibility":
            ret_res = outputs.get("return_eligibility", {})
            if ret_res.get("eligible"):
                fallback = (
                    f"Order {ret_res['order_number']} is eligible for return. "
                    f"{ret_res['reason']} Estimated refund: ₹{ret_res['estimated_refund_inr']:,.0f}."
                )
            else:
                fallback = f"Return not eligible: {ret_res.get('reason', 'Policy check failed.')}"

        else:
            fallback = outputs.get("rag", {}).get(
                "answer", "I could not find verified support documentation for that query."
            )

        gen = llm.generate_text(
            system_instruction=(
                "You are CartWise AI. Summarize the verified tool output accurately without changing any "
                "prices, stock quantities, order statuses, or return eligibility decisions."
            ),
            user_prompt=f"User query: {state['user_message']}\nVerified tool output:\n{fallback}",
            fallback_text=fallback,
            temperature=0.1,
        )

        return {
            **state,
            "answer": gen.text,
            "provider_mode": gen.provider_mode,
            "input_tokens": gen.input_tokens,
            "output_tokens": gen.output_tokens,
            "estimated_cost_usd": gen.estimated_cost_usd,
        }

    initial_state: AgentState = {"user_message": message}
    try:
        from langgraph.graph import END, START, StateGraph  # type: ignore[import-untyped]

        builder = StateGraph(AgentState)
        builder.add_node("classify", node_classify)
        builder.add_node("execute_tools", node_execute_tools)
        builder.add_node("generate", node_generate)
        builder.add_edge(START, "classify")
        builder.add_edge("classify", "execute_tools")
        builder.add_edge("execute_tools", "generate")
        builder.add_edge("generate", END)
        graph = builder.compile()
        final_state: AgentState = cast(AgentState, graph.invoke(initial_state))
    except ImportError:
        s1 = node_classify(initial_state)
        s2 = node_execute_tools(s1)
        final_state = node_generate(s2)

    elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
    intent = final_state.get("intent", "unknown")
    status_str = "blocked" if final_state.get("blocked_injection") else "completed"
    AGENT_RUNS.labels(intent=intent, status=status_str).inc()

    citations = [CitationOut.model_validate(c) for c in final_state.get("citations", [])]
    traces = [ToolTraceOut.model_validate(t) for t in final_state.get("tool_traces", [])]

    db.add(
        Message(
            conversation_id=conv.id,
            role="assistant",
            content=final_state["answer"],
            citations_json=[c.model_dump() for c in citations],
            tool_calls_json=[t.model_dump() for t in traces],
            metadata_json={"intent": intent, "provider_mode": final_state.get("provider_mode")},
        )
    )
    task_run = AgentTaskRun(
        conversation_id=conv.id,
        user_id=user.id,
        intent=intent,
        status=status_str,
        constraints_json=final_state.get("constraints", {}),
        tools_used_json=[t.tool_name for t in traces],
        latency_ms=elapsed_ms,
        token_usage_json={
            "input_tokens": final_state.get("input_tokens", 0),
            "output_tokens": final_state.get("output_tokens", 0),
        },
        estimated_cost_usd=final_state.get("estimated_cost_usd", 0.0),
    )
    db.add(task_run)
    db.commit()
    db.refresh(task_run)

    return ChatResponse(
        conversation_id=conv.id,
        intent=intent,
        answer=final_state["answer"],
        citations=citations,
        tool_calls=traces,
        extracted_constraints=final_state.get("constraints", {}),
        provider_mode=final_state.get("provider_mode", "local_fallback"),
        latency_ms=elapsed_ms,
        task_run_id=task_run.id,
    )
