import json
import os
from pathlib import Path
from dotenv import load_dotenv
from openai import OpenAI
import psycopg
from pgvector.psycopg import register_vector

load_dotenv()

client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "text-embedding-3-small")


def get_db_connection():
    conn = psycopg.connect(
        host=os.getenv("POSTGRES_HOST", "localhost"),
        port=int(os.getenv("POSTGRES_PORT", "5432")),
        dbname=os.getenv("POSTGRES_DB", "dz_gov_rag"),
        user=os.getenv("POSTGRES_USER", "raguser"),
        password=os.getenv("POSTGRES_PASSWORD", "ragpassword"),
    )
    register_vector(conn)
    return conn


def embed_texts(texts: list[str]) -> list[list[float]]:
    response = client.embeddings.create(
        model=EMBEDDING_MODEL,
        input=texts,
    )
    return [item.embedding for item in response.data]


def load_joradp_chunks(chunks_file: Path, batch_size: int = 64) -> None:
    chunks = json.loads(chunks_file.read_text(encoding="utf-8"))
    if not chunks:
        print("No chunks found to load.")
        return

    upsert_sql = """
        INSERT INTO joradp_chunks (
            doc_id,
            source_file,
            chunk_index,
            issue_date,
            section,
            ministry,
            article_ref,
            content,
            embedding
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (doc_id, chunk_index)
        DO UPDATE SET
            source_file = EXCLUDED.source_file,
            issue_date = EXCLUDED.issue_date,
            section = EXCLUDED.section,
            ministry = EXCLUDED.ministry,
            article_ref = EXCLUDED.article_ref,
            content = EXCLUDED.content,
            embedding = EXCLUDED.embedding;
    """

    with get_db_connection() as conn:
        with conn.cursor() as cur:
            for start in range(0, len(chunks), batch_size):
                batch = chunks[start : start + batch_size]
                vectors = embed_texts([row["content"] for row in batch])

                rows = [
                    (
                        row.get("doc_id"),
                        row.get("source_file"),
                        row.get("chunk_index"),
                        row.get("issue_date"),
                        row.get("section"),
                        row.get("ministry"),
                        row.get("article_ref"),
                        row.get("content"),
                        vec,
                    )
                    for row, vec in zip(batch, vectors)
                ]
                cur.executemany(upsert_sql, rows)
        conn.commit()

    print(f"Upserted {len(chunks)} chunks into PostgreSQL.")


if __name__ == "__main__":
    load_joradp_chunks(Path("data/processed/joradp_chunks.json"))