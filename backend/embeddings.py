import os
import google.generativeai as genai
from typing import List
import numpy as np

class GoogleEmbeddingService:
    def __init__(self):
        """Initialize Google AI embedding service with existing Gemini API key"""
        genai.configure(api_key=os.getenv("GEMINI_API_KEY"))
        self.model_name = "models/text-embedding-004"
    
    def generate_embedding(self, text: str) -> List[float]:
        """
        Generate embedding for a single text using Google AI
        Returns 768-dimensional vector
        """
        try:
            result = genai.embed_content(
                model=self.model_name,
                content=text,
                task_type="retrieval_document"
            )
            return result['embedding']
        except Exception as e:
            print(f"Error generating embedding: {e}")
            # Return zero vector as fallback
            return [0.0] * 768
    
    def generate_query_embedding(self, query: str) -> List[float]:
        """
        Generate embedding for search query
        Uses retrieval_query task type for better search performance
        """
        try:
            result = genai.embed_content(
                model=self.model_name,
                content=query,
                task_type="retrieval_query"
            )
            return result['embedding']
        except Exception as e:
            print(f"Error generating query embedding: {e}")
            return [0.0] * 768
    
    def cosine_similarity(self, vec1: List[float], vec2: List[float]) -> float:
        """Calculate cosine similarity between two vectors"""
        try:
            vec1_np = np.array(vec1)
            vec2_np = np.array(vec2)
            dot_product = np.dot(vec1_np, vec2_np)
            norm1 = np.linalg.norm(vec1_np)
            norm2 = np.linalg.norm(vec2_np)
            return dot_product / (norm1 * norm2) if norm1 > 0 and norm2 > 0 else 0
        except Exception as e:
            print(f"Error calculating cosine similarity: {e}")
            return 0

# Global instance
embedding_service = GoogleEmbeddingService()
