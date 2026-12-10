import os
from dotenv import load_dotenv
from openai import OpenAI
from src.db.hybrid_search import hybrid_search

load_dotenv()

client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "text-embedding-3-small")


def search_joradp(
    query: str,
    ministry: str | None = None,
    section: str | None = None,
    issue_date: str | None = None,
    top_k: int = 5,
) -> list[dict]:
    query_vec = (
        client.embeddings.create(model=EMBEDDING_MODEL, input=[query])
        .data[0]
        .embedding
    )
    return hybrid_search(
        query_text=query,
        query_embedding=query_vec,
        top_k=top_k,
        ministry=ministry,
        section=section,
        issue_date=issue_date,
    )