"""
Task Agent
- Groq (llama-3.3-70b) classifies the text into TASK / REMINDER / NOTE,
  assigns priority (HIGH / MEDIUM / LOW), rewrites a clean summary, and
  extracts a due date if mentioned.
- Gemini (text-embedding-004) generates a 768-dim vector for semantic search.
- Both are saved together to Supabase `tasks`.
"""
import json
import threading
from datetime import datetime
from config import groq_client, supabase, GROQ_MODEL
from agents.embeddings import get_embedding


# ── Groq: classify & summarise ────────────────────────────────────────────────

def analyze_todo(text: str) -> dict:
    """
    Use Groq to classify the user's message and produce a structured task object.
    Falls back to a plain NOTE if Groq is unavailable.
    """
    fallback = {
        "category": "NOTE",
        "priority": "MEDIUM",
        "summary": text,
        "due_date": None,
        "tags": [],
    }

    if not groq_client:
        print("[TaskAgent] Groq not available — using fallback")
        return fallback

    today = datetime.now().strftime("%Y-%m-%d")
    prompt = f"""Today is {today}.

Analyze the user message and return a JSON object with these exact fields:
- "category"  : one of "TASK", "REMINDER", "NOTE"
    • TASK     — something actionable to do
    • REMINDER — ONLY if the user explicitly says "remind" or "reminder"
    • NOTE     — general information, ideas, or things to remember
- "priority"  : one of "HIGH", "MEDIUM", "LOW"
    • HIGH if urgent, deadline-driven, or important
    • LOW  if vague, optional, or no time pressure
- "summary"   : a clean, concise restatement in imperative tone (max 15 words)
- "due_date"  : "YYYY-MM-DD" if a date/time is mentioned, otherwise null
- "tags"      : array of 1–3 short topic labels (e.g. ["health", "finance"])

Return ONLY the JSON object — no explanation.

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

        # Validate and sanitise
        if data.get("category") not in ("TASK", "REMINDER", "NOTE"):
            data["category"] = "NOTE"
        if data.get("priority") not in ("HIGH", "MEDIUM", "LOW"):
            data["priority"] = "MEDIUM"
        if not data.get("summary"):
            data["summary"] = text
        if not isinstance(data.get("tags"), list):
            data["tags"] = []

        print(f"[TaskAgent] Classified → {data['category']} | {data['priority']} | {data['summary']}")
        return data

    except Exception as e:
        print(f"[TaskAgent] Groq error: {e}")
        return fallback


# ── Main entry point ───────────────────────────────────────────────────────────

def process_task_message(text: str, user_id: str) -> str:
    """
    Full pipeline:
      1. Groq  → categorize + summarize
      2. Gemini → embed the summary
      3. Supabase → save task with embedding
    Returns a human-readable confirmation string.
    """
    # Step 1 — AI classification
    data = analyze_todo(text)
    summary = data.get("summary", text)

    # Step 2 — Persist to Supabase immediately (embedding backfilled in background)
    if not supabase:
        return "Database connection error. Could not save task."

    try:
        payload = {
            "user_id":   user_id,
            "content":   summary,
            "raw_text":  text,
            "category":  data.get("category", "NOTE"),
            "priority":  data.get("priority", "MEDIUM"),
            "due_date":  data.get("due_date"),
            "embedding": None,
        }

        result = supabase.table("tasks").insert(payload).execute()

        if result.data:
            saved = result.data[0]
            saved_id = saved["id"]

            def _backfill_embedding():
                try:
                    emb = get_embedding(summary)
                    if emb:
                        supabase.table("tasks").update({"embedding": emb}).eq("id", saved_id).eq("user_id", user_id).execute()
                except Exception as e:
                    print(f"[TaskAgent] Background embedding error: {e}")

            threading.Thread(target=_backfill_embedding, daemon=True).start()

            cat   = saved["category"].capitalize()
            pri   = saved["priority"]
            due   = f" • Due: {saved['due_date']}" if saved.get("due_date") else ""
            return f"• **Saved {cat}** [**{pri}**]{due}: {summary}"

        return "Failed to save task."

    except Exception as e:
        print(f"[TaskAgent] DB error: {e}")
        return f"Error saving task: {str(e)}"
