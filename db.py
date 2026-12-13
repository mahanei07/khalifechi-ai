import os
from contextlib import contextmanager
from threading import RLock

import psycopg2
from psycopg2 import InterfaceError, OperationalError, sql
from dotenv import load_dotenv

load_dotenv()


def _required_setting(name):
    value = os.getenv(name)
    if value is None or not value.strip():
        raise RuntimeError(f"Missing database setting: {name}")
    return value if name == "DB_PASSWORD" else value.strip()


def _perfume_table():
    parts = _required_setting("DB_TABLE").split(".")
    if len(parts) > 2 or any(not part for part in parts):
        raise RuntimeError("DB_TABLE must be a table name or schema.table")
    return sql.Identifier(*parts)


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

_conn = None
_connection_lock = RLock()


def _connect():
    conn = psycopg2.connect(
        host=_required_setting("DB_HOST"),
        port=_required_setting("DB_PORT"),
        database=_required_setting("DB_NAME"),
        user=_required_setting("DB_USER"),
        password=_required_setting("DB_PASSWORD"),
        sslmode=os.getenv("DB_SSLMODE", "prefer").strip(),
        connect_timeout=15,
        keepalives=1,
        keepalives_idle=30,
        keepalives_interval=10,
        keepalives_count=5,
    )
    try:
        conn.set_session(readonly=True)
    except Exception:
        conn.close()
        raise
    return conn


def _close_conn():
    global _conn
    if _conn is not None:
        try:
            _conn.close()
        except Exception:
            pass
        _conn = None


def get_connection():
    """Return a live connection; reconnect if the previous one died."""
    global _conn
    if _conn is not None and _conn.closed == 0:
        try:
            _conn.rollback()
            with _conn.cursor() as cur:
                cur.execute("SELECT 1")
            return _conn
        except (OperationalError, InterfaceError):
            _close_conn()
        except Exception:
            _close_conn()

    _conn = _connect()
    return _conn


def _db_run(fn):
    """Run fn(cursor); reconnect once if the server dropped the connection."""
    for attempt in range(2):
        try:
            with db_cursor() as cur:
                result = fn(cur)
            return result
        except (OperationalError, InterfaceError):
            if attempt == 1:
                raise


@contextmanager
def db_cursor():
    """Keep transactions on the shared connection isolated between sessions."""
    with _connection_lock:
        try:
            conn = get_connection()
            with conn, conn.cursor() as cur:
                yield cur
        except (OperationalError, InterfaceError):
            _close_conn()
            raise


def get_perfumes(budget, limit=10, min_ratio=0.35):
    """Top bottles in the price band: near budget, highest first (not tiny sample SKUs)."""
    budget = float(budget)
    limit = int(limit)
    min_price = budget * float(min_ratio)

    def _q(cursor):
        cursor.execute(
            sql.SQL(f"""
            SELECT DISTINCT ON (p.id)
                p.id,
                p.name,
                {EFFECTIVE_PRICE} AS price,
                v.value_ml AS volume,
                p.slug
            FROM {{table}} p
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
            """).format(table=_perfume_table()),
            (budget,),
        )
        return cursor.fetchall()

    rows = _db_run(_q)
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

    def _q(cursor):
        cursor.execute(
            sql.SQL(f"""
            SELECT
                p.id,
                p.name,
                COALESCE(p.short_description, '') AS short_description,
                COALESCE(LEFT(p.description, 800), '') AS description,
                {EFFECTIVE_PRICE} AS price,
                v.value_ml AS volume,
                p.slug
            FROM {{table}} p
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
            """).format(table=_perfume_table()),
            params or None,
        )
        return cursor.fetchall()

    return _db_run(_q)


def fetch_scent_profiles(perfume_ids):
    """Map perfume_id -> {notes: [...], accords: [...]} with FA/EN note names."""
    if not perfume_ids:
        return {}
    ids = list({int(i) for i in perfume_ids})

    def _q(cursor):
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
        return profiles

    result = _db_run(_q)
    for pid, data in result.items():
        data["notes_blob"] = " | ".join(data["notes"][:40])
        data["accords_blob"] = " | ".join(data["accords"][:20])
    return result


def fetch_all_note_names():
    def _q(cursor):
        cursor.execute(
            """
            SELECT DISTINCT n.name
            FROM shop_note n
            WHERE n.deleted_at IS NULL AND COALESCE(n.name, '') <> ''
            ORDER BY n.name
            """
        )
        return [r[0] for r in cursor.fetchall()]

    return _db_run(_q)


def fetch_perfume_catalog():
    """Published perfumes for selector: id, name (one row per perfume)."""

    def _q(cursor):
        cursor.execute(
            sql.SQL("""
            SELECT DISTINCT ON (p.id)
                p.id,
                p.name
            FROM {table} p
            WHERE p.status = 'published'
              AND p.deleted_at IS NULL
              AND COALESCE(p.name, '') <> ''
            ORDER BY p.id, p.name
            """).format(table=_perfume_table())
        )
        return cursor.fetchall()

    rows = _db_run(_q)
    rows.sort(key=lambda r: (r[1] or "").lower())
    return [{"id": int(pid), "name": name or ""} for pid, name in rows]


def fetch_perfume_by_id(perfume_id):
    """Best retail SKU for one perfume: id, name, short, description, price, volume, slug."""
    perfume_id = int(perfume_id)

    def _q(cursor):
        cursor.execute(
            sql.SQL(f"""
            SELECT
                p.id,
                p.name,
                COALESCE(p.short_description, '') AS short_description,
                COALESCE(LEFT(p.description, 800), '') AS description,
                {EFFECTIVE_PRICE} AS price,
                v.value_ml AS volume,
                p.slug
            FROM {{table}} p
            JOIN shop_perfumevolume pv ON pv.perfume_id = p.id
            JOIN shop_volume v ON v.id = pv.volume_id
            WHERE p.id = %s
              AND p.status = 'published'
              AND p.deleted_at IS NULL
              AND pv.deleted_at IS NULL
              AND v.deleted_at IS NULL
              AND pv.price IS NOT NULL
              AND {EFFECTIVE_PRICE} > 0
            ORDER BY
                CASE WHEN v.value_ml >= 30 THEN 0 ELSE 1 END,
                v.value_ml DESC,
                {EFFECTIVE_PRICE} ASC
            LIMIT 1
            """).format(table=_perfume_table()),
            (perfume_id,),
        )
        return cursor.fetchone()

    return _db_run(_q)


def fetch_perfume_meta(perfume_id):
    """Basic published perfume fields even when no sellable volume/price exists."""
    perfume_id = int(perfume_id)

    def _q(cursor):
        cursor.execute(
            sql.SQL("""
            SELECT
                p.id,
                p.name,
                COALESCE(p.short_description, '') AS short_description,
                COALESCE(LEFT(p.description, 800), '') AS description,
                p.slug
            FROM {table} p
            WHERE p.id = %s
              AND p.status = 'published'
              AND p.deleted_at IS NULL
            LIMIT 1
            """).format(table=_perfume_table()),
            (perfume_id,),
        )
        return cursor.fetchone()

    return _db_run(_q)
