"""
Orchestrator
Receives every chat message and routes it to the right agent(s):
  LOG_FINANCE  → financial_agent  (parse + vectorize + save transaction)
  SAVE_TASK    → task_agent       (classify + vectorize + save task/note/reminder)
  QUERY        → Groq LLM with full wealth + productivity context from Supabase

Supports single or combined intents in one prompt (e.g. logging a transaction AND
a task, or logging data AND analyzing wealth/productivity in the same message).
Vector-powered semantic search runs for QUERY intent across both tasks and
transactions using a single shared embedding call.
"""
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from config import groq_client, GROQ_MODEL
from agents.financial_agent import process_finance_message
from agents.task_agent import process_task_message
from agents.embeddings import get_embedding
from agents.guardrail import check_and_classify, scrub_input_pii
from agents.rate_limiter import check_rate_limit
from agents.output_filter import filter_output
from agents.tools.web_tools import get_current_datetime
from agents.tools.db_tools import (
    get_wealth_summary,
    get_all_tasks,
)


# ── Semantic search (tasks + transactions, single embedding call) ───────────────

def _rpc_match(rpc_name: str, embedding: list, user_id: str, limit: int = 5) -> list:
    from config import supabase
    if not supabase or not embedding:
        return []
    try:
        result = supabase.rpc(
            rpc_name,
            {
                "query_embedding": embedding,
                "match_threshold": 0.45,
                "match_count": limit,
                "filter_user_id": user_id,
            },
        ).execute()
        return result.data or []
    except Exception as e:
        print(f"[Orchestrator] Semantic search ({rpc_name}) error: {e}")
        return []


def _semantic_task_search(query: str, user_id: str, limit: int = 5) -> list:
    """
    Embed the query and find the most semantically similar tasks in Supabase
    using the pgvector `match_tasks` RPC function.
    """
    embedding = get_embedding(query)
    return _rpc_match("match_tasks", embedding, user_id, limit)


def _semantic_search_all(query: str, user_id: str, limit: int = 5) -> tuple[list, list]:
    """
    Embed the query once and search both tasks and transactions concurrently.
    Returns (task_hits, transaction_hits).
    """
    embedding = get_embedding(query)
    if not embedding:
        return [], []
    with ThreadPoolExecutor(max_workers=2) as pool:
        task_fut = pool.submit(_rpc_match, "match_tasks", embedding, user_id, limit)
        tx_fut = pool.submit(_rpc_match, "match_transactions", embedding, user_id, limit)
        return task_fut.result(), tx_fut.result()


# ── User context builder ───────────────────────────────────────────────────────

def _build_user_context(user_id: str) -> str:
    """Fetch real wealth & productivity data from Supabase concurrently and format it."""
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            wealth_fut = pool.submit(get_wealth_summary, user_id)
            tasks_fut = pool.submit(get_all_tasks, user_id, 50)
            wealth = wealth_fut.result()
            all_tasks = tasks_fut.result()

        currency = wealth.get("currency", "INR")
        income = wealth.get("total_income", 0)
        expense = wealth.get("total_expense", 0)
        balance = wealth.get("net_balance", 0)
        today_expense = wealth.get("today_expense", 0)
        today_income = wealth.get("today_income", 0)
        month_income = wealth.get("this_month_income", 0)
        month_expense = wealth.get("this_month_expense", 0)
        tx_count = wealth.get("transaction_count", 0)
        breakdown = wealth.get("category_breakdown", {})
        income_breakdown = wealth.get("income_by_category", {})
        recent_txns = wealth.get("recent_transactions", [])

        savings_rate = ((income - expense) / income * 100) if income > 0 else 0.0

        lines = [
            f"💰 WEALTH & FINANCIAL SUMMARY ({currency}):",
            f"  • Total Income       : {currency} {income:,.2f}",
            f"  • Total Expense      : {currency} {expense:,.2f}",
            f"  • Net Balance        : {currency} {balance:,.2f}",
            f"  • Savings Rate       : {savings_rate:.1f}%",
            f"  • Today              : +{currency} {today_income:,.2f} income / -{currency} {today_expense:,.2f} expense",
            f"  • This Month         : +{currency} {month_income:,.2f} income / -{currency} {month_expense:,.2f} expense",
            f"  • Total Transactions : {tx_count}",
        ]
        if breakdown:
            lines.append("  • Expense Breakdown by Category:")
            for cat, amt in sorted(breakdown.items(), key=lambda x: -x[1])[:8]:
                pct = (amt / expense * 100) if expense > 0 else 0
                lines.append(f"      - {cat}: {currency} {amt:,.2f} ({pct:.1f}%)")
        if income_breakdown:
            lines.append("  • Income Breakdown by Category:")
            for cat, amt in sorted(income_breakdown.items(), key=lambda x: -x[1])[:5]:
                lines.append(f"      - {cat}: {currency} {amt:,.2f}")
        if recent_txns:
            lines.append("  • Recent Transactions (latest 10):")
            for t in recent_txns[:10]:
                sign = "+" if t.get("type") == "INCOME" else "-"
                lines.append(
                    f"      - {t.get('date','?')}: {sign}{currency} "
                    f"{float(t.get('amount', 0)):,.2f} [{t.get('category','Other')}] ({t.get('description','N/A')})"
                )

        today_str = datetime.now().strftime("%Y-%m-%d")
        pending = [t for t in all_tasks if not t.get("completed")]
        done = [t for t in all_tasks if t.get("completed")]
        tasks_only = [t for t in pending if t.get("category") == "TASK"]
        reminders = [t for t in pending if t.get("category") == "REMINDER"]
        notes = [t for t in pending if t.get("category") == "NOTE"]
        high_pri = [t for t in pending if t.get("priority") == "HIGH"]
        med_pri = [t for t in pending if t.get("priority") == "MEDIUM"]
        low_pri = [t for t in pending if t.get("priority") == "LOW"]
        overdue = [
            t for t in pending
            if t.get("due_date") and str(t["due_date"])[:10] < today_str
        ]
        due_today = [
            t for t in pending
            if t.get("due_date") and str(t["due_date"])[:10] == today_str
        ]

        lines += [
            f"\n📋 PRODUCTIVITY & TASK SUMMARY:",
            f"  • Total Items   : {len(all_tasks)} (Pending: {len(pending)}, Done: {len(done)})",
            f"  • By Type       : {len(tasks_only)} Tasks, {len(reminders)} Reminders, {len(notes)} Notes",
            f"  • By Priority   : {len(high_pri)} HIGH, {len(med_pri)} MEDIUM, {len(low_pri)} LOW",
            f"  • Overdue       : {len(overdue)}",
            f"  • Due Today     : {len(due_today)}",
        ]
        if overdue:
            lines.append("  • Overdue Items:")
            for t in overdue[:5]:
                lines.append(
                    f"      - [{t.get('priority','?')}] [{t.get('category','?')}] "
                    f"{t.get('content','')} (due: {t.get('due_date')})"
                )
        if due_today:
            lines.append("  • Due Today:")
            for t in due_today[:5]:
                lines.append(
                    f"      - [{t.get('priority','?')}] [{t.get('category','?')}] "
                    f"{t.get('content','')}"
                )
        if pending:
            lines.append("  • Active / Pending Items (latest 15):")
            for t in pending[:15]:
                due = f" (due: {t['due_date']})" if t.get("due_date") else ""
                lines.append(
                    f"      - [{t.get('priority','?')}] [{t.get('category','?')}] "
                    f"{t.get('content','')}{due}"
                )

        return "\n".join(lines)

    except Exception as e:
        print(f"[Orchestrator] Context build error: {e}")
        return "No personal data available yet."


# ── Groq answer with full context ─────────────────────────────────────────────

def _groq_answer_with_context(
    text: str,
    history: list,
    user_id: str,
    semantic_hits: list = None,
    semantic_tx_hits: list = None,
    user_context: str = None,
) -> str:
    """
    Answer the user's question or analysis request using:
    - Their full wealth + productivity context from Supabase
    - Semantically similar tasks and transactions found via vector search
    """
    if not groq_client:
        return "AI service unavailable."

    if user_context is None:
        user_context = _build_user_context(user_id)

    semantic_section = ""
    if semantic_hits:
        hits_str = "\n".join(
            f"  - [{h.get('category','?')}] [{h.get('priority','?')}] "
            f"{h.get('content','')} (similarity: {h.get('similarity',0):.2f})"
            for h in semantic_hits
        )
        semantic_section += f"\n\n🔍 SEMANTICALLY RELEVANT TASKS:\n{hits_str}"

    if semantic_tx_hits:
        tx_hits_str = "\n".join(
            f"  - {h.get('date','?')}: {h.get('type','?')} {float(h.get('amount',0)):,.2f} "
            f"[{h.get('category','?')}] {h.get('description','')} (similarity: {h.get('similarity',0):.2f})"
            for h in semantic_tx_hits
        )
        semantic_section += f"\n\n🔍 SEMANTICALLY RELEVANT TRANSACTIONS:\n{tx_hits_str}"

    system_prompt = (
        "You are Growny, a professional personal wealth, finance, and productivity assistant. "
        "You have FULL access to the user's real financial and productivity data shown below. "
        "Always analyze and use this real data to answer accurately and specifically. "
        "When asked to analyze wealth, finances, productivity, or both, compute exact numbers, "
        "highlight top spending categories, savings rate, overdue or high-priority tasks, and give "
        "clear, actionable insights grounded in the data below. "
        "Never say you don't have access to their data.\n\n"
        f"Today: {get_current_datetime()}\n\n"
        f"=== USER'S PERSONAL DATA ===\n{user_context}{semantic_section}\n"
        "=== END OF DATA ===\n\n"
        "Formatting & Tone Rules:\n"
        "- Maintain a strictly professional, clear, and concise tone.\n"
        "- Do NOT use any emojis or emoticons anywhere in your response.\n"
        "- Structure your response using **bold** headings/labels and clean bullet points (• or -)."
    )

    messages = [{"role": "system", "content": system_prompt}]
    for msg in (history or [])[-8:]:
        messages.append({
            "role": msg.get("role", "user"),
            "content": msg.get("content", ""),
        })
    messages.append({"role": "user", "content": text})

    try:
        response = groq_client.chat.completions.create(
            model=GROQ_MODEL,
            messages=messages,
            temperature=0.4,
            max_tokens=700,
        )
        return response.choices[0].message.content
    except Exception as e:
        print(f"[Orchestrator] Groq error: {e}")
        return f"I ran into an issue: {str(e)}"


# ── Intent classifier ─────────────────────────────────────────────────────────

def classify_intents(text: str, history: list) -> dict:
    """
    Classify message into one or more intents: LOG_FINANCE, SAVE_TASK, QUERY.
    Extracts focused sub-texts when multiple actions appear in one prompt.
    Falls back to {"intents": ["QUERY"]} if Groq is unavailable.
    """
    fallback = {"intents": ["QUERY"], "finance_text": "", "task_text": "", "query_text": text}
    if not groq_client:
        return fallback

    history_str = ""
    if history:
        history_str = "Recent context:\n" + "\n".join(
            f"{m.get('role', 'user')}: {m.get('content', '')}" for m in history[-6:]
        ) + "\n\n"

    prompt = (
        history_str
        + 'Analyze the user\'s message and identify ALL applicable intents:\n'
        '- "LOG_FINANCE": User is explicitly recording a new income or expense.\n'
        '  Examples: "spent 500 on groceries", "got salary 50000", "paid 200 for coffee"\n'
        '- "SAVE_TASK": User is explicitly creating a new task, reminder, or note.\n'
        '  Examples: "remind me to call doctor", "add task: buy milk", "note: project deadline friday"\n'
        '- "QUERY": Questions, greetings, wealth/productivity analysis, summaries, calculations, advice.\n'
        '  Examples: "how much do I have?", "analyze my wealth and productivity", "what are my tasks?", "hi"\n\n'
        'If the message contains BOTH a finance log and a task/reminder, include BOTH in "intents".\n'
        'If it logs data AND asks a question/analysis, include both the log intent and "QUERY".\n'
        'Questions and analysis requests ALWAYS include "QUERY" even if they mention money or tasks.\n\n'
        'Return JSON only:\n'
        '{\n'
        '  "intents": ["LOG_FINANCE" | "SAVE_TASK" | "QUERY"],\n'
        '  "finance_text": "exact finance part or empty string",\n'
        '  "task_text": "exact task/reminder/note part or empty string",\n'
        '  "query_text": "question/analysis part or empty string"\n'
        '}\n'
        f'Message: "{text}"'
    )

    try:
        response = groq_client.chat.completions.create(
            model=GROQ_MODEL,
            messages=[{"role": "user", "content": prompt}],
            response_format={"type": "json_object"},
            temperature=0.0,
        )
        data = json.loads(response.choices[0].message.content)
        raw_intents = data.get("intents") or [data.get("intent", "QUERY")]
        valid = [i for i in raw_intents if i in ("LOG_FINANCE", "SAVE_TASK", "QUERY")]
        if not valid:
            valid = ["QUERY"]
        # Deduplicate while preserving order
        intents = list(dict.fromkeys(valid))
        print(f"[Orchestrator] Intents: '{text[:60]}' → {intents}")
        return {
            "intents": intents,
            "finance_text": (data.get("finance_text") or "").strip(),
            "task_text": (data.get("task_text") or "").strip(),
            "query_text": (data.get("query_text") or "").strip(),
        }
    except Exception as e:
        print(f"[Orchestrator] Intent error: {e}")
        return fallback


def classify_intent(text: str, history: list) -> str:
    """Backward-compatible single-intent helper."""
    return classify_intents(text, history)["intents"][0]


# ── Main router ───────────────────────────────────────────────────────────────

_TRIVIAL_GREETINGS = {"hi", "hello", "hey", "thanks", "thank you", "ok", "okay", "bye"}


def route_message(
    text: str,
    user_id: str,
    history: list = None,
    user_email: str = "",
    user_name: str = "",
) -> dict:
    """
    Route the user's message through the full AI pipeline:
    1. Rate limit + PII scrub + combined Layer 1/2 guardrail & intent classification
    2. Dispatch to financial_agent and task_agent (in parallel when both apply)
    3. For QUERY: run semantic vector search + DB context loading in parallel, then Groq answer
    4. Output PII/length filter
    """
    # ── Rate limit: check before anything else ───────────────────────────────
    allowed, rejection = check_rate_limit(user_id)
    if not allowed:
        return {"reply": rejection, "action_type": "RATE_LIMITED", "data": None}

    # ── Input PII scrub: mask card/aadhaar numbers before LLM sees them ──────
    text = scrub_input_pii(text)

    # ── Guardrail + Intent: Layer 1 regex + single isolated Layer 2/Intent LLM ─
    allowed, rejection, classified = check_and_classify(text)
    if not allowed:
        return {"reply": rejection, "action_type": "BLOCKED", "data": None}

    intents = classified["intents"]

    replies = []
    did_finance = False
    did_task = False
    needs_query = "QUERY" in intents

    run_finance = "LOG_FINANCE" in intents
    run_task = "SAVE_TASK" in intents

    # ── Run finance & task agents in parallel if both apply ──────────────────
    if run_finance and run_task:
        fin_input = classified["finance_text"] or text
        task_input = classified["task_text"] or text
        with ThreadPoolExecutor(max_workers=2) as pool:
            fin_fut = pool.submit(
                process_finance_message,
                fin_input, user_id, user_email=user_email, user_name=user_name,
            )
            task_fut = pool.submit(process_task_message, task_input, user_id)
            fin_reply = fin_fut.result()
            task_reply = task_fut.result()

        if "couldn't quite understand" in fin_reply.lower() or "error" in fin_reply.lower():
            needs_query = True
        else:
            did_finance = True
            replies.append(fin_reply)

        if "error" in task_reply.lower():
            needs_query = True
        else:
            did_task = True
            replies.append(task_reply)

    elif run_finance:
        fin_input = classified["finance_text"] or text
        fin_reply = process_finance_message(
            fin_input, user_id, user_email=user_email, user_name=user_name
        )
        if "couldn't quite understand" in fin_reply.lower() or "error" in fin_reply.lower():
            needs_query = True
        else:
            did_finance = True
            replies.append(fin_reply)

    elif run_task:
        task_input = classified["task_text"] or text
        task_reply = process_task_message(task_input, user_id)
        if "error" in task_reply.lower():
            needs_query = True
        else:
            did_task = True
            replies.append(task_reply)

    # ── Query / Analysis: run semantic search + DB context in parallel ───────
    if needs_query or not replies:
        query_input = classified["query_text"] or text
        is_trivial = query_input.strip().lower().rstrip("!.?") in _TRIVIAL_GREETINGS

        pool = ThreadPoolExecutor(max_workers=2)
        try:
            ctx_fut = pool.submit(_build_user_context, user_id)
            search_fut = None if is_trivial else pool.submit(_semantic_search_all, query_input, user_id)
            user_context = ctx_fut.result()
            if search_fut is not None:
                try:
                    task_hits, tx_hits = search_fut.result(timeout=0.8)
                except Exception:
                    task_hits, tx_hits = [], []
            else:
                task_hits, tx_hits = [], []
        finally:
            pool.shutdown(wait=False)

        query_reply = _groq_answer_with_context(
            query_input, history, user_id,
            semantic_hits=task_hits,
            semantic_tx_hits=tx_hits,
            user_context=user_context,
        )
        replies.append(query_reply)

    if did_finance and did_task:
        action_type = "BOTH"
    elif did_finance:
        action_type = "FINANCE"
    elif did_task:
        action_type = "TASK"
    else:
        action_type = "GENERAL"

    combined_reply = "\n\n".join(replies)
    return {"reply": filter_output(combined_reply), "action_type": action_type, "data": None}
