"""Descriptive perfume advisor — mixes natural-language taste with budget."""
import os
import re
import shutil
from pathlib import Path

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

AI_API_KEY = os.getenv("AI_API_KEY", "").strip()
AI_BASE_URL = os.getenv("AI_BASE_URL", "https://openrouter.ai/api/v1").strip()
AI_MODEL = os.getenv("AI_MODEL", "openai/gpt-4o-mini").strip()

SITE_BASE_URL = os.getenv("SITE_BASE_URL", "https://khalifechi.com").strip().rstrip("/")
REBUILD_VECTORS = os.getenv("REBUILD_VECTORS", "false").strip().lower() == "true"
MIN_PERFUMES = int(os.getenv("MIN_PERFUMES", "10").strip())
USE_LOCAL_CACHE = os.getenv("USE_LOCAL_CACHE", "true").strip().lower() == "true"

CACHE_DIR = Path(__file__).resolve().parent / ".cache" / "faiss"

_vector_store = None
_embeddings = None
_llm = None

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


def parse_budget_millions(text: str):
    """Parse budget tomans from natural Persian (میلیون = money, not ml)."""
    if not text:
        return None
    t = _normalize_digits(text).replace("٬", "").replace(",", "")

    patterns = [
        r"(?:بیشتر\s*از|تا|حداکثر|کمتر\s*از|زیر|تا سقف|حدود)\s*(\d+(?:[./]\d+)?)\s*(?:میلیون|مليون|ملیون)",
        r"بودج[^\d]{0,20}(\d+(?:[./]\d+)?)\s*(?:میلیون|مليون|ملیون)",
        r"(\d+(?:[./]\d+)?)\s*(?:میلیون|مليون|ملیون)(?:\s*تومان)?",
    ]
    for pat in patterns:
        m = re.search(pat, t, flags=re.IGNORECASE)
        if m:
            return int(float(m.group(1).replace("/", ".")) * 1_000_000)

    m = re.search(r"بودج[^\d]{0,12}(\d{5,})", t)
    if m:
        return int(m.group(1))
    return None


def strip_budget_phrases(text: str) -> str:
    if not text:
        return ""
    t = text
    t = re.sub(
        r"(?:بیشتر\s*از|تا|حداکثر|کمتر\s*از|زیر|تا سقف)?\s*\d+(?:[./]\d+)?\s*(?:میلیون|مليون|ملیون)(?:\s*تومان)?",
        " ",
        t,
        flags=re.IGNORECASE,
    )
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
    except Exception as e:
        print(f"note catalog load failed: {e}")
        _note_catalog_cache = []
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
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        store.save_local(str(CACHE_DIR))
        print(f"Saved FAISS cache ({len(docs)} docs) -> {CACHE_DIR}")
    return store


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
    if _vector_store is not None:
        return _vector_store
    from langchain_community.vectorstores import FAISS

    if REBUILD_VECTORS and CACHE_DIR.exists():
        shutil.rmtree(CACHE_DIR)
    if USE_LOCAL_CACHE and CACHE_DIR.exists() and any(CACHE_DIR.iterdir()):
        print(f"Loading FAISS cache from {CACHE_DIR}")
        _vector_store = FAISS.load_local(
            str(CACHE_DIR),
            _get_embeddings(),
            allow_dangerous_deserialization=True,
        )
    else:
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
    need = max(int(limit or MIN_PERFUMES), 10)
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
    except Exception as e:
        print(f"semantic recommend failed: {e}")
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
