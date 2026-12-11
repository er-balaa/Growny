from fastapi import APIRouter, Depends, HTTPException
from typing import List
from auth import verify_google_token
from config import supabase
from models import TaskResponse, SearchRequest, SearchResult

router = APIRouter()


@router.get("/tasks", response_model=List[TaskResponse])
async def get_tasks(user_data: dict = Depends(verify_google_token)):
    if not supabase:
        raise HTTPException(status_code=500, detail="Database not available")
    try:
        result = (
            supabase.table("tasks")
            .select("id,content,raw_text,category,priority,due_date,created_at")
            .eq("user_id", user_data["uid"])
            .order("created_at", desc=True)
            .execute()
        )
        return [
            TaskResponse(
                id=int(item.get("id", 0)),
                content=str(item.get("content", "")),
                raw_text=item.get("raw_text"),
                category=item.get("category"),
                priority=item.get("priority"),
                due_date=item.get("due_date"),
                created_at=str(item.get("created_at", "")) if item.get("created_at") else None,
            )
            for item in result.data
        ]
    except Exception as e:
        print(f"Tasks error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/search", response_model=List[SearchResult])
async def search_tasks(req: SearchRequest, user_data: dict = Depends(verify_google_token)):
    """
    Semantic vector search over the user's tasks.
    Embeds the query with Gemini and runs cosine similarity via pgvector.
    Falls back to a plain keyword search if embeddings are unavailable.
    """
    if not supabase:
        raise HTTPException(status_code=500, detail="Database not available")

    # Try vector search first
    from agents.embeddings import get_embedding
    embedding = get_embedding(req.query)

    if embedding:
        try:
            result = supabase.rpc(
                "match_tasks",
                {
                    "query_embedding": embedding,
                    "match_threshold": 0.4,
                    "match_count": 10,
                    "filter_user_id": user_data["uid"],
                },
            ).execute()

            if result.data:
                return [
                    SearchResult(
                        id=int(r["id"]),
                        content=r["content"],
                        category=r.get("category"),
                        priority=r.get("priority"),
                        due_date=r.get("due_date"),
                        similarity=float(r.get("similarity", 0)),
                    )
                    for r in result.data
                ]
        except Exception as e:
            print(f"[Search] Vector search error: {e} — falling back to keyword search")

    # Fallback: keyword search using ilike
    try:
        result = (
            supabase.table("tasks")
            .select("id, content, category, priority, due_date")
            .eq("user_id", user_data["uid"])
            .ilike("content", f"%{req.query}%")
            .limit(10)
            .execute()
        )
        return [
            SearchResult(
                id=int(r["id"]),
                content=r["content"],
                category=r.get("category"),
                priority=r.get("priority"),
                due_date=r.get("due_date"),
                similarity=0.0,
            )
            for r in (result.data or [])
        ]
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.delete("/tasks/{task_id}")
async def delete_task(task_id: str, user_data: dict = Depends(verify_google_token)):
    if not supabase:
        raise HTTPException(status_code=500, detail="Database not available")
    try:
        task_result = (
            supabase.table("tasks")
            .select("*")
            .eq("id", task_id)
            .eq("user_id", user_data["uid"])
            .execute()
        )
        result = (
            supabase.table("tasks")
            .delete()
            .eq("id", task_id)
            .eq("user_id", user_data["uid"])
            .execute()
        )
        if not result.data:
            raise HTTPException(status_code=404, detail="Task not found")

        # Send task completion email in background
        if task_result and task_result.data:
            task_content = task_result.data[0].get("content", "A task")
            user_email   = user_data.get("email")
            user_name    = user_data.get("name") or "User"
            if user_email:
                import threading
                from services.email_service import send_task_completion_email
                def _send():
                    try:
                        send_task_completion_email(
                            user_email, user_name.split(" ")[0], task_content
                        )
                    except Exception as e:
                        print(f"Completion email failed: {e}")
                threading.Thread(target=_send, daemon=True).start()

        return {"success": True, "message": "Task deleted successfully"}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
