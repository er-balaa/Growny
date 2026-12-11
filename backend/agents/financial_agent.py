"""
Financial Agent
- Groq (llama-3.3-70b) parses the user's text into a structured transaction
  (type, amount, currency, category, description, date).
- Gemini (text-embedding-004) generates a 768-dim vector of the description
  for semantic search over transactions.
- Both are saved together to Supabase `transactions`.
- After every EXPENSE save, checks balance and fires a negative-balance alert
  if net balance has gone below zero.
"""
import json
import threading
from datetime import datetime
from config import groq_client, supabase, GROQ_MODEL
from agents.embeddings import get_embedding


# ── Balance helpers ────────────────────────────────────────────────────────────

def _get_balance(user_id: str) -> tuple:
    """Return (total_income, total_expense, net_balance) for the user."""
    if not supabase:
        return 0, 0, 0
    try:
        result = (
            supabase.table("transactions")
            .select("type,amount")
            .eq("user_id", user_id)
            .execute()
        )
        txns    = result.data or []
        income  = sum(t["amount"] for t in txns if t.get("type") == "INCOME")
        expense = sum(t["amount"] for t in txns if t.get("type") == "EXPENSE")
        return round(income, 2), round(expense, 2), round(income - expense, 2)
    except Exception as e:
        print(f"[FinanceAgent] Balance error: {e}")
        return 0, 0, 0


def _send_negative_balance_alert(user_email, user_name, income, expense, balance, currency):
    """Fire-and-forget email alert when balance turns negative."""
    def _send():
        try:
            from services.email_service import send_important_alert
            send_important_alert(
                to_email=user_email,
                user_name=user_name,
                alert_type="NEGATIVE_BALANCE",
                details={
                    "message": (
                        f"Your expenses ({currency} {expense:,.2f}) now exceed "
                        f"your income ({currency} {income:,.2f}). Balance is negative!"
                    ),
                    "data_points": [
                        f"Total Income : {currency} {income:,.2f}",
                        f"Total Expense: {currency} {expense:,.2f}",
                        f"Net Balance  : {currency} {balance:,.2f}  ⚠️ NEGATIVE",
                        "Tip: Review your largest expense categories and cut discretionary spend.",
                    ],
                },
            )
            print(f"[FinanceAgent] Negative balance alert sent to {user_email}")
        except Exception as e:
            print(f"[FinanceAgent] Alert email failed: {e}")

    threading.Thread(target=_send, daemon=True).start()


# ── Groq: parse transaction ────────────────────────────────────────────────────

def analyze_transaction(text: str) -> dict | None:
    """
    Use Groq to extract transaction fields from natural-language text.
    Returns None if Groq is unavailable.
    Returns {"is_transaction": false} if text is not a transaction.
    """
    if not groq_client:
        print("[FinanceAgent] Groq not available")
        return None

    today = datetime.now().strftime("%Y-%m-%d")
    prompt = f"""Today is {today}.

Extract financial transaction details from the user's message.
Return a JSON object with EXACTLY these fields:
- "is_transaction" : true or false
- "type"           : "INCOME" or "EXPENSE"
- "amount"         : numeric value only (e.g. 50.0)
- "currency"       : ISO code, default "INR" if not mentioned
- "category"       : one of: Food, Transport, Groceries, Salary, Rent,
                     Entertainment, Health, Shopping, Utilities, Petrol,
                     Education, Travel, Investment, Other
- "description"    : short, clean description of what this was for (max 10 words)
- "date"           : "YYYY-MM-DD" if mentioned, otherwise today ({today})
- "tags"           : array of 1–3 short labels (e.g. ["transport", "daily"])

If the message is NOT a financial transaction, return {{"is_transaction": false}}.
Return ONLY the JSON — no explanation.

User message: "{text}"
"""
    try:
        response = groq_client.chat.completions.create(
            model=GROQ_MODEL,
            messages=[{"role": "user", "content": prompt}],
            response_format={"type": "json_object"},
            temperature=0.1,
        )
        data = json.loads(response.choices[0].message.content)

        if not data.get("is_transaction", True):
            return {"is_transaction": False}

        # Sanitise
        if data.get("type") not in ("INCOME", "EXPENSE"):
            data["type"] = "EXPENSE"
        if not isinstance(data.get("tags"), list):
            data["tags"] = []

        print(
            f"[FinanceAgent] Parsed → {data['type']} | "
            f"{data.get('currency','INR')} {data.get('amount')} | "
            f"{data.get('category')} | {data.get('description')}"
        )
        return data

    except Exception as e:
        print(f"[FinanceAgent] Groq error: {e}")
        return None


# ── Main entry point ───────────────────────────────────────────────────────────

def process_finance_message(
    text: str,
    user_id: str,
    user_email: str = "",
    user_name: str = "",
) -> str:
    """
    Full pipeline:
      1. Groq  → parse transaction from natural language
      2. Gemini → embed the description for semantic search
      3. Supabase → save with embedding
      4. Balance check → alert if negative
    Returns a human-readable confirmation string.
    """
    # Step 1 — AI parsing
    data = analyze_transaction(text)

    if data is None:
        return "AI service unavailable. Could not parse transaction."
    if data.get("is_transaction") is False or "amount" not in data:
        return (
            "I couldn't quite understand the transaction details. "
            "Could you specify the amount and what it was for?"
        )

    # Step 2 — Persist to Supabase immediately (embedding backfilled in background)
    description = data.get("description", text)
    if not supabase:
        return "Database connection error. Could not save transaction."

    try:
        currency = data.get("currency", "INR")
        payload = {
            "user_id":     user_id,
            "type":        data.get("type", "EXPENSE"),
            "amount":      float(data.get("amount", 0)),
            "currency":    currency,
            "category":    data.get("category", "Other"),
            "description": description,
            "raw_text":    text,
            "source":      "chat",
            "date":        data.get("date", datetime.now().strftime("%Y-%m-%d")),
            "tags":        data.get("tags", []),
            "embedding":   None,
        }

        result = supabase.table("transactions").insert(payload).execute()

        if not result.data:
            return "Failed to log transaction."

        saved    = result.data[0]
        amount   = saved["amount"]
        type_str = "Income" if saved["type"] == "INCOME" else "Expense"
        reply    = (
            f"• **Logged {type_str}:** {currency} {amount:.2f} — "
            f"{saved['description']} (**{saved['category']}**)"
        )

        # Step 3 — Backfill embedding + check negative balance in background
        saved_id = saved["id"]

        def _post_save():
            try:
                emb = get_embedding(description)
                if emb:
                    supabase.table("transactions").update({"embedding": emb}).eq("id", saved_id).eq("user_id", user_id).execute()
            except Exception as e:
                print(f"[FinanceAgent] Background embedding error: {e}")

            if user_email:
                income, expense, balance = _get_balance(user_id)
                if balance < 0:
                    _send_negative_balance_alert(
                        user_email, user_name, income, expense, balance, currency
                    )

        threading.Thread(target=_post_save, daemon=True).start()

        return reply

    except Exception as e:
        print(f"[FinanceAgent] DB error: {e}")
        return f"Error saving transaction: {str(e)}"
