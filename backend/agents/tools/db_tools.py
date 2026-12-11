"""
DB Tools — Reusable Supabase read/write functions for agentic use.
"""
from datetime import datetime
from config import supabase


def save_transaction(user_id: str, type_: str, amount: float, currency: str,
                     category: str, description: str, date: str = None, raw_text: str = "") -> dict:
    """Save a financial transaction to Supabase."""
    if not supabase:
        return {"success": False, "error": "Database not configured"}
    try:
        payload = {
            "user_id": user_id,
            "type": type_.upper(),
            "amount": float(amount),
            "currency": currency or "INR",
            "category": category or "General",
            "description": description,
            "raw_text": raw_text,
            "source": "agent",
            "date": date or datetime.now().strftime('%Y-%m-%d')
        }
        result = supabase.table("transactions").insert(payload).execute()
        if result.data:
            return {"success": True, "record": result.data[0]}
        return {"success": False, "error": "Insert returned no data"}
    except Exception as e:
        return {"success": False, "error": str(e)}


def save_task(user_id: str, content: str, category: str, priority: str,
              due_date: str = None, raw_text: str = "", embedding=None) -> dict:
    """Save a task/reminder/note to Supabase."""
    if not supabase:
        return {"success": False, "error": "Database not configured"}
    try:
        payload = {
            "user_id": user_id,
            "content": content,
            "raw_text": raw_text,
            "category": category.upper() if category else "NOTE",
            "priority": priority.upper() if priority else "MEDIUM",
            "due_date": due_date,
            "embedding": embedding,
        }
        result = supabase.table("tasks").insert(payload).execute()
        if result.data:
            return {"success": True, "record": result.data[0]}
        return {"success": False, "error": "Insert returned no data"}
    except Exception as e:
        return {"success": False, "error": str(e)}


_TX_COLUMNS = "id,type,amount,currency,category,description,source,date,tags,created_at"
_TASK_COLUMNS = "id,content,raw_text,category,priority,due_date,created_at"


def get_recent_transactions(user_id: str, limit: int = 10) -> list:
    """Fetch the most recent transactions for a user."""
    if not supabase:
        return []
    try:
        result = (
            supabase.table("transactions")
            .select(_TX_COLUMNS)
            .eq("user_id", user_id)
            .order("created_at", desc=True)
            .limit(limit)
            .execute()
        )
        return result.data or []
    except Exception as e:
        print(f"[DB] get_recent_transactions error: {e}")
        return []


def get_tasks_due_today(user_id: str) -> list:
    """Fetch tasks with a due date of today."""
    if not supabase:
        return []
    try:
        today = datetime.now().strftime('%Y-%m-%d')
        result = (
            supabase.table("tasks")
            .select(_TASK_COLUMNS)
            .eq("user_id", user_id)
            .eq("due_date", today)
            .execute()
        )
        return result.data or []
    except Exception as e:
        print(f"[DB] get_tasks_due_today error: {e}")
        return []


def get_wealth_summary(user_id: str) -> dict:
    """Compute total income, total expense, and net balance from ALL transactions."""
    empty = {
        "total_income": 0,
        "total_expense": 0,
        "net_balance": 0,
        "today_expense": 0,
        "today_income": 0,
        "this_month_income": 0,
        "this_month_expense": 0,
        "currency": "INR",
        "transaction_count": 0,
        "category_breakdown": {},
        "income_by_category": {},
        "recent_transactions": [],
    }
    if not supabase:
        return empty
    try:
        result = (
            supabase.table("transactions")
            .select(_TX_COLUMNS)
            .eq("user_id", user_id)
            .order("date", desc=True)
            .execute()
        )
        txns = result.data or []
        now = datetime.now()
        today_str = now.strftime('%Y-%m-%d')
        month_prefix = now.strftime('%Y-%m')

        total_income = 0.0
        total_expense = 0.0
        today_expense = 0.0
        today_income = 0.0
        this_month_income = 0.0
        this_month_expense = 0.0
        category_breakdown = {}
        income_by_category = {}

        for t in txns:
            amt = float(t.get("amount") or 0)
            tx_type = t.get("type")
            tx_date = str(t.get("date") or "")
            cat = t.get("category") or "General"

            if tx_type == "INCOME":
                total_income += amt
                income_by_category[cat] = round(income_by_category.get(cat, 0.0) + amt, 2)
                if tx_date == today_str:
                    today_income += amt
                if tx_date.startswith(month_prefix):
                    this_month_income += amt
            elif tx_type == "EXPENSE":
                total_expense += amt
                category_breakdown[cat] = round(category_breakdown.get(cat, 0.0) + amt, 2)
                if tx_date == today_str:
                    today_expense += amt
                if tx_date.startswith(month_prefix):
                    this_month_expense += amt

        net_balance = total_income - total_expense
        return {
            "total_income": round(total_income, 2),
            "total_expense": round(total_expense, 2),
            "today_expense": round(today_expense, 2),
            "today_income": round(today_income, 2),
            "this_month_income": round(this_month_income, 2),
            "this_month_expense": round(this_month_expense, 2),
            "net_balance": round(net_balance, 2),
            "currency": txns[0].get("currency", "INR") if txns else "INR",
            "transaction_count": len(txns),
            "category_breakdown": category_breakdown,
            "income_by_category": income_by_category,
            "recent_transactions": txns[:10],
        }
    except Exception as e:
        print(f"[DB] get_wealth_summary error: {e}")
        return empty


def get_all_tasks(user_id: str, limit: int = 50) -> list:
    """Fetch all tasks/reminders/notes for a user."""
    if not supabase:
        return []
    try:
        result = (
            supabase.table("tasks")
            .select(_TASK_COLUMNS)
            .eq("user_id", user_id)
            .order("created_at", desc=True)
            .limit(limit)
            .execute()
        )
        return result.data or []
    except Exception as e:
        print(f"[DB] get_all_tasks error: {e}")
        return []

def get_tasks_entered_today(user_id: str) -> list:
    """Fetch tasks created today."""
    if not supabase:
        return []
    try:
        today_start = datetime.now().strftime('%Y-%m-%dT00:00:00')
        result = (
            supabase.table("tasks")
            .select(_TASK_COLUMNS)
            .eq("user_id", user_id)
            .gte("created_at", today_start)
            .execute()
        )
        return result.data or []
    except Exception as e:
        print(f"[DB] get_tasks_entered_today error: {e}")
        return []
