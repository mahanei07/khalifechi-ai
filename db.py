import os
import psycopg2
from dotenv import load_dotenv

load_dotenv()

conn = psycopg2.connect(
    host=os.getenv("DB_HOST").strip(),
    port=os.getenv("DB_PORT").strip(),
    database=os.getenv("DB_NAME").strip(),
    user=os.getenv("DB_USER").strip(),
    password=os.getenv("DB_PASSWORD").strip(),
)

cursor = conn.cursor()

TABLE = os.getenv("DB_TABLE").strip()

EFFECTIVE_PRICE = """
COALESCE(
    CASE
        WHEN pv.discount_price IS NOT NULL
             AND pv.discount_price > 0
             AND (pv.discount_start_at IS NULL OR pv.discount_start_at <= NOW())
             AND (pv.discount_end_at IS NULL OR pv.discount_end_at >= NOW())
        THEN pv.discount_price
    END,
    pv.price
)
"""


def get_perfumes(budget, limit=10, min_ratio=0.35):
    """Top bottles in the price band: near budget, highest first (not tiny sample SKUs)."""
    budget = float(budget)
    limit = int(limit)
    min_price = budget * float(min_ratio)

    cursor.execute(
        f"""
        SELECT DISTINCT ON (p.id)
            p.id,
            p.name,
            {EFFECTIVE_PRICE} AS price,
            v.value_ml AS volume,
            p.slug
        FROM {TABLE} p
        JOIN shop_perfumevolume pv ON pv.perfume_id = p.id
        JOIN shop_volume v ON v.id = pv.volume_id
        WHERE p.status = 'published'
          AND p.deleted_at IS NULL
          AND pv.deleted_at IS NULL
          AND v.deleted_at IS NULL
          AND pv.price IS NOT NULL
          AND {EFFECTIVE_PRICE} > 0
          AND {EFFECTIVE_PRICE} <= %s
          AND v.value_ml >= 30
        ORDER BY
            p.id,
            v.value_ml DESC,
            {EFFECTIVE_PRICE} ASC
        """,
        (budget,),
    )
    rows = cursor.fetchall()
    in_band = [r for r in rows if float(r[2]) >= min_price]
    pool = in_band if len(in_band) >= limit else rows
    pool.sort(key=lambda r: float(r[2]), reverse=True)
    return pool[:limit]


def fetch_perfume_docs(budget=None, limit=None):
    """Rows for RAG index: id, name, description, short_description, price, volume, slug."""
    params = []
    budget_clause = ""
    if budget is not None:
        budget_clause = f"AND {EFFECTIVE_PRICE} <= %s"
        params.append(budget)

    limit_clause = ""
    if limit is not None:
        limit_clause = "LIMIT %s"
        params.append(limit)

    cursor.execute(
        f"""
        SELECT
            p.id,
            p.name,
            COALESCE(p.short_description, '') AS short_description,
            COALESCE(LEFT(p.description, 800), '') AS description,
            {EFFECTIVE_PRICE} AS price,
            v.value_ml AS volume,
            p.slug
        FROM {TABLE} p
        JOIN shop_perfumevolume pv ON pv.perfume_id = p.id
        JOIN shop_volume v ON v.id = pv.volume_id
        WHERE p.status = 'published'
          AND p.deleted_at IS NULL
          AND pv.deleted_at IS NULL
          AND v.deleted_at IS NULL
          AND pv.price IS NOT NULL
          {budget_clause}
        ORDER BY p.id, price ASC
        {limit_clause}
        """,
        params or None,
    )
    return cursor.fetchall()


def fetch_scent_profiles(perfume_ids):
    """Map perfume_id -> {notes: [...], accords: [...]} with FA/EN note names."""
    if not perfume_ids:
        return {}
    ids = list({int(i) for i in perfume_ids})
    profiles = {i: {"notes": [], "accords": [], "notes_blob": "", "accords_blob": ""} for i in ids}

    cursor.execute(
        """
        SELECT pn.perfume_id, n.name, COALESCE(pn.note_type, '')
        FROM shop_perfumenote pn
        JOIN shop_note n ON n.id = pn.note_id
        WHERE pn.perfume_id = ANY(%s)
          AND pn.deleted_at IS NULL
          AND n.deleted_at IS NULL
        ORDER BY pn.perfume_id,
          CASE pn.note_type
            WHEN 'top' THEN 1
            WHEN 'middle' THEN 2
            WHEN 'base' THEN 3
            ELSE 4
          END,
          n.name
        """,
        (ids,),
    )
    for pid, note_name, note_type in cursor.fetchall():
        label = (note_name or "").strip()
        if not label:
            continue
        typed = f"{note_type}:{label}" if note_type else label
        profiles[int(pid)]["notes"].append(typed)

    cursor.execute(
        """
        SELECT pa.perfume_id, a.name, COALESCE(pa.percentage, 0)
        FROM shop_perfumeaccord pa
        JOIN shop_accord a ON a.id = pa.accord_id
        WHERE pa.perfume_id = ANY(%s)
          AND pa.deleted_at IS NULL
          AND a.deleted_at IS NULL
        ORDER BY pa.perfume_id, pa.percentage DESC NULLS LAST, a.name
        """,
        (ids,),
    )
    for pid, accord_name, _pct in cursor.fetchall():
        label = (accord_name or "").strip()
        if label:
            profiles[int(pid)]["accords"].append(label)

    for pid, data in profiles.items():
        data["notes_blob"] = " | ".join(data["notes"][:40])
        data["accords_blob"] = " | ".join(data["accords"][:20])
    return profiles


def fetch_all_note_names():
    cursor.execute(
        """
        SELECT DISTINCT n.name
        FROM shop_note n
        WHERE n.deleted_at IS NULL AND COALESCE(n.name, '') <> ''
        ORDER BY n.name
        """
    )
    return [r[0] for r in cursor.fetchall()]
