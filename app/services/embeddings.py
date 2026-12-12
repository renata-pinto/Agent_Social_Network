import math
import httpx

from app.config import settings


def _normalize(vec: list[float]) -> list[float]:
    norm = math.sqrt(sum(x * x for x in vec))
    if norm == 0.0:
        return vec
    return [x / norm for x in vec]


async def generate_embedding(text: str) -> list[float]:
    """Generate a normalized 1536-dimensional embedding using Gemini gemini-embedding-001."""
    model = settings.gemini_embedding_model or "gemini-embedding-001"
    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{model}:embedContent?key={settings.gemini_api_key}"
    )
    payload = {
        "model": f"models/{model}",
        "content": {"parts": [{"text": text}]},
        "outputDimensionality": settings.embedding_dimensions,
    }
    async with httpx.AsyncClient(timeout=30.0) as client:
        response = await client.post(url, json=payload)
        if response.status_code >= 400:
            raise RuntimeError(f"Gemini embeddings error ({response.status_code}): {response.text}")
        data = response.json()

    values = data["embedding"]["values"]
    return _normalize(values)