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

from perfume_engine import (  # noqa: E402
    find_by_scent_description,
    find_similar_items,
    format_price,
    get_vector_store,
    recommend_items,
)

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
  margin-bottom: 0.35rem;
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

.section-gap {
  height: 1.15rem;
}

/* Collapsible colored windows (custom, not st.expander) */
.win-shell {
  border-radius: 22px;
  overflow: hidden;
  box-shadow: var(--shadow);
  margin-bottom: 0.35rem;
  animation: rise 0.75s ease-out both;
}

.win-shell.win-green {
  border: 2px solid #0b5a4a;
  background: linear-gradient(180deg, #e8f6f1 0%, #f4fbf8 55%, #ffffff 100%);
}

.win-shell.win-red {
  border: 2px solid #9b2c2c;
  background: linear-gradient(180deg, #fdecec 0%, #fff6f6 55%, #ffffff 100%);
}

.win-shell.win-blue {
  border: 2px solid #1e4d8c;
  background: linear-gradient(180deg, #e8f0fb 0%, #f4f8fd 55%, #ffffff 100%);
}

.win-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.75rem;
  padding: 1rem 1.2rem;
  color: #fff;
  direction: rtl;
}

.win-head.win-green {
  background: linear-gradient(135deg, #0b5a4a 0%, #14856c 100%);
}

.win-head.win-red {
  background: linear-gradient(135deg, #8f1f1f 0%, #c43c3c 100%);
}

.win-head.win-blue {
  background: linear-gradient(135deg, #163a6b 0%, #2a6fbf 100%);
}

.win-head-text {
  display: flex;
  flex-direction: column;
  gap: 0.2rem;
  text-align: right;
}

.win-head-title {
  font-size: 1.1rem;
  font-weight: 800;
  margin: 0;
  color: #fff;
}

.win-head-sub {
  font-size: 0.82rem;
  font-weight: 400;
  margin: 0;
  color: rgba(255, 255, 255, 0.85);
}

.win-head-chevron {
  font-size: 1.1rem;
  font-weight: 700;
  opacity: 0.95;
  min-width: 1.5rem;
  text-align: center;
}

.win-body-pad {
  padding: 0.85rem 1.15rem 0.25rem;
}

.win-shell.win-green .section-label { color: #2f6b5a; }
.win-shell.win-red .section-label { color: #8a3030; }
.win-shell.win-blue .section-label { color: #2f5080; }

.win-shell.win-green .hint { color: #3d6b5c; }
.win-shell.win-red .hint { color: #8a4545; }
.win-shell.win-blue .hint { color: #3d5a80; }

.summary.summary-desc {
  background: rgba(11, 90, 74, 0.08);
  border-color: rgba(11, 90, 74, 0.2);
}

.summary.summary-sim {
  background: rgba(155, 44, 44, 0.08);
  border-color: rgba(155, 44, 44, 0.2);
}

.summary.summary-scent {
  background: rgba(30, 77, 140, 0.08);
  border-color: rgba(30, 77, 140, 0.2);
}

.picked-card {
  background: rgba(155, 44, 44, 0.08);
  border: 1px solid rgba(155, 44, 44, 0.22);
  border-radius: 14px;
  padding: 0.85rem 1rem;
  margin: 0.5rem 0 0.85rem;
  color: var(--ink);
  font-size: 0.95rem;
  line-height: 1.7;
}

.picked-card strong {
  color: #9b2c2c;
}

/* VS comparison cards */
.vs-card {
  background: #fffdf9;
  border: 1px solid rgba(155, 44, 44, 0.22);
  border-radius: 20px;
  padding: 1.1rem 1.15rem 1.2rem;
  margin: 0.85rem 0;
  box-shadow: 0 10px 28px rgba(12, 28, 22, 0.08);
  animation: rise 0.5s ease-out both;
  direction: rtl;
  text-align: right;
}

.vs-rank {
  display: inline-block;
  font-size: 0.8rem;
  font-weight: 700;
  color: #9b2c2c;
  background: rgba(155, 44, 44, 0.1);
  padding: 0.25rem 0.7rem;
  border-radius: 999px;
  margin-bottom: 0.85rem;
}

.vs-grid {
  display: grid;
  grid-template-columns: 1fr auto 1fr;
  gap: 0.75rem;
  align-items: stretch;
}

@media (max-width: 760px) {
  .vs-grid {
    grid-template-columns: 1fr;
  }
  .vs-mid {
    padding: 0.35rem 0 !important;
  }
}

.vs-side {
  border-radius: 14px;
  padding: 0.85rem 0.9rem;
  border: 1px solid var(--line);
}

.vs-side.vs-seed {
  background: rgba(11, 90, 74, 0.06);
  border-color: rgba(11, 90, 74, 0.18);
}

.vs-side.vs-cand {
  background: rgba(155, 44, 44, 0.06);
  border-color: rgba(155, 44, 44, 0.18);
}

.vs-label {
  font-size: 0.75rem;
  font-weight: 700;
  color: var(--muted);
  margin-bottom: 0.35rem;
}

.vs-side h4 {
  margin: 0 0 0.65rem;
  font-size: 1.02rem;
  line-height: 1.45;
  color: var(--ink);
  font-family: 'Vazirmatn', sans-serif;
}

.vs-row {
  display: flex;
  flex-direction: column;
  gap: 0.15rem;
  margin-bottom: 0.55rem;
  font-size: 0.86rem;
  line-height: 1.65;
}

.vs-row span {
  color: var(--muted);
  font-size: 0.78rem;
  font-weight: 600;
}

.vs-row b {
  color: var(--ink);
  font-weight: 600;
}

.vs-mid {
  display: flex;
  align-items: center;
  justify-content: center;
  font-weight: 800;
  font-size: 1.05rem;
  color: #9b2c2c;
  padding: 0 0.2rem;
}

.vs-shared {
  margin-top: 0.85rem;
  padding: 0.75rem 0.9rem;
  border-radius: 12px;
  background: rgba(176, 138, 60, 0.12);
  border: 1px solid rgba(176, 138, 60, 0.25);
  font-size: 0.88rem;
  line-height: 1.75;
  color: var(--ink);
}

.vs-shared strong {
  color: #8a6420;
}

.vs-actions {
  margin-top: 0.85rem;
}

.vs-actions a {
  display: inline-block;
  color: #fff;
  background: var(--accent);
  text-decoration: none;
  border-radius: 12px;
  padding: 0.55rem 0.95rem;
  font-weight: 600;
  font-size: 0.9rem;
}

.vs-actions a:hover { background: var(--accent-2); }

/* Toggle buttons under window headers */
div[data-testid="stElementContainer"]:has(#tog-green) + div button {
  background: #0b5a4a !important;
  color: #fff !important;
  border: 2px solid #0b5a4a !important;
  border-radius: 0 0 14px 14px !important;
  margin-top: -0.35rem !important;
  margin-bottom: 1rem !important;
  font-weight: 700 !important;
}

div[data-testid="stElementContainer"]:has(#tog-red) + div button {
  background: #9b2c2c !important;
  color: #fff !important;
  border: 2px solid #9b2c2c !important;
  border-radius: 0 0 14px 14px !important;
  margin-top: -0.35rem !important;
  margin-bottom: 1rem !important;
  font-weight: 700 !important;
}

div[data-testid="stElementContainer"]:has(#tog-blue) + div button {
  background: #1e4d8c !important;
  color: #fff !important;
  border: 2px solid #1e4d8c !important;
  border-radius: 0 0 14px 14px !important;
  margin-top: -0.35rem !important;
  margin-bottom: 1rem !important;
  font-weight: 700 !important;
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

/* example / match chips — keep primary CTAs green */
div[data-testid="stHorizontalBlock"] button[kind="secondary"],
div[data-testid="stHorizontalBlock"] button[data-testid="baseButton-secondary"],
div[data-testid="stHorizontalBlock"] button[data-testid="stBaseButton-secondary"] {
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

div[data-testid="stHorizontalBlock"] button[kind="secondary"]:hover,
div[data-testid="stHorizontalBlock"] button[data-testid="baseButton-secondary"]:hover,
div[data-testid="stHorizontalBlock"] button[data-testid="stBaseButton-secondary"]:hover {
  background: rgba(11, 90, 74, 0.08) !important;
  border-color: rgba(11, 90, 74, 0.28) !important;
  color: var(--accent) !important;
  transform: none !important;
}

div[data-testid="stSlider"] label,
div[data-testid="stNumberInput"] label,
div[data-testid="stSelectbox"] label,
div[data-testid="stTextInput"] label,
div[data-testid="stMarkdownContainer"] p,
.stCaption {
  font-family: 'Vazirmatn', sans-serif !important;
}

div[data-testid="stTextInput"] input,
div[data-testid="stNumberInput"] input {
  background: #fff !important;
  color: var(--ink) !important;
  border: 1px solid var(--line) !important;
  border-radius: 12px !important;
  font-family: 'Vazirmatn', sans-serif !important;
}

.pick-hint {
  color: var(--muted);
  font-size: 0.86rem;
  margin: 0.35rem 0 0.75rem;
  line-height: 1.6;
}

.match-meta {
  color: var(--muted);
  font-size: 0.8rem;
  margin: 0 0 0.55rem;
}
</style>
""",
    unsafe_allow_html=True,
)


@st.cache_resource(show_spinner=False)
def warm_rag():
    return get_vector_store()


@st.cache_data(show_spinner=False, ttl=600)
def load_perfume_catalog():
    from db import fetch_perfume_catalog

    return fetch_perfume_catalog()


def render_perfume_cards(items, rank_prefix="پیشنهاد"):
    rows = [items[i : i + 2] for i in range(0, len(items), 2)]
    delay = 0
    for row in rows:
        cols = st.columns(2)
        for col, item in zip(cols, row):
            delay += 1
            with col:
                name = escape(item.get("name", ""))
                why = escape(item.get("why") or "متناسب با انتخاب شما")
                vol = item.get("volume", 0)
                price = item.get("price", 0)
                link = escape(item.get("link") or SITE_BASE_URL, quote=True)
                note_hits = item.get("note_hits") or []
                sim_pct = item.get("sim_pct")
                if sim_pct is None:
                    sim_pct = item.get("similarity_pct")
                chips = [
                    f'<span class="chip">{vol:g} میلی‌لیتر</span>',
                    f'<span class="chip price">{format_price(price)} تومان</span>',
                ]
                if sim_pct is not None:
                    chips.append(
                        '<span class="chip" style="background:rgba(155,44,44,0.12);color:#9b2c2c;font-weight:700">'
                        + escape(f"شباهت {int(sim_pct)}٪")
                        + "</span>"
                    )
                if note_hits:
                    chips.append(
                        '<span class="chip" style="background:rgba(11,90,74,0.12);color:#0b5a4a;font-weight:600">'
                        + escape("نت مشترک: " + "، ".join(note_hits[:4]))
                        + "</span>"
                    )
                st.markdown(
                    f"""
<div class="perfume-card" style="animation-delay:{delay * 0.05}s">
  <div class="rank">{rank_prefix} {delay}</div>
  <h3>{name}</h3>
  <p class="why">{why}</p>
  <div class="meta-row">
    {"".join(chips)}
  </div>
  <a href="{link}" target="_blank" rel="noopener">مشاهده و خرید</a>
</div>
""",
                    unsafe_allow_html=True,
                )


def _split_accords(blob: str, limit: int = 5):
    return [a.strip() for a in (blob or "").split(" | ") if a.strip()][:limit]


def _split_notes(blob: str, limit: int = 6):
    out = []
    for part in (blob or "").split(" | "):
        part = part.strip()
        if not part:
            continue
        if ":" in part:
            typ, name = part.split(":", 1)
            typ = typ.strip()
            name = name.strip()
            out.append(f"{name} ({typ})" if typ else name)
        else:
            out.append(part)
        if len(out) >= limit:
            break
    return out


def _scent_type_label(accords_blob: str) -> str:
    tops = _split_accords(accords_blob, 3)
    return "، ".join(tops) if tops else "نامشخص"


def render_vs_comparisons(seed: dict, items: list):
    """Render clear seed VS candidate comparison cards (scent type, accords, notes)."""
    seed_name = seed.get("name") or "عطر مرجع"
    seed_accords = seed.get("accords") or ""
    seed_notes = seed.get("notes") or ""
    seed_type = _scent_type_label(seed_accords)
    seed_accord_txt = "، ".join(_split_accords(seed_accords, 5)) or "—"
    seed_note_txt = "، ".join(_split_notes(seed_notes, 6)) or "—"

    for i, item in enumerate(items, start=1):
        cand_name = item.get("name") or ""
        cand_accords = item.get("accords") or ""
        cand_notes = item.get("notes") or ""
        cand_type = _scent_type_label(cand_accords)
        cand_accord_txt = "، ".join(_split_accords(cand_accords, 5)) or "—"
        cand_note_txt = "، ".join(_split_notes(cand_notes, 6)) or "—"
        shared_accords = item.get("shared_accords") or []
        shared_notes = item.get("note_hits") or []
        sim_pct = item.get("sim_pct")
        if sim_pct is None:
            sim_pct = item.get("similarity_pct", 0)
        vol = item.get("volume", 0)
        price = item.get("price", 0)
        link = escape(item.get("link") or SITE_BASE_URL, quote=True)

        shared_bits = []
        if shared_accords:
            shared_bits.append("آکورد مشترک: " + "، ".join(shared_accords[:5]))
        if shared_notes:
            shared_bits.append("نت مشترک: " + "، ".join(shared_notes[:6]))
        if not shared_bits:
            shared_bits.append("شباهت بیشتر از نظر حس کلی رایحه و توصیف معنایی")
        shared_txt = " | ".join(shared_bits)

        st.markdown(
            f"""
<div class="vs-card" style="animation-delay:{i * 0.04}s">
  <div class="vs-rank">مقایسه {i} — شباهت {int(sim_pct)}٪</div>
  <div class="vs-grid">
    <div class="vs-side vs-seed">
      <div class="vs-label">عطر مرجع</div>
      <h4>{escape(seed_name)}</h4>
      <div class="vs-row"><span>نوع / حس رایحه</span><b>{escape(seed_type)}</b></div>
      <div class="vs-row"><span>آکوردها (بو)</span><b>{escape(seed_accord_txt)}</b></div>
      <div class="vs-row"><span>نت‌ها</span><b>{escape(seed_note_txt)}</b></div>
    </div>
    <div class="vs-mid">VS</div>
    <div class="vs-side vs-cand">
      <div class="vs-label">عطر مشابه</div>
      <h4>{escape(cand_name)}</h4>
      <div class="vs-row"><span>نوع / حس رایحه</span><b>{escape(cand_type)}</b></div>
      <div class="vs-row"><span>آکوردها (بو)</span><b>{escape(cand_accord_txt)}</b></div>
      <div class="vs-row"><span>نت‌ها</span><b>{escape(cand_note_txt)}</b></div>
      <div class="vs-row"><span>حجم / قیمت</span><b>{vol:g} میلی‌لیتر — {format_price(price)} تومان</b></div>
    </div>
  </div>
  <div class="vs-shared"><strong>نقاط مشترک:</strong> {escape(shared_txt)}</div>
  <div class="vs-actions">
    <a href="{link}" target="_blank" rel="noopener">مشاهده و خرید عطر مشابه</a>
  </div>
</div>
""",
            unsafe_allow_html=True,
        )


def _rank_perfume_matches(catalog, needle: str, limit: int = 12):
    """Rank catalog matches for typed search (starts-with first)."""
    q = (needle or "").strip().lower()
    if len(q) < 2:
        return []
    scored = []
    for p in catalog:
        name = p.get("name") or ""
        low = name.lower()
        if q not in low:
            continue
        if low.startswith(q):
            rank = 0
        elif f" {q}" in low or f"-{q}" in low:
            rank = 1
        else:
            rank = 2
        scored.append((rank, len(low), name, p))
    scored.sort(key=lambda x: (x[0], x[1], x[2]))
    return [item[3] for item in scored[:limit]]


def window_open(theme: str, title: str, subtitle: str, state_key: str, default: bool = True) -> bool:
    """Colored collapsible window header + toggle. Returns whether body is open."""
    if state_key not in st.session_state:
        st.session_state[state_key] = default
    is_open = bool(st.session_state[state_key])
    chevron = "▾" if is_open else "▸"
    st.markdown(
        f"""
<div class="win-shell win-{theme}">
  <div class="win-head win-{theme}">
    <div class="win-head-text">
      <p class="win-head-title">{escape(title)}</p>
      <p class="win-head-sub">{escape(subtitle)}</p>
    </div>
    <div class="win-head-chevron">{chevron}</div>
  </div>
</div>
""",
        unsafe_allow_html=True,
    )
    st.markdown(f'<div id="tog-{theme}" style="display:none"></div>', unsafe_allow_html=True)
    toggle_label = "بستن این بخش" if is_open else "باز کردن این بخش"
    if st.button(toggle_label, key=f"toggle_{state_key}", use_container_width=True):
        st.session_state[state_key] = not is_open
        st.rerun()
    return bool(st.session_state[state_key])


with st.spinner("در حال آماده‌سازی مشاور عطر خلیفه‌چی..."):
    warm_rag()

if "query" not in st.session_state:
    st.session_state.query = ""
if "budget_m" not in st.session_state:
    st.session_state.budget_m = 20.0
if "desc_results" not in st.session_state:
    st.session_state.desc_results = None
if "similar_results" not in st.session_state:
    st.session_state.similar_results = None
if "scent_results" not in st.session_state:
    st.session_state.scent_results = None
if "picked_perfume" not in st.session_state:
    st.session_state.picked_perfume = None
if "scent_desc" not in st.session_state:
    st.session_state.scent_desc = ""

st.markdown(
    """
<div class="hero">
  <div class="hero-inner">
    <p class="brand">خلیفه‌چی</p>
    <div class="hero-rule"></div>
    <p class="hero-lead">مشاور هوشمند عطر</p>
    <p class="hero-sub">سه روش برای پیدا کردن عطر: نیاز، انتخاب از لیست، یا توصیف رایحه.</p>
    <div class="hero-tags">
      <span class="hero-tag">جستجوی توصیفی</span>
      <span class="hero-tag">عطرهای مشابه</span>
      <span class="hero-tag">جستجو با توصیف</span>
    </div>
  </div>
</div>
""",
    unsafe_allow_html=True,
)

# ---------------------------------------------------------------------------
# Section 1 — descriptive search (green)
# ---------------------------------------------------------------------------
if window_open(
    "green",
    "جستجوی توصیفی",
    "نیازت را بنویس؛ با بودجه و رایحه پیشنهاد می‌دهم",
    "win_desc_open",
    default=True,
):
    st.markdown(
        '<p class="hint">فصل، رایحه، رنگ لباس و بودجه را آزادانه بگو.</p>',
        unsafe_allow_html=True,
    )
    st.markdown('<p class="section-label">نمونه‌های آماده</p>', unsafe_allow_html=True)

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
    st.markdown('<p class="section-label">متن درخواست</p>', unsafe_allow_html=True)
    st.text_area(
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
    st.markdown('<p class="section-label">سقف بودجه</p>', unsafe_allow_html=True)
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
    lim_col, btn_col = st.columns([1, 2], gap="medium")
    with lim_col:
        st.markdown('<p class="section-label">تعداد</p>', unsafe_allow_html=True)
        desc_limit = st.number_input(
            "تعداد پیشنهادهای توصیفی",
            min_value=3,
            max_value=20,
            value=10,
            step=1,
            key="desc_limit",
            label_visibility="collapsed",
        )
    with btn_col:
        st.markdown('<p class="section-label">&nbsp;</p>', unsafe_allow_html=True)
        go_desc = st.button(
            "پیشنهادهای مناسب من",
            type="primary",
            use_container_width=True,
            key="go_desc",
        )

    if go_desc:
        text = (st.session_state.query or "").strip()
        if not text:
            st.warning("اول توصیف عطر مورد نظرت را بنویس.")
            st.session_state.desc_results = None
        else:
            budget = parse_budget_millions(text) or int(budget_fallback * 1_000_000)
            with st.spinner("دارم بین عطرها بر اساس توصیف و بودجه می‌گردم..."):
                used_budget, items = recommend_items(text, budget=budget, limit=int(desc_limit))
            if not items:
                st.error("چیزی در این محدوده پیدا نشد. بودجه را کمی بالاتر ببر یا توصیف را عوض کن.")
                st.session_state.desc_results = None
            else:
                st.session_state.desc_results = {
                    "text": text,
                    "budget": used_budget,
                    "items": items,
                }

    if st.session_state.desc_results:
        payload = st.session_state.desc_results
        summary_q = escape(payload["text"][:90] + ("…" if len(payload["text"]) > 90 else ""))
        st.markdown(
            f"""
<div class="summary summary-desc">
  برای «{summary_q}» — سقف بودجه
  <strong>{format_price(payload["budget"])} تومان</strong> —
  <strong>{len(payload["items"])}</strong> پیشنهاد متناسب با توصیف + قیمت.
</div>
""",
            unsafe_allow_html=True,
        )
        render_perfume_cards(payload["items"], rank_prefix="پیشنهاد")

st.markdown('<div class="section-gap"></div>', unsafe_allow_html=True)

# ---------------------------------------------------------------------------
# Section 2 — similar by perfume name (red)
# ---------------------------------------------------------------------------
if window_open(
    "red",
    "عطرهای مشابه",
    "نام یک عطر را بده؛ نزدیک‌ترین‌ها را با لینک و توضیح شباهت می‌آورم",
    "win_sim_open",
    default=False,
):
    st.markdown(
        '<p class="hint">نام عطر مرجع را بنویس، از لیست کوتاه یکی را انتخاب کن، بعد مشابه‌ها را با مقایسه ببین.</p>',
        unsafe_allow_html=True,
    )

    catalog = load_perfume_catalog()
    st.markdown('<p class="section-label">نام عطر مرجع</p>', unsafe_allow_html=True)
    perfume_filter = st.text_input(
        "نام عطر مرجع",
        key="perfume_filter",
        label_visibility="collapsed",
        placeholder="مثلاً: Tom Ford Cafe Rose / مرسدس بنز رز",
    )

    needle = (perfume_filter or "").strip()
    matches = _rank_perfume_matches(catalog, needle, limit=20) if len(needle) >= 2 else []
    selected = None

    if len(needle) < 2:
        st.markdown(
            '<p class="pick-hint">حداقل ۲ حرف از نام عطر را بنویس.</p>',
            unsafe_allow_html=True,
        )
    elif not matches:
        st.info("عطر با این نام پیدا نشد. عبارت را دقیق‌تر بنویس.")
    else:
        id_to_name = {p["id"]: (p.get("name") or "") for p in matches}
        option_ids = list(id_to_name.keys())
        if (
            "sim_selected_id" in st.session_state
            and st.session_state.sim_selected_id not in id_to_name
        ):
            del st.session_state.sim_selected_id
        st.markdown(
            f'<p class="match-meta">{len(matches)} مورد پیدا شد — عطر مرجع را انتخاب کن</p>',
            unsafe_allow_html=True,
        )
        selected_id = st.selectbox(
            "عطر مرجع",
            options=option_ids,
            format_func=lambda pid: id_to_name.get(pid, str(pid)),
            key="sim_selected_id",
            label_visibility="collapsed",
        )
        selected = {"id": int(selected_id), "name": id_to_name[selected_id]}

    st.markdown('<div class="form-gap"></div>', unsafe_allow_html=True)
    ctrl1, ctrl2 = st.columns([1, 2], gap="medium")
    with ctrl1:
        st.markdown('<p class="section-label">تعداد نتایج نزدیک</p>', unsafe_allow_html=True)
        sim_limit = st.number_input(
            "تعداد عطرهای مشابه",
            min_value=3,
            max_value=20,
            value=10,
            step=1,
            key="sim_limit",
            label_visibility="collapsed",
        )
    with ctrl2:
        st.markdown('<p class="section-label">&nbsp;</p>', unsafe_allow_html=True)
        go_sim = st.button(
            "پیدا کردن عطرهای نزدیک + مقایسه",
            type="primary",
            use_container_width=True,
            key="go_sim",
            disabled=selected is None,
        )

    if go_sim:
        if not selected:
            st.warning("اول نام عطر را بنویس و یکی را از لیست انتخاب کن.")
            st.session_state.similar_results = None
        else:
            with st.spinner("دارم نزدیک‌ترین عطرها را پیدا می‌کنم و با هم مقایسه می‌کنم..."):
                try:
                    seed_meta, items = find_similar_items(
                        selected["id"],
                        limit=int(sim_limit),
                        seed_name_hint=selected.get("name") or "",
                    )
                except Exception as e:
                    st.error(f"خطا در دریافت نتایج: {e}")
                    seed_meta, items = None, []
            if not seed_meta:
                st.error("این عطر در فهرست پیدا نشد.")
                st.session_state.similar_results = None
            elif not items:
                st.error("عطر مشابهی پیدا نشد.")
                st.session_state.similar_results = None
            else:
                st.session_state.similar_results = {
                    "seed_name": seed_meta.get("name") or selected.get("name") or "",
                    "seed_accords": seed_meta.get("accords") or "",
                    "seed_notes": seed_meta.get("notes") or "",
                    "items": items,
                }

    if st.session_state.similar_results:
        payload = st.session_state.similar_results
        seed_name = escape(payload["seed_name"])
        st.markdown(
            f"""
<div class="summary summary-sim">
  مقایسه VS با مرجع «{seed_name}» —
  برای هر عطر، نوع رایحه / آکورد / نت را کنار هم می‌بینی + لینک خرید.
  (<strong>{len(payload["items"])}</strong> مورد نزدیک)
</div>
""",
            unsafe_allow_html=True,
        )
        render_vs_comparisons(
            {
                "name": payload["seed_name"],
                "accords": payload.get("seed_accords") or "",
                "notes": payload.get("seed_notes") or "",
            },
            payload["items"],
        )

st.markdown('<div class="section-gap"></div>', unsafe_allow_html=True)

# ---------------------------------------------------------------------------
# Section 3 — similar by scent description (blue)
# ---------------------------------------------------------------------------
if window_open(
    "blue",
    "جستجو با توصیف رایحه",
    "توصیف یک عطر یا رایحه را بنویس؛ شبیه‌ترین‌ها را با RAG می‌آورم",
    "win_scent_open",
    default=False,
):
    st.markdown(
        '<p class="hint">مثلاً نت‌ها، حس رایحه، فصل یا استایل عطری که دوست داری را بنویس.</p>',
        unsafe_allow_html=True,
    )
    st.markdown('<p class="section-label">توصیف عطر / رایحه</p>', unsafe_allow_html=True)
    st.text_area(
        "توصیف رایحه",
        key="scent_desc",
        height=140,
        label_visibility="collapsed",
        placeholder="مثلاً: عطر گرم وانیلی با نت عود و چوب صندل، حس شرقی و سنگین برای شب",
    )

    st.markdown('<div class="form-gap"></div>', unsafe_allow_html=True)
    s1, s2 = st.columns([1, 2], gap="medium")
    with s1:
        st.markdown('<p class="section-label">تعداد</p>', unsafe_allow_html=True)
        scent_limit = st.number_input(
            "تعداد نتایج توصیف",
            min_value=3,
            max_value=20,
            value=10,
            step=1,
            key="scent_limit",
            label_visibility="collapsed",
        )
    with s2:
        st.markdown('<p class="section-label">&nbsp;</p>', unsafe_allow_html=True)
        go_scent = st.button(
            "پیدا کردن عطرهای شبیه",
            type="primary",
            use_container_width=True,
            key="go_scent",
        )

    if go_scent:
        text = (st.session_state.scent_desc or "").strip()
        if not text:
            st.warning("اول توصیف رایحه را بنویس.")
            st.session_state.scent_results = None
        else:
            with st.spinner("دارم بر اساس توصیف، عطرهای شبیه را با RAG پیدا می‌کنم..."):
                items = find_by_scent_description(text, limit=int(scent_limit))
            if not items:
                st.error("چیزی شبیه این توصیف پیدا نشد. متن را کمی تغییر بده.")
                st.session_state.scent_results = None
            else:
                st.session_state.scent_results = {"text": text, "items": items}

    if st.session_state.scent_results:
        payload = st.session_state.scent_results
        summary_q = escape(payload["text"][:90] + ("…" if len(payload["text"]) > 90 else ""))
        st.markdown(
            f"""
<div class="summary summary-scent">
  برای توصیف «{summary_q}» —
  <strong>{len(payload["items"])}</strong> عطر مشابه بر اساس رایحه و RAG.
</div>
""",
            unsafe_allow_html=True,
        )
        render_perfume_cards(payload["items"], rank_prefix="شبیه")
