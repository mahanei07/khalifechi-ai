"""Descriptive perfume advisor — mixes natural-language taste with budget."""
import json
import os
import re
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock
from zipfile import BadZipFile

from dotenv import load_dotenv

load_dotenv()

for _k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "ALL_PROXY", "all_proxy"):
    _v = os.environ.get(_k)
    if _v is not None and not _v.strip():
        os.environ.pop(_k, None)

EMBEDDING_BACKEND = os.getenv("EMBEDDING_BACKEND", "local").strip()
EMBEDDING_DEVICE = os.getenv("EMBEDDING_DEVICE", "auto").strip()
LOCAL_EMBEDDING_MODEL = os.getenv(
    "LOCAL_EMBEDDING_MODEL",
    "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
).strip()
EMBEDDING_BATCH_SIZE = int(os.getenv("EMBEDDING_BATCH_SIZE", "24").strip())

SITE_BASE_URL = os.getenv("SITE_BASE_URL", "https://khalifechi.com").strip().rstrip("/")
REBUILD_VECTORS = os.getenv("REBUILD_VECTORS", "false").strip().lower() == "true"
MIN_PERFUMES = int(os.getenv("MIN_PERFUMES", "10").strip())
USE_LOCAL_CACHE = os.getenv("USE_LOCAL_CACHE", "true").strip().lower() == "true"

CACHE_DIR = Path(__file__).resolve().parent / ".cache" / "faiss"
CACHE_FILENAME = "catalog-v1.npz"

_vector_store = None
_vector_store_lock = Lock()
_embeddings = None

# Expand casual Persian descriptions into richer scent language for embeddings
_QUERY_EXPANSIONS = [
    (r"زمست[اا]ن|سرد|چله", "عطر گرم زمستانی شیرین ادویه‌ای چوبی عنبری oriental woody spicy warm amber"),
    (r"تابست[اا]ن|گرما|ساحل", "عطر خنک تابستانی تازه آبی مرکباتی aquatic fresh citrus cool"),
    (r"بهار|نوروز", "عطر بهاری گل‌دار تازه سبز سبک floral green fresh spring"),
    (r"پاییز", "عطر پاییزی گرم ادویه‌ای چوبی spicy woody autumn"),
    (r"وانیل|vanilla", "نت وانیل Vanilla وانیل شیرین gourmand tonka"),
    (r"عود|عودی|oud", "نت عود Oud عود شرقی smoky resinous"),
    (r"گل\s*سرخ|رز|rose", "نت رز Rose گل سرخ floral romantic"),
    (r"یاس|جاسmin|jasmine", "نت یاس Jasmine یاسمن floral"),
    (r"اسطوخودوس|لاوندر|lavender", "نت لاوندر Lavender اسطوخودوس aromatic"),
    (r"برگاموت|ترنج|bergamot", "نت برگاموت Bergamot ترنج citrus"),
    (r"لیمو|lemon", "نت لیمو Lemon citrus fresh"),
    (r"پرتقال|orange", "نت پرتقال Orange citrus"),
    (r"دارچین|cinnamon", "نت دارچین Cinnamon warm spicy"),
    (r"هل|cardamom", "نت هل Cardamom spicy aromatic"),
    (r"زعفران|saffron", "نت زعفران Saffron oriental luxurious"),
    (r"صندل|sandalwood", "نت چوب صندل Sandalwood woody creamy"),
    (r"سدر|cedar", "نت سدر Cedar چوب سدر woody"),
    (r"وتیور|وتiver|vetiver", "نت وتیور Vetiver خس‌خس earthy woody"),
    (r"مشک|ماسک|musk", "نت مشک Musk soft clean skin"),
    (r"عنبر|امبر|amber", "نت عنبر Amber امبر sweet resinous warm"),
    (r"چرم|لدر|leather", "نت چرم Leather suede smoky animalic"),
    (r"تنباکو|tobacco", "نت تنباکو Tobacco warm sweet"),
    (r"قهوه|coffee", "نت قهوه Coffee gourmand roasted"),
    (r"شکلات|cocoa|chocolate", "نت شکلات Chocolate cocoa gourmand"),
    (r"عسل|honey", "نت عسل Honey sweet"),
    (r"میو[ه‌ه]|میوه\s*ای|fruity", "آکورد میوه‌ای Fruity juicy sweet"),
    (r"گل\s*دار|فلورال|floral", "آکورد گل‌دار Floral bouquet"),
    (r"چوب|چوبی|woody", "آکورد چوبی Woody dry cedar sandalwood"),
    (r"ادویه|ادویه‌ای|spicy", "آکورد ادویه‌ای Spicy warm pepper"),
    (r"آبی|اکواتیک|aquatic", "آکورد آبی Aquatic marine fresh"),
    (r"سبز|گرین|green", "آکورد سبز Green herbal leafy"),
    (r"پودری|powdery", "آکورد پودری Powdery soft iris"),
    (r"خنک|تازه|فرش", "خنک تازه fresh cool clean citrus green"),
    (r"گرم|شیرین|سنگین", "گرم شیرین warm sweet rich amber vanilla"),
    (r"مردانه|آقا|پسر", "عطر مردانه masculine"),
    (r"زنانه|خانم|دختر", "عطر زنانه feminine"),
    (r"یونیسکس|unisex", "یونیسکس unisex"),
    (r"لباس\s*مشکی|مشکی|سیاه", "ست لباس مشکی elegant dark mysterious evening oud leather"),
    (r"لباس\s*سفید|سفید", "ست لباس سفید clean soft light white musk floral"),
    (r"لباس\s*آبی|آبی", "ست لباس آبی fresh aquatic blue citrus"),
    (r"لباس\s*قرمز|قرمز", "ست لباس قرمز bold spicy rose oriental"),
    (r"لباس\s*سبز|سبز", "ست لباس سبز green herbal fresh"),
    (r"مهمانی|عروسی|شب", "عطر شبانه مهمانی evening formal glamorous"),
    (r"روزانه|اداره|محل\s*کار", "عطر روزانه اداری soft office friendly"),
    (r"طعم|بو|رایحه|نت", "رایحه scent note accord"),
]

_NOTE_ALIASES = {
    "وانیل": ["vanilla", "وانیل", "vanille"],
    "عود": ["oud", "عود", "agarwood", "oudh"],
    "رز": ["rose", "رز", "گل سرخ", "گلسرخ"],
    "یاس": ["jasmine", "یاس", "یاسمن"],
    "برگاموت": ["bergamot", "برگاموت", "ترنج"],
    "صندل": ["sandalwood", "صندل", "چوب صندل"],
    "سدر": ["cedar", "سدر", "چوب سدر"],
    "وتیور": ["vetiver", "وتیور", "خس"],
    "مشک": ["musk", "مشک", "ماسک"],
    "عنبر": ["amber", "عنبر", "امبر"],
    "چرم": ["leather", "چرم", "لدر"],
    "لاوندر": ["lavender", "لاوندر", "اسطوخودوس", "اسطوخدوس"],
    "دارچین": ["cinnamon", "دارچین"],
    "زعفران": ["saffron", "زعفران"],
    "تنباکو": ["tobacco", "تنباکو"],
    "قهوه": ["coffee", "قهوه"],
    "شکلات": ["chocolate", "cocoa", "شکلات"],
    "عسل": ["honey", "عسل"],
    "هل": ["cardamom", "هل"],
    "پچولی": ["patchouli", "پچولی"],
    "ایریس": ["iris", "ایریس", "زنبق"],
    "تونکا": ["tonka", "تونکا"],
}

_note_catalog_cache = None


def format_price(amount):
    return f"{int(round(float(amount))):,}".replace(",", ".")


def _normalize_digits(text: str) -> str:
    table = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
    return (text or "").translate(table)


def _normalize_budget_text(text: str) -> str:
    return _normalize_digits(text).replace("٬", "").replace(",", "").replace("٫", ".")


_MILLION_AMOUNT = r"(?<!\d)(\d+(?:[./]\d+)?)\s*(?:میلیون|مليون|ملیون)(?:\s*تومان)?"
_RAW_BUDGET = r"بودج[^\d]{0,12}(\d{5,})(?!\d)(?:\s*تومان)?"
_BUDGET_PREFIX = r"(?:بیشتر\s*از|تا\s+سقف|تا|حداکثر|کمتر\s*از|زیر|حدود)"


def parse_budget_millions(text: str):
    """Parse amounts in tomans from Persian budget phrases."""
    normalized = _normalize_budget_text(text)
    match = (
        re.search(rf"{_BUDGET_PREFIX}\s*{_MILLION_AMOUNT}", normalized)
        or re.search(rf"بودج[^\d]{{0,20}}{_MILLION_AMOUNT}", normalized)
        or re.search(_MILLION_AMOUNT, normalized)
    )
    if match:
        whole, _, fraction = match[1].replace("/", ".").partition(".")
        if len(whole) <= 12:
            return int(whole) * 1_000_000 + int(fraction[:6].ljust(6, "0"))
        return None
    match = re.search(_RAW_BUDGET, normalized)
    if match and len(match[1]) <= 18:
        return int(match[1])
    return None


def strip_budget_phrases(text: str) -> str:
    if not text:
        return ""
    t = _normalize_digits(text).replace("٬", "").replace("٫", ".")
    t = re.sub(r"(?<=\d),(?=\d)", "", t)
    t = re.sub(rf"{_BUDGET_PREFIX}?\s*{_MILLION_AMOUNT}", " ", t)
    t = re.sub(rf"\s*{_RAW_BUDGET}", " ", t)
    t = re.sub(r"بودج[ه‌ه]?(?:\s*[‌\u200c]?م(?:ام|ن|و)?)?", " ", t)
    t = re.sub(r"\s+", " ", t).strip(" ‌\u200c")
    return t.strip()


def expand_scent_query(text: str) -> str:
    """Enrich customer description with season/note/color scent vocabulary."""
    base = strip_budget_phrases(text or "")
    if not base:
        return "عطر محبوب با کیفیت"
    extras = []
    for pat, expansion in _QUERY_EXPANSIONS:
        if re.search(pat, base, flags=re.IGNORECASE):
            extras.append(expansion)
    requested = extract_requested_notes(base)
    if requested:
        extras.append("نت‌های درخواستی: " + " ، ".join(requested))
    if extras:
        return f"{base} | " + " | ".join(dict.fromkeys(extras))
    return base


def _get_note_catalog():
    global _note_catalog_cache
    if _note_catalog_cache is not None:
        return _note_catalog_cache
    try:
        from db import fetch_all_note_names

        _note_catalog_cache = fetch_all_note_names()
    except Exception:
        print("Note catalog load failed")
        return []
    return _note_catalog_cache


def _note_tokens(note_name: str):
    raw = (note_name or "").lower()
    parts = re.split(r"[-–—/|()]+", raw)
    tokens = []
    for part in parts:
        part = part.strip()
        if len(part) >= 3:
            tokens.append(part)
    return tokens


def extract_requested_notes(text: str):
    """Detect precise scent notes the customer asked for (FA/EN)."""
    q = (text or "").lower()
    found = []

    for label, aliases in _NOTE_ALIASES.items():
        if any(a.lower() in q for a in aliases) or label in q:
            found.append(label)

    for note_name in _get_note_catalog():
        for tok in _note_tokens(note_name):
            if tok in q and len(tok) >= 4:
                found.append(tok)
                break

    # dedupe preserve order
    return list(dict.fromkeys(found))


def _notes_match_score(requested, notes_blob: str, accords_blob: str) -> tuple[float, list]:
    """Hard boost when perfume actually contains requested notes."""
    if not requested:
        return 0.0, []
    hay = f"{notes_blob} {accords_blob}".lower()
    hits = []
    for req in requested:
        aliases = _NOTE_ALIASES.get(req, [req])
        keys = list(dict.fromkeys([req, *aliases]))
        if any(k.lower() in hay for k in keys if len(k) >= 3):
            hits.append(req)
    if not hits:
        return 0.0, []
    # strong boost: 1 note → 0.45, 2+ → up to 0.85
    boost = min(0.85, 0.35 + 0.25 * len(hits))
    return boost, hits


def _row_to_document(row, scent=None):
    from langchain_core.documents import Document

    pid, name, short_desc, description, price, volume, slug = row
    scent = scent or {}
    notes_blob = scent.get("notes_blob", "")
    accords_blob = scent.get("accords_blob", "")
    price_f = float(price)
    volume_f = float(volume) if volume is not None else 0.0

    # Repeat notes so embedding is scent-sensitive
    text = "\n".join(
        part
        for part in (
            name or "",
            short_desc or "",
            description or "",
            f"آکوردها: {accords_blob}" if accords_blob else "",
            f"نت‌های عطر: {notes_blob}" if notes_blob else "",
            f"رایحه و بو: {notes_blob} {accords_blob}" if (notes_blob or accords_blob) else "",
            f"حجم بطری: {volume_f:g} میلی‌لیتر",
            f"قیمت: {format_price(price_f)} تومان",
        )
        if part
    )
    return Document(
        page_content=text,
        metadata={
            "id": int(pid),
            "name": name or "",
            "price": price_f,
            "volume": volume_f,
            "slug": slug or "",
            "link": f"{SITE_BASE_URL}/{slug}" if slug else SITE_BASE_URL,
            "short": (short_desc or "")[:180],
            "notes": notes_blob[:500],
            "accords": accords_blob[:300],
        },
    )


def _dedupe_best_sku(rows):
    best = {}
    for row in rows:
        pid = row[0]
        volume = float(row[5]) if row[5] is not None else 0.0
        price = float(row[4])
        if price <= 0:
            continue
        prev = best.get(pid)
        if prev is None:
            best[pid] = row
            continue
        prev_vol = float(prev[5]) if prev[5] is not None else 0.0
        prev_retail = prev_vol >= 30
        cur_retail = volume >= 30
        if cur_retail and not prev_retail:
            best[pid] = row
        elif cur_retail == prev_retail and (
            volume > prev_vol or (volume == prev_vol and price < float(prev[4]))
        ):
            best[pid] = row
    return list(best.values())


def _build_vector_store():
    from langchain_community.vectorstores import FAISS

    from db import fetch_perfume_docs, fetch_scent_profiles

    print("Building perfume vector index (with notes/accords)...")
    rows = _dedupe_best_sku(fetch_perfume_docs())
    profiles = fetch_scent_profiles([r[0] for r in rows])
    docs = [_row_to_document(r, profiles.get(int(r[0]))) for r in rows]
    if not docs:
        raise RuntimeError("No perfume documents found in database")
    store = FAISS.from_documents(docs, _get_embeddings())
    if USE_LOCAL_CACHE:
        try:
            _save_vector_cache(store, docs)
        except OSError:
            print("Could not save perfume vector cache")
    return store


def _save_vector_cache(store, docs):
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=CACHE_DIR, suffix=".npz", delete=False) as tmp:
        tmp_path = Path(tmp.name)
    try:
        _write_vector_cache(tmp_path, docs, store.index.reconstruct_n(0, len(docs)))
        tmp_path.replace(CACHE_DIR / CACHE_FILENAME)
    finally:
        tmp_path.unlink(missing_ok=True)


def _write_vector_cache(path, docs, vectors, docstore_ids=None):
    import numpy as np

    metadata = {
        "model": LOCAL_EMBEDDING_MODEL,
        "documents": [doc.model_dump() for doc in docs],
    }
    if docstore_ids is not None:
        metadata["docstore_ids"] = docstore_ids
    np.savez_compressed(path, metadata=json.dumps(metadata, ensure_ascii=False, allow_nan=False),
                        vectors=vectors)


def _load_vector_cache(path):
    import faiss
    import numpy as np
    from langchain_community.docstore.in_memory import InMemoryDocstore
    from langchain_community.vectorstores import FAISS
    from langchain_core.documents import Document

    with np.load(path, allow_pickle=False) as cache:
        metadata = json.loads(cache["metadata"].item())
        if not isinstance(metadata, dict) or metadata.get("model") != LOCAL_EMBEDDING_MODEL:
            raise ValueError("Cache model differs from configured model")
        docs = [Document.model_validate(doc) for doc in metadata["documents"]]
        vectors = cache["vectors"]
    if (vectors.ndim != 2 or vectors.shape[0] != len(docs) or not vectors.size
            or vectors.dtype != np.float32 or not np.isfinite(vectors).all()):
        raise ValueError("Invalid cached vectors")
    doc_ids = metadata.get("docstore_ids", [str(i) for i in range(len(docs))])
    if (not isinstance(doc_ids, list) or len(doc_ids) != len(docs)
            or any(not isinstance(doc_id, str) for doc_id in doc_ids)
            or len(set(doc_ids)) != len(docs)):
        raise ValueError("Invalid cached document IDs")
    index = faiss.IndexFlatL2(vectors.shape[1])
    index.add(vectors)
    return FAISS(_get_embeddings(), index, InMemoryDocstore(dict(zip(doc_ids, docs))),
                 dict(enumerate(doc_ids)))


def _resolve_device():
    if EMBEDDING_DEVICE != "auto":
        return EMBEDDING_DEVICE
    try:
        import torch

        return "cuda" if torch.cuda.is_available() else "cpu"
    except Exception:
        return "cpu"


def _get_embeddings():
    global _embeddings
    if _embeddings is not None:
        return _embeddings
    if EMBEDDING_BACKEND != "local":
        raise RuntimeError(f"Unsupported EMBEDDING_BACKEND={EMBEDDING_BACKEND!r}")
    from langchain_huggingface import HuggingFaceEmbeddings

    _embeddings = HuggingFaceEmbeddings(
        model_name=LOCAL_EMBEDDING_MODEL,
        model_kwargs={"device": _resolve_device()},
        encode_kwargs={"batch_size": EMBEDDING_BATCH_SIZE, "normalize_embeddings": True},
    )
    return _embeddings


def get_vector_store():
    global _vector_store
    with _vector_store_lock:
        if _vector_store is not None:
            return _vector_store
        path = CACHE_DIR / CACHE_FILENAME
        if USE_LOCAL_CACHE and not REBUILD_VECTORS and path.is_file():
            try:
                _vector_store = _load_vector_cache(path)
            except (OSError, EOFError, ValueError, TypeError, KeyError, BadZipFile):
                print("Perfume vector cache is invalid; rebuilding")
        if _vector_store is None:
            _vector_store = _build_vector_store()
        return _vector_store


def format_perfume_list(items):
    lines = ["پیشنهادهای متناسب با توصیف و بودجه شما:", ""]
    for i, item in enumerate(items, start=1):
        if isinstance(item, dict):
            name = (item.get("name") or "").strip()
            price = float(item.get("price", 0))
            volume = float(item.get("volume", 0))
            link = item.get("link") or f"{SITE_BASE_URL}/{item.get('slug', '')}"
            why = item.get("why") or ""
        else:
            _pid, name, price, volume, slug = item
            name = (name or "").strip()
            price = float(price)
            volume = float(volume) if volume is not None else 0
            link = f"{SITE_BASE_URL}/{slug}"
            why = ""
        lines.append(f"{i}) {name}")
        if why:
            lines.append(f"چرا؟ {why}")
        lines.append(f"حجم بطری: {volume:g} میلی‌لیتر")
        lines.append(f"قیمت این عطر: {format_price(price)} تومان")
        lines.append(f"لینک خرید:\n{link}")
        lines.append("")
    return "\n".join(lines).strip()


def _why_match(meta, scent_query: str, note_hits=None) -> str:
    bits = []
    if note_hits:
        bits.append("نت‌های منطبق: " + "، ".join(note_hits))
    notes = meta.get("notes") or ""
    accords = meta.get("accords") or ""
    if accords:
        top = "، ".join(accords.split(" | ")[:3])
        if top:
            bits.append(f"آکورد: {top}")
    if not bits and notes:
        bits.append("نت‌ها: " + "، ".join(notes.split(" | ")[:4]))
    if not bits and meta.get("short"):
        bits.append(meta["short"][:90])
    if not bits:
        bits.append("هم‌خوان با توصیف و بودجه شما")
    return " — ".join(bits)


def _token_set(blob: str) -> set:
    """Normalize notes/accords blob into comparable tokens."""
    if not blob:
        return set()
    tokens = set()
    for part in re.split(r"\s*\|\s*", blob):
        raw = (part or "").strip().lower()
        if not raw:
            continue
        # strip note_type prefix like "top:Vanilla"
        if ":" in raw:
            raw = raw.split(":", 1)[-1].strip()
        if len(raw) >= 2:
            tokens.add(raw)
    return tokens


def _jaccard(a: set, b: set) -> float:
    if not a or not b:
        return 0.0
    inter = len(a & b)
    if inter == 0:
        return 0.0
    return inter / len(a | b)


_doc_by_id_cache = None


def _find_doc_by_perfume_id(store, perfume_id: int):
    """Return (Document, metadata) for perfume_id from FAISS docstore, if present."""
    global _doc_by_id_cache
    perfume_id = int(perfume_id)
    try:
        if _doc_by_id_cache is None:
            _doc_by_id_cache = {}
            for doc_id in store.index_to_docstore_id.values():
                doc = store.docstore.search(doc_id)
                if doc is None:
                    continue
                meta = getattr(doc, "metadata", None) or {}
                pid = meta.get("id")
                if pid is not None:
                    _doc_by_id_cache[int(pid)] = doc
        doc = _doc_by_id_cache.get(perfume_id)
        if doc is not None:
            return doc, dict(doc.metadata or {})
    except Exception:
        print("docstore lookup failed")
    return None, None


def _seed_query_from_profile(name: str, short: str, notes_blob: str, accords_blob: str) -> str:
    parts = [
        name or "",
        short or "",
        f"آکوردها: {accords_blob}" if accords_blob else "",
        f"نت‌های عطر: {notes_blob}" if notes_blob else "",
        f"رایحه و بو: {notes_blob} {accords_blob}" if (notes_blob or accords_blob) else "",
    ]
    return "\n".join(p for p in parts if p).strip() or (name or "عطر")


def _compare_why(seed_name: str, blend: float, shared_notes: list, shared_accords: list, meta: dict) -> str:
    """Human comparative explanation vs the selected seed perfume."""
    pct = int(max(1, min(99, round(float(blend) * 100))))
    bits = [f"شباهت حدود {pct}٪ با «{seed_name}»"]
    if shared_accords:
        bits.append("آکورد مشترک: " + "، ".join(shared_accords[:5]))
    if shared_notes:
        bits.append("نت مشترک: " + "، ".join(shared_notes[:6]))
    if not shared_accords and not shared_notes:
        accords = meta.get("accords") or ""
        if accords:
            top = "، ".join(accords.split(" | ")[:3])
            if top:
                bits.append(f"حس نزدیک از نظر آکورد ({top})")
        else:
            bits.append("نزدیک از نظر توصیف و حس کلی رایحه")
    return " — ".join(bits)


def _ensure_doc_id_cache(store):
    global _doc_by_id_cache
    if _doc_by_id_cache is not None:
        return
    _find_doc_by_perfume_id(store, -1)


def _find_doc_by_name(store, name: str):
    """Best-effort FAISS doc match by perfume name."""
    needle = (name or "").strip().lower()
    if len(needle) < 2:
        return None, None
    try:
        _ensure_doc_id_cache(store)
        if _doc_by_id_cache:
            exact = None
            partial = None
            for doc in _doc_by_id_cache.values():
                dn = (doc.metadata.get("name") or "").strip().lower()
                if not dn:
                    continue
                if dn == needle:
                    exact = doc
                    break
                if needle in dn or dn in needle:
                    partial = partial or doc
            doc = exact or partial
            if doc is not None:
                return doc, dict(doc.metadata or {})
        hits = store.similarity_search(name, k=25)
        for doc in hits:
            dn = (doc.metadata.get("name") or "").strip().lower()
            if dn == needle or needle in dn or dn in needle:
                return doc, dict(doc.metadata or {})
    except Exception:
        print("name lookup failed")
    return None, None


def find_similar_items(perfume_id, limit=None, budget=None, seed_name_hint=None):
    """
    Similar perfumes via RAG + attribute overlap (notes/accords).
    Returns (seed_meta, items) or (None, []).
    Works even if the seed has no sellable SKU in DB / is missing from FAISS id index.
    """
    from db import fetch_perfume_by_id, fetch_perfume_meta, fetch_scent_profiles

    perfume_id = int(perfume_id)
    need = max(1, int(limit if limit is not None else MIN_PERFUMES))
    hint = (seed_name_hint or "").strip()

    store = get_vector_store()
    seed_doc, seed_meta = _find_doc_by_perfume_id(store, perfume_id)

    if seed_meta is None and hint:
        seed_doc, seed_meta = _find_doc_by_name(store, hint)

    scent = {}
    try:
        scent = fetch_scent_profiles([perfume_id]).get(perfume_id) or {}
    except Exception:
        print("seed profile load failed")

    if seed_meta is None:
        row = None
        try:
            row = fetch_perfume_by_id(perfume_id)
        except Exception:
            print("fetch_perfume_by_id failed")
        if row:
            seed_doc = _row_to_document(row, scent)
            seed_meta = dict(seed_doc.metadata)
        else:
            meta_row = None
            try:
                meta_row = fetch_perfume_meta(perfume_id)
            except Exception:
                print("fetch_perfume_meta failed")
            if meta_row:
                pid, name, short, desc, slug = meta_row
                seed_doc = _row_to_document((pid, name, short, desc, 0, 0, slug or ""), scent)
                seed_meta = dict(seed_doc.metadata)
            elif hint:
                seed_meta = {
                    "id": perfume_id,
                    "name": hint,
                    "price": 0.0,
                    "volume": 0.0,
                    "slug": "",
                    "link": SITE_BASE_URL,
                    "short": "",
                    "notes": scent.get("notes_blob", ""),
                    "accords": scent.get("accords_blob", ""),
                }
                seed_doc = None
            else:
                return None, []

    if scent.get("notes_blob"):
        seed_meta["notes"] = scent["notes_blob"]
    if scent.get("accords_blob"):
        seed_meta["accords"] = scent["accords_blob"]
    if hint and not (seed_meta.get("name") or "").strip():
        seed_meta["name"] = hint

    seed_name = (seed_meta.get("name") or hint or f"عطر #{perfume_id}").strip()
    notes_blob = seed_meta.get("notes") or ""
    accords_blob = seed_meta.get("accords") or ""
    seed_notes = _token_set(notes_blob)
    seed_accords = _token_set(accords_blob)

    query = (seed_doc.page_content if seed_doc else "") or _seed_query_from_profile(
        seed_name,
        seed_meta.get("short") or "",
        notes_blob,
        accords_blob,
    )

    k = min(200, max(need * 20, 100))
    try:
        hits = store.similarity_search_with_score(query, k=k)
    except Exception:
        print("similar search failed")
        return seed_meta, []

    scored = []
    for doc, dist in hits:
        meta = dict(doc.metadata)
        pid = meta.get("id")
        if pid is None:
            continue
        try:
            if int(pid) == perfume_id:
                continue
        except Exception:
            continue
        # Also skip exact same name as seed
        if (meta.get("name") or "").strip().lower() == seed_name.lower():
            continue
        price = float(meta.get("price", 0) or 0)
        vol = float(meta.get("volume", 0) or 0)
        if price <= 0:
            continue
        if budget is not None and float(budget) > 0 and price > float(budget):
            continue
        if vol > 0 and vol < 30:
            continue

        cand_notes = _token_set(meta.get("notes") or "")
        cand_accords = _token_set(meta.get("accords") or "")
        note_sim = _jaccard(seed_notes, cand_notes)
        accord_sim = _jaccard(seed_accords, cand_accords)
        attr = 0.55 * note_sim + 0.45 * accord_sim
        sem = 1.0 / (1.0 + float(dist))
        # If seed has almost no scent attrs, lean on semantic score
        if seed_notes or seed_accords:
            blend = 0.55 * sem + 0.45 * attr
        else:
            blend = 0.90 * sem + 0.10 * attr

        shared_notes = sorted(seed_notes & cand_notes)
        shared_accords = sorted(seed_accords & cand_accords)
        sim_pct = int(max(1, min(99, round(blend * 100))))

        meta["score"] = blend
        meta["sim_pct"] = sim_pct
        meta["note_hits"] = shared_notes[:6]
        meta["shared_accords"] = shared_accords[:5]
        meta["why"] = _compare_why(seed_name, blend, shared_notes, shared_accords, meta)
        if not meta.get("link"):
            slug = meta.get("slug") or ""
            meta["link"] = f"{SITE_BASE_URL}/{slug}" if slug else SITE_BASE_URL
        scored.append(meta)

    best = {}
    for m in scored:
        pid = m.get("id")
        if pid not in best or m["score"] > best[pid]["score"]:
            best[pid] = m

    ranked = sorted(best.values(), key=lambda m: m["score"], reverse=True)[:need]

    try:
        ids = [int(m["id"]) for m in ranked if m.get("id") is not None]
        if ids:
            profiles = fetch_scent_profiles(ids)
            for m in ranked:
                cand_scent = profiles.get(int(m["id"])) or {}
                if cand_scent.get("notes_blob"):
                    m["notes"] = cand_scent["notes_blob"]
                if cand_scent.get("accords_blob"):
                    m["accords"] = cand_scent["accords_blob"]
                cand_notes = _token_set(m.get("notes") or "")
                cand_accords = _token_set(m.get("accords") or "")
                shared_notes = sorted(seed_notes & cand_notes)
                shared_accords = sorted(seed_accords & cand_accords)
                m["note_hits"] = shared_notes[:6]
                m["shared_accords"] = shared_accords[:5]
                m["why"] = _compare_why(
                    seed_name, m.get("score", 0), shared_notes, shared_accords, m
                )
    except Exception:
        print("candidate profile enrich failed")

    return seed_meta, ranked


def find_by_scent_description(description, limit=None, budget=None):
    """
    Find similar perfumes from a free-text scent/perfume description (RAG + notes).
    Budget is optional; when set, filters price <= budget.
    """
    text = (description or "").strip()
    if not text:
        return []

    need = max(1, int(limit if limit is not None else MIN_PERFUMES))
    expanded = expand_scent_query(text)
    requested_notes = extract_requested_notes(text)
    budget_f = float(budget) if budget is not None and float(budget) > 0 else None

    try:
        store = get_vector_store()
        hits = store.similarity_search_with_score(expanded, k=min(180, max(need * 15, 90)))
    except Exception:
        print("description search failed")
        return []

    scored = []
    for doc, dist in hits:
        meta = dict(doc.metadata)
        price = float(meta.get("price", 0) or 0)
        vol = float(meta.get("volume", 0) or 0)
        if price <= 0:
            continue
        if budget_f is not None and price > budget_f:
            continue
        if vol > 0 and vol < 30:
            continue

        sem = 1.0 / (1.0 + float(dist))
        note_boost, note_hits = _notes_match_score(
            requested_notes,
            meta.get("notes") or "",
            meta.get("accords") or "",
        )
        if requested_notes:
            blend = 0.50 * sem + 0.50 * note_boost
        else:
            blend = 0.85 * sem + 0.15 * note_boost

        meta["score"] = blend
        meta["note_hits"] = note_hits
        meta["why"] = _why_match(meta, expanded, note_hits=note_hits)
        scored.append(meta)

    best = {}
    for m in scored:
        pid = m.get("id")
        if pid not in best or m["score"] > best[pid]["score"]:
            best[pid] = m

    ranked = sorted(best.values(), key=lambda m: m["score"], reverse=True)
    if requested_notes:
        with_notes = [m for m in ranked if m.get("note_hits")]
        without = [m for m in ranked if not m.get("note_hits")]
        ranked = with_notes + without

    return ranked[:need]


def recommend_items(user_text, budget=None, limit=None):
    """
    Scent-sensitive retrieval: notes/accords in index + hard note boost + budget mix.
    """
    from db import get_perfumes

    text = (user_text or "").strip()
    parsed = parse_budget_millions(text)
    if parsed:
        budget = parsed
    if budget is None or float(budget) <= 0:
        return None, None

    budget = float(budget)
    need = max(1, int(limit if limit is not None else MIN_PERFUMES))
    scent = strip_budget_phrases(text)
    expanded = expand_scent_query(text)
    requested_notes = extract_requested_notes(text)

    picked = []
    try:
        store = get_vector_store()
        hits = store.similarity_search_with_score(expanded, k=min(160, max(need * 15, 80)))
        scored = []
        for doc, dist in hits:
            meta = dict(doc.metadata)
            price = float(meta.get("price", 0) or 0)
            vol = float(meta.get("volume", 0) or 0)
            if price <= 0 or price > budget:
                continue
            if vol > 0 and vol < 30:
                continue

            sem = 1.0 / (1.0 + float(dist))
            target = budget * 0.85
            price_fit = 1.0 - min(abs(price - target) / budget, 1.0)
            note_boost, note_hits = _notes_match_score(
                requested_notes,
                meta.get("notes") or "",
                meta.get("accords") or "",
            )
            # When user named exact notes, scent match dominates
            if requested_notes:
                blend = 0.45 * sem + 0.40 * note_boost + 0.15 * price_fit
            else:
                blend = 0.70 * sem + 0.10 * note_boost + 0.20 * price_fit

            meta["score"] = blend
            meta["note_hits"] = note_hits
            meta["why"] = _why_match(meta, scent or expanded, note_hits=note_hits)
            scored.append(meta)

        best = {}
        for m in scored:
            pid = m.get("id")
            if pid not in best or m["score"] > best[pid]["score"]:
                best[pid] = m

        ranked = sorted(best.values(), key=lambda m: m["score"], reverse=True)

        # If user asked for specific notes, prefer items that actually hit them
        if requested_notes:
            with_notes = [m for m in ranked if m.get("note_hits")]
            without = [m for m in ranked if not m.get("note_hits")]
            ranked = with_notes + without

        picked = ranked[:need]
    except Exception:
        print("semantic recommend failed")
        picked = []

    if len(picked) < need:
        rows = get_perfumes(budget, limit=need * 3, min_ratio=0.0)
        seen = {m.get("id") for m in picked}
        for pid, name, price, volume, slug in rows:
            if pid in seen:
                continue
            meta = {
                "id": int(pid),
                "name": name or "",
                "price": float(price),
                "volume": float(volume) if volume is not None else 0.0,
                "slug": slug or "",
                "link": f"{SITE_BASE_URL}/{slug}" if slug else SITE_BASE_URL,
                "short": "",
                "notes": "",
                "accords": "",
                "why": "در محدوده بودجه شما",
                "score": 0.0,
            }
            picked.append(meta)
            seen.add(pid)
            if len(picked) >= need:
                break

    return budget, picked[:need]


def recommend(user_text, budget=None):
    budget, items = recommend_items(user_text, budget=budget)
    if not items:
        return None
    header = (
        f"بودجه در نظر گرفته‌شده: {format_price(budget)} تومان\n"
        f"{len(items)} پیشنهاد بر اساس رایحه/نت + رنج قیمت:\n"
    )
    return f"{header}\n{format_perfume_list(items)}"


def ai_rewrite(text):
    return text
