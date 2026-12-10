import os
from dotenv import load_dotenv
import psycopg
from pgvector.psycopg import register_vector

load_dotenv()


def get_db_connection():
    conn = psycopg.connect(
        host=os.getenv("POSTGRES_HOST", "localhost"),
        port=int(os.getenv("POSTGRES_PORT", "5432")),
        dbname=os.getenv("POSTGRES_DB", "dz_gov_rag"),
        user=os.getenv("POSTGRES_USER", "raguser"),
        password=os.getenv("POSTGRES_PASSWORD", ""),
    )
    register_vector(conn)
    return conn


def hybrid_search(
    query_text: str,
    query_embedding: list[float],
    top_k: int = 5,
    rrf_k: int = 60,
    ministry: str | None = None,
    section: str | None = None,
    issue_date: str | None = None,
) -> list[dict]:
    filters = []
    params: list = []

    if ministry:
        filters.append("ministry ILIKE %s")
        params.append(f"%{ministry}%")
    if section:
        filters.append("section = %s")
        params.append(section)
    if issue_date:
        filters.append("issue_date = %s")
        params.append(issue_date)

    where_clause = f"WHERE {' AND '.join(filters)}" if filters else ""

    sql = f"""
    WITH filtered AS (
        SELECT
            id,
            doc_id,
            source_file,
            chunk_index,
            issue_date,
            section,
            ministry,
            article_ref,
            content,
            content_tsv,
            embedding <=> %s::vector AS vec_dist
        FROM joradp_chunks
        {where_clause}
    ),
    vec_ranked AS (
        SELECT
            id,
            ROW_NUMBER() OVER (ORDER BY vec_dist ASC) AS vec_rank
        FROM filtered
        ORDER BY vec_dist ASC
        LIMIT 20
    ),
    fts_ranked AS (
        SELECT
            id,
            ROW_NUMBER() OVER (
                ORDER BY ts_rank_cd(content_tsv, plainto_tsquery('french', %s)) DESC
            ) AS fts_rank
        FROM filtered
        WHERE content_tsv @@ plainto_tsquery('french', %s)
        ORDER BY fts_rank ASC
        LIMIT 20
    ),
    rrf AS (
        SELECT
            COALESCE(v.id, f.id) AS id,
            COALESCE(1.0 / (%s + v.vec_rank), 0.0)
            + COALESCE(1.0 / (%s + f.fts_rank), 0.0) AS rrf_score
        FROM vec_ranked v
        FULL OUTER JOIN fts_ranked f ON v.id = f.id
    )
    SELECT
        fl.doc_id,
        fl.source_file,
        fl.chunk_index,
        fl.issue_date,
        fl.section,
        fl.ministry,
        fl.article_ref,
        fl.content,
        r.rrf_score
    FROM rrf r
    JOIN filtered fl ON fl.id = r.id
    ORDER BY r.rrf_score DESC
    LIMIT %s;
    """

    full_params = [query_embedding] + params + [query_text, query_text, rrf_k, rrf_k, top_k]

    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, full_params)
            cols = [desc[0] for desc in cur.description]
            return [dict(zip(cols, row)) for row in cur.fetchall()]