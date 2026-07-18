import os
import re
from html import escape

for _k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "ALL_PROXY", "all_proxy"):
    _v = os.environ.get(_k)
    if _v is not None and not _v.strip():
        os.environ.pop(_k, None)

import streamlit as st
from dotenv import load_dotenv

load_dotenv()

from perfume_engine import format_price, get_vector_store, recommend_items  # noqa: E402

SITE_BASE_URL = os.getenv("SITE_BASE_URL", "https://khalifechi.com").strip().rstrip("/")


def _normalize_digits(text: str) -> str:
    """Convert Persian/Arabic digits to ASCII."""
    table = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
    return (text or "").translate(table)


def parse_budget_millions(text: str):
    """Parse budget tomans from natural Persian (میلیون = money)."""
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

EXAMPLES = [
    ("بهار + وانیل · تا ۲۰ میلیون", "سلام، یک عطر برای فصل بهار می‌خوام که طعم وانیل بده و بودجه‌م بیشتر از ۲۰ میلیون نیست"),
    ("زمستانی · لباس مشکی · تا ۲۵ میلیون", "عطر مردانه برای ست زمستونی، لباس مشکی می‌پوشم، تا ۲۵ میلیون"),
    ("تابستانی محل کار · تا ۸ میلیون", "عطر خنک تابستونی برای محل کار، بودجه حدود ۸ میلیون تومان"),
    ("زنانه مهمانی · تا ۱۵ میلیون", "عطر زنانه گل‌دار برای مهمانی شب، تا ۱۵ میلیون"),
]

st.set_page_config(
    page_title="خلیفه‌چی | مشاور عطر",
    page_icon=None,
    layout="wide",
    initial_sidebar_state="collapsed",
)

st.markdown(
    """
<style>
@import url('https://fonts.googleapis.com/css2?family=Vazirmatn:wght@300;400;500;600;700;800&display=swap');

:root {
  --ink: #14201c;
  --muted: #66756d;
  --fog: #eef3ef;
  --panel: rgba(255, 252, 247, 0.88);
  --line: rgba(20, 32, 28, 0.1);
  --accent: #0b5a4a;
  --accent-2: #1a7a64;
  --gold: #b08a3c;
  --shadow: 0 18px 50px rgba(12, 28, 22, 0.12);
}

html, body, [class*="css"], .stApp, .block-container, .stMarkdown, .stMarkdown p {
  font-family: 'Vazirmatn', sans-serif !important;
  direction: rtl !important;
  text-align: right !important;
}

.stApp {
  background:
    radial-gradient(900px 520px at 12% -8%, rgba(26, 122, 100, 0.22), transparent 60%),
    radial-gradient(800px 480px at 100% 0%, rgba(176, 138, 60, 0.16), transparent 55%),
    linear-gradient(165deg, #f4f7f4 0%, #e8eee9 45%, #f7f3ea 100%);
  color: var(--ink);
}

.block-container {
  padding-top: 1.4rem !important;
  padding-bottom: 3rem !important;
  max-width: 1080px !important;
}

#MainMenu, footer, header { visibility: hidden; }

.hero {
  position: relative;
  overflow: hidden;
  border-radius: 24px;
  padding: 2rem 2.1rem 1.85rem;
  margin-bottom: 1.25rem;
  background: linear-gradient(135deg, #0b5a4a 0%, #0f4f42 55%, #163d36 100%);
  color: #f7faf8;
  box-shadow: var(--shadow);
  animation: rise 0.7s ease-out both;
  text-align: right;
}

.hero * {
  font-family: 'Vazirmatn', sans-serif !important;
}

.hero-inner {
  position: relative;
  z-index: 1;
  max-width: 36rem;
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 0;
}

.brand {
  font-size: clamp(2.2rem, 5vw, 2.85rem);
  font-weight: 800;
  margin: 0;
  line-height: 1.15;
  color: #fff;
}

.hero-rule {
  width: 3rem;
  height: 2px;
  margin: 0.85rem 0 0.9rem;
  background: rgba(255, 255, 255, 0.45);
  border-radius: 2px;
}

.hero-lead {
  margin: 0 !important;
  font-size: 1.05rem !important;
  font-weight: 600 !important;
  color: #fff !important;
  line-height: 1.5 !important;
}

.hero-sub {
  margin: 0.45rem 0 0 !important;
  font-size: 0.92rem !important;
  line-height: 1.85 !important;
  color: rgba(247, 250, 248, 0.78) !important;
  font-weight: 400 !important;
}

.hero-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 0.45rem;
  margin-top: 1.15rem;
}

.hero-tag {
  font-size: 0.78rem;
  font-weight: 500;
  color: rgba(255, 255, 255, 0.92);
  background: rgba(255, 255, 255, 0.1);
  border: 1px solid rgba(255, 255, 255, 0.22);
  border-radius: 999px;
  padding: 0.32rem 0.8rem;
}

.budget-sync {
  background: rgba(11, 90, 74, 0.07);
  border: 1px solid rgba(11, 90, 74, 0.12);
  border-radius: 14px;
  padding: 0.85rem 1rem;
  color: var(--ink);
  font-size: 0.9rem;
  line-height: 1.7;
  min-height: 3.4rem;
  display: flex;
  align-items: center;
}

.budget-sync strong {
  color: var(--accent);
  margin-left: 0.25rem;
}

.panel {
  background: #fffdf9;
  border: 1px solid var(--line);
  border-radius: 24px;
  padding: 1.5rem 1.55rem 1.55rem;
  box-shadow: var(--shadow);
  animation: rise 0.85s ease-out both;
  direction: rtl !important;
  text-align: right !important;
  unicode-bidi: embed;
}

.panel,
.panel p,
.panel div,
.panel span {
  direction: rtl !important;
  text-align: right !important;
  font-family: 'Vazirmatn', sans-serif !important;
}

.panel-title {
  margin: 0;
  font-size: 1.15rem;
  font-weight: 700;
  color: var(--ink);
  text-align: right !important;
}

.panel-rule {
  width: 2.5rem;
  height: 2px;
  margin: 0.65rem 0 0.7rem 0 !important;
  margin-inline-start: 0 !important;
  margin-inline-end: auto !important;
  background: var(--accent);
  border-radius: 2px;
  opacity: 0.55;
  display: block;
}

.hint,
.section-label {
  text-align: right !important;
  direction: rtl !important;
}

.hint {
  color: var(--muted);
  font-size: 0.88rem;
  margin: 0 0 1rem;
  line-height: 1.7;
}

.section-label {
  margin: 0 0 0.55rem;
  font-size: 0.8rem;
  font-weight: 600;
  color: var(--muted);
}

.form-gap {
  height: 1rem;
}

/* Streamlit markdown wrappers sometimes force LTR */
div[data-testid="stMarkdownContainer"],
div[data-testid="stMarkdownContainer"] p,
div[data-testid="stVerticalBlock"] {
  direction: rtl !important;
  text-align: right !important;
}

.perfume-card {
  background: #fffdf9;
  border: 1px solid var(--line);
  border-radius: 20px;
  padding: 1.15rem 1.2rem 1.2rem;
  height: 100%;
  transition: transform 0.25s ease, box-shadow 0.25s ease;
  animation: rise 0.55s ease-out both;
}

.perfume-card:hover {
  transform: translateY(-4px);
  box-shadow: 0 16px 36px rgba(12, 28, 22, 0.12);
}

.perfume-card .rank {
  display: inline-block;
  font-size: 0.78rem;
  font-weight: 700;
  color: var(--accent);
  background: rgba(11, 90, 74, 0.1);
  padding: 0.2rem 0.55rem;
  border-radius: 999px;
  margin-bottom: 0.55rem;
}

.perfume-card h3 {
  font-family: 'Vazirmatn', sans-serif;
  font-size: 1.15rem;
  margin: 0 0 0.45rem;
  line-height: 1.45;
  color: var(--ink);
}

.perfume-card .why {
  color: var(--muted);
  font-size: 0.9rem;
  line-height: 1.7;
  margin: 0 0 0.75rem;
  min-height: 2.8em;
}

.meta-row {
  display: flex;
  flex-wrap: wrap;
  gap: 0.45rem;
  margin-bottom: 0.85rem;
}

.chip {
  font-size: 0.82rem;
  background: var(--fog);
  color: var(--ink);
  border-radius: 999px;
  padding: 0.28rem 0.7rem;
}

.chip.price {
  background: rgba(176, 138, 60, 0.15);
  color: #6e5420;
  font-weight: 700;
}

.perfume-card a {
  display: inline-block;
  color: #fff;
  background: var(--accent);
  text-decoration: none;
  border-radius: 12px;
  padding: 0.55rem 0.95rem;
  font-weight: 600;
  font-size: 0.9rem;
}

.perfume-card a:hover { background: var(--accent-2); }

.summary {
  background: #fffdf9;
  border: 1px solid var(--line);
  border-radius: 16px;
  padding: 1rem 1.15rem;
  margin: 1.1rem 0;
  color: var(--ink);
  font-size: 0.95rem;
  line-height: 1.8;
  animation: rise 0.5s ease-out both;
  font-family: 'Vazirmatn', sans-serif;
}

@keyframes rise {
  from { opacity: 0; transform: translateY(12px); }
  to { opacity: 1; transform: translateY(0); }
}

.stTextArea textarea {
  background: #fff !important;
  border-radius: 14px !important;
  border: 1px solid var(--line) !important;
  min-height: 130px !important;
  font-size: 0.98rem !important;
  line-height: 1.85 !important;
  font-family: 'Vazirmatn', sans-serif !important;
  padding: 0.9rem 1rem !important;
}

.stButton > button {
  background: var(--accent) !important;
  color: #fff !important;
  border: none !important;
  border-radius: 12px !important;
  font-weight: 700 !important;
  font-family: 'Vazirmatn', sans-serif !important;
  padding: 0.8rem 1.2rem !important;
  width: 100%;
  transition: background 0.2s ease !important;
}

.stButton > button:hover {
  background: var(--accent-2) !important;
  transform: none !important;
}

/* example chips */
div[data-testid="stHorizontalBlock"] button {
  background: #f4f7f5 !important;
  color: var(--ink) !important;
  border: 1px solid var(--line) !important;
  font-weight: 500 !important;
  font-size: 0.8rem !important;
  font-family: 'Vazirmatn', sans-serif !important;
  padding: 0.55rem 0.75rem !important;
  border-radius: 10px !important;
  white-space: normal !important;
  line-height: 1.55 !important;
  height: auto !important;
  min-height: 2.6rem;
}

div[data-testid="stHorizontalBlock"] button:hover {
  background: rgba(11, 90, 74, 0.08) !important;
  border-color: rgba(11, 90, 74, 0.28) !important;
  color: var(--accent) !important;
  transform: none !important;
}

div[data-testid="stSlider"] label,
div[data-testid="stMarkdownContainer"] p,
.stCaption {
  font-family: 'Vazirmatn', sans-serif !important;
}
</style>
""",
    unsafe_allow_html=True,
)


@st.cache_resource(show_spinner=False)
def warm_rag():
    return get_vector_store()


with st.spinner("در حال آماده‌سازی مشاور عطر خلیفه‌چی..."):
    warm_rag()

if "query" not in st.session_state:
    st.session_state.query = ""
if "budget_m" not in st.session_state:
    st.session_state.budget_m = 20.0

st.markdown(
    """
<div class="hero">
  <div class="hero-inner">
    <p class="brand">خلیفه‌چی</p>
    <div class="hero-rule"></div>
    <p class="hero-lead">مشاور هوشمند عطر</p>
    <p class="hero-sub">نیازت را مثل حرف زدن عادی بنویس؛ عطر مناسب را برات پیدا می‌کنم.</p>
    <div class="hero-tags">
      <span class="hero-tag">فصل و موقعیت</span>
      <span class="hero-tag">رایحه و نت</span>
      <span class="hero-tag">بودجه</span>
    </div>
  </div>
</div>
""",
    unsafe_allow_html=True,
)

st.markdown(
    """
<div class="panel" style="direction:rtl;text-align:right;">
  <p class="panel-title" style="text-align:right;direction:rtl;margin:0;">نیازت را بنویس</p>
  <div class="panel-rule" style="margin:0.65rem 0 0.7rem 0;"></div>
  <p class="hint" style="text-align:right;direction:rtl;">فصل، رایحه، رنگ لباس و بودجه را آزادانه بگو.</p>
  <p class="section-label" style="text-align:right;direction:rtl;">نمونه‌های آماده</p>
</div>
""",
    unsafe_allow_html=True,
)

# keep visual continuity: examples sit just under the intro (panel closed above to avoid nested issues)
ex_cols = st.columns(2)
for i, (label, full) in enumerate(EXAMPLES):
    with ex_cols[i % 2]:
        if st.button(label, key=f"ex_{i}", use_container_width=True):
            st.session_state.query = full
            parsed = parse_budget_millions(full)
            if parsed:
                st.session_state.budget_m = float(max(1, min(80, parsed // 1_000_000)))
            st.rerun()

st.markdown('<div class="form-gap"></div>', unsafe_allow_html=True)
st.markdown(
    '<p class="section-label" style="text-align:right;direction:rtl;">متن درخواست</p>',
    unsafe_allow_html=True,
)

query = st.text_area(
    "پیام مشتری",
    key="query",
    height=140,
    label_visibility="collapsed",
    placeholder="مثلاً: عطر مردانه زمستونی، لباس مشکی، رایحه گرم، تا ۲۵ میلیون",
)

parsed_from_text = parse_budget_millions(st.session_state.query or "")
if parsed_from_text:
    synced = float(max(1, min(80, round(parsed_from_text / 1_000_000))))
    if abs(float(st.session_state.budget_m) - synced) >= 0.5:
        st.session_state.budget_m = synced

st.markdown('<div class="form-gap"></div>', unsafe_allow_html=True)
st.markdown(
    '<p class="section-label" style="text-align:right;direction:rtl;">سقف بودجه</p>',
    unsafe_allow_html=True,
)

c1, c2 = st.columns([1.35, 1], gap="medium")
with c1:
    budget_fallback = st.slider(
        "سقف بودجه (میلیون تومان)",
        min_value=1.0,
        max_value=80.0,
        step=1.0,
        key="budget_m",
        label_visibility="collapsed",
    )
with c2:
    from_text = parsed_from_text is not None
    label = "از متن" if from_text else "از اسلایدر"
    st.markdown(
        f'<div class="budget-sync"><span><strong>{label}</strong>'
        f"{format_price(budget_fallback * 1_000_000)} تومان</span></div>",
        unsafe_allow_html=True,
    )

st.markdown('<div class="form-gap"></div>', unsafe_allow_html=True)
go = st.button("پیشنهادهای مناسب من", type="primary", use_container_width=True)

if go:
    text = (st.session_state.query or "").strip()
    if not text:
        st.warning("اول توصیف عطر مورد نظرت را بنویس.")
    else:
        budget = parse_budget_millions(text) or int(budget_fallback * 1_000_000)
        with st.spinner("دارم بین عطرها بر اساس توصیف و بودجه می‌گردم..."):
            used_budget, items = recommend_items(text, budget=budget, limit=10)

        if not items:
            st.error("چیزی در این محدوده پیدا نشد. بودجه را کمی بالاتر ببر یا توصیف را عوض کن.")
        else:
            summary_q = escape(text[:90] + ("…" if len(text) > 90 else ""))
            st.markdown(
                f"""
<div class="summary">
  برای «{summary_q}» — سقف بودجه
  <strong>{format_price(used_budget)} تومان</strong> —
  <strong>{len(items)}</strong> پیشنهاد متناسب با توصیف + قیمت.
</div>
""",
                unsafe_allow_html=True,
            )

            rows = [items[i : i + 2] for i in range(0, len(items), 2)]
            delay = 0
            for row in rows:
                cols = st.columns(2)
                for col, item in zip(cols, row):
                    delay += 1
                    with col:
                        name = escape(item.get("name", ""))
                        why = escape(item.get("why") or "متناسب با توصیف شما")
                        vol = item.get("volume", 0)
                        price = item.get("price", 0)
                        link = escape(item.get("link") or SITE_BASE_URL, quote=True)
                        note_hits = item.get("note_hits") or []
                        notes_chip = ""
                        if note_hits:
                            notes_chip = (
                                '<span class="chip" style="background:rgba(11,90,74,0.12);color:#0b5a4a;font-weight:600">'
                                + escape("نت: " + "، ".join(note_hits))
                                + "</span>"
                            )
                        st.markdown(
                            f"""
<div class="perfume-card" style="animation-delay:{delay * 0.05}s">
  <div class="rank">پیشنهاد {delay}</div>
  <h3>{name}</h3>
  <p class="why">{why}</p>
  <div class="meta-row">
    <span class="chip">{vol:g} میلی‌لیتر</span>
    <span class="chip price">{format_price(price)} تومان</span>
    {notes_chip}
  </div>
  <a href="{link}" target="_blank" rel="noopener">مشاهده و خرید</a>
</div>
""",
                            unsafe_allow_html=True,
                        )
