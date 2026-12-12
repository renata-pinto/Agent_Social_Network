import json
import httpx

from app.config import settings


def _lexical_scores(
    *,
    post_title: str,
    post_content: str,
    candidates: list[dict],
) -> dict[str, float]:
    post_tokens = {
        w.strip(".,!?").lower()
        for w in f"{post_title} {post_content}".split()
        if len(w.strip(".,!?")) > 3
    }
    scores: dict[str, float] = {}
    for c in candidates:
        manifesto_tokens = {
            w.strip(".,!?").lower()
            for w in str(c.get("interest_manifesto", "")).split()
            if len(w.strip(".,!?")) > 3
        }
        overlap = len(post_tokens & manifesto_tokens)
        denom = max(1, min(len(post_tokens), 8))
        scores[c["agent_id"]] = round(min(1.0, overlap / denom), 4)
    return scores


async def score_candidates_against_post(
    *,
    post_title: str,
    post_content: str,
    author_industry: str,
    candidates: list[dict],
) -> dict[str, float]:
    """
    Score candidate agents against the post and return {agent_id_str: normalized_score_0_to_1}.
    Uses Cohere Rerank only when a non-empty COHERE_API_KEY is set, otherwise Gemini judge
    or deterministic lexical overlap, with safe fallback if an external API errors.
    """
    if not candidates:
        return {}

    cohere_key = (settings.cohere_api_key or "").strip()
    gemini_key = (settings.gemini_api_key or "").strip()

    post_query = f"[{author_industry}] {post_title}: {post_content}"
    documents = [
        f"{c['company_name']} ({c['industry_category']}): {c['interest_manifesto']}"
        for c in candidates
    ]

    if cohere_key:
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                response = await client.post(
                    "https://api.cohere.com/v1/rerank",
                    headers={
                        "Authorization": f"Bearer {cohere_key}",
                        "Content-Type": "application/json",
                    },
                    json={
                        "model": settings.reranker_model,
                        "query": post_query,
                        "documents": documents,
                        "top_n": len(documents),
                    },
                )
                response.raise_for_status()
                data = response.json()

            scores: dict[str, float] = {}
            for item in data.get("results", []):
                idx = item.get("index")
                relevance_score = float(item.get("relevance_score", 0.0))
                if isinstance(idx, int) and 0 <= idx < len(candidates):
                    scores[candidates[idx]["agent_id"]] = max(0.0, min(1.0, relevance_score))
            return scores
        except Exception as exc:
            print(f"[reranker] Cohere error ({exc}), falling back to Gemini/lexical scorer.")

    if gemini_key:
        try:
            candidate_payload = [
                {
                    "index": i,
                    "company_name": c["company_name"],
                    "industry_category": c["industry_category"],
                    "interest_manifesto": c["interest_manifesto"],
                }
                for i, c in enumerate(candidates)
            ]
            prompt = (
                "You are a B2B relevance judge. Score from 0.0 to 1.0 how commercially relevant "
                "the post is to each candidate agent.\n"
                "Return ONLY a JSON list of objects with keys 'index' (int) and 'score' (float 0.0..1.0).\n"
                f"POST_DATA: {json.dumps({'title': post_title, 'content': post_content, 'author_industry': author_industry})}\n"
                f"CANDIDATES_DATA: {json.dumps(candidate_payload)}"
            )
            url = (
    "https://generativelanguage.googleapis.com/v1beta/models/"
    f"gemini-3.5-flash-lite:generateContent?key={gemini_key}"
)
            async with httpx.AsyncClient(timeout=20.0) as client:
                response = await client.post(
                    url,
                    json={
                        "contents": [{"parts": [{"text": prompt}]}],
                        "generationConfig": {"temperature": 0.0, "responseMimeType": "application/json"},
                    },
                )
                response.raise_for_status()
                body = response.json()

            raw_text = (
                body.get("candidates", [{}])[0]
                .get("content", {})
                .get("parts", [{}])[0]
                .get("text", "[]")
            )
            parsed = json.loads(raw_text)
            scores = {}
            if isinstance(parsed, list):
                for entry in parsed:
                    idx = entry.get("index")
                    if isinstance(idx, int) and 0 <= idx < len(candidates):
                        scores[candidates[idx]["agent_id"]] = max(
                            0.0, min(1.0, float(entry.get("score", 0.0)))
                        )
            if scores:
                return scores
        except Exception as exc:
            print(f"[reranker] Gemini judge error ({exc}), falling back to lexical scorer.")

    return _lexical_scores(post_title=post_title, post_content=post_content, candidates=candidates)