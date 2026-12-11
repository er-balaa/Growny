"""
Shared embedding utility — generates 768-dim vectors using Gemini text-embedding-004.
Used by both task_agent and financial_agent before saving to Supabase.
"""
import os
from typing import Optional, List

_genai_client = None


def _get_genai_client():
    global _genai_client
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        return None
    if _genai_client is None:
        from google import genai
        _genai_client = genai.Client(api_key=api_key)
    return _genai_client


def get_embedding(text: str) -> Optional[List[float]]:
    """
    Generate a 768-dimensional vector for the given text using Gemini.
    Returns None silently if the API key is missing or the call fails
    — the calling code must handle a None embedding (Supabase column is nullable).
    """
    if not text or not text.strip():
        return None
    client = _get_genai_client()
    if client is None:
        return None
    try:
        res = client.models.embed_content(
            model="text-embedding-004",
            contents=text.strip(),
        )
        return res.embeddings[0].values
    except Exception as e:
        print(f"[Embedding] Error: {e}")
        return None
