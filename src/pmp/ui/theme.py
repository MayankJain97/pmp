"""Design system: colours, CSS and reusable HTML components."""
from __future__ import annotations

import html

import streamlit as st

NAVY = "#10213A"
BLUE = "#3157D5"
TEAL = "#12A89D"
VIOLET = "#7856D8"
GOLD = "#F2B84B"
BG = "#F7F9FF"
WHITE = "#FFFFFF"
TEXT = "#172033"
MUTED = "#5B6680"
RED = "#D64545"
DOMAIN_COLORS = {"D1": BLUE, "D2": TEAL, "D3": VIOLET}
PLOTLY_COLORS = [BLUE, TEAL, VIOLET, GOLD, NAVY, "#5B8DEF", "#3CC5B8"]

CSS = f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap');
html, body, [class*="css"], .stMarkdown, .stText, button, input, textarea, select {{
  font-family: 'Inter', system-ui, -apple-system, 'Segoe UI', sans-serif !important;
}}
.stApp {{ background: {BG}; color: {TEXT}; }}
.block-container {{ padding-top: 1.6rem; padding-bottom: 3rem; max-width: 1280px; }}
h1, h2, h3, h4 {{ color: {NAVY}; letter-spacing: -0.01em; }}
h1 {{ font-weight: 800; }}
[data-testid="stSidebar"] {{
  background: linear-gradient(180deg, {NAVY} 0%, #172B4D 100%);
}}
[data-testid="stSidebar"] * {{ color: #E6ECFA !important; }}
[data-testid="stSidebarNav"] a, [data-testid="stSidebarNavLink"] {{ border-radius: 10px; }}
[data-testid="stSidebarNavLink"]:hover {{ background: rgba(255,255,255,0.08); }}
[data-testid="stSidebarNavLink"][aria-current="page"] {{ background: rgba(49,87,213,0.45); }}
[data-testid="stSidebar"] .stButton button {{
  background: rgba(255,255,255,0.08); border: 1px solid rgba(255,255,255,0.18);
}}
.stButton button, .stDownloadButton button, .stFormSubmitButton button {{
  border-radius: 10px; font-weight: 600; border: 1px solid #D9E0F2;
}}
.stButton button[kind="primary"], .stFormSubmitButton button[kind="primary"] {{
  background: linear-gradient(90deg, {BLUE}, {VIOLET}); border: none; color: white;
}}
div[data-testid="stMetric"] {{
  background: {WHITE}; border-radius: 16px; padding: 14px 18px; border: 1px solid #E7ECF7;
  box-shadow: 0 2px 10px rgba(16,33,58,0.05);
}}
div[data-testid="stExpander"] {{ background: {WHITE}; border-radius: 14px; border: 1px solid #E7ECF7; }}
.stTabs [data-baseweb="tab-list"] {{ gap: 6px; }}
.stTabs [data-baseweb="tab"] {{ background: {WHITE}; border-radius: 10px 10px 0 0; padding: 8px 14px; }}
.pm-hero {{
  background: linear-gradient(120deg, {NAVY} 0%, {BLUE} 60%, {VIOLET} 100%);
  color: white; border-radius: 22px; padding: 26px 30px; margin-bottom: 18px;
  box-shadow: 0 10px 30px rgba(49,87,213,0.25);
}}
.pm-hero h1, .pm-hero h2, .pm-hero p {{ color: white !important; margin: 0; }}
.pm-hero .sub {{ opacity: .85; margin-top: 6px; font-size: 1.02rem; }}
.pm-card {{
  background: {WHITE}; border-radius: 18px; padding: 18px 20px; border: 1px solid #E7ECF7;
  box-shadow: 0 2px 12px rgba(16,33,58,0.05); margin-bottom: 14px;
}}
.pm-card h4 {{ margin: 0 0 6px 0; font-size: 1.02rem; }}
.pm-kpi {{ background: {WHITE}; border-radius: 18px; padding: 16px 18px; border: 1px solid #E7ECF7;
  box-shadow: 0 2px 12px rgba(16,33,58,0.05); height: 100%; }}
.pm-kpi-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 14px; margin-bottom: 8px; }}
.pm-kpi .label {{ color: {MUTED}; font-size: .78rem; font-weight: 600; text-transform: uppercase; letter-spacing: .03em;
  overflow-wrap: normal; word-break: normal; hyphens: none; }}
.pm-kpi .value {{ color: {NAVY}; font-size: 1.8rem; font-weight: 800; margin-top: 2px; }}
.pm-kpi .hint {{ color: {MUTED}; font-size: .8rem; }}
.pm-kpi.accent {{ border-top: 4px solid var(--accent); }}
.pm-pill {{ display: inline-block; padding: 2px 10px; border-radius: 999px; font-size: .75rem; font-weight: 700;
  margin-right: 6px; margin-bottom: 4px; }}
.pm-pill.blue {{ background: #E6EDFF; color: {BLUE}; }}
.pm-pill.teal {{ background: #E0F6F4; color: #0C7C73; }}
.pm-pill.violet {{ background: #EFEAFD; color: {VIOLET}; }}
.pm-pill.gold {{ background: #FDF3DE; color: #9A6A0B; }}
.pm-pill.red {{ background: #FDE8E8; color: {RED}; }}
.pm-pill.grey {{ background: #EEF1F7; color: {MUTED}; }}
.pm-bar {{ background: #EEF1F7; border-radius: 999px; height: 10px; overflow: hidden; }}
.pm-bar > div {{ height: 100%; border-radius: 999px; }}
.pm-note {{ background: #FFF8E8; border-left: 4px solid {GOLD}; border-radius: 10px; padding: 10px 14px; color: #5A4310; font-size: .9rem; }}
.pm-option {{ background: {WHITE}; border: 1px solid #E1E7F5; border-radius: 12px; padding: 10px 14px; margin-bottom: 8px; }}
.pm-option.correct {{ border-color: {TEAL}; background: #E9F8F6; }}
.pm-option.wrong {{ border-color: {RED}; background: #FDF0F0; }}
.pm-q {{ font-size: 1.08rem; line-height: 1.55; color: {TEXT}; }}
.pm-muted {{ color: {MUTED}; font-size: .88rem; }}
footer {{ visibility: hidden; }}
</style>
"""


def apply_theme() -> None:
    st.markdown(CSS, unsafe_allow_html=True)


def esc(x) -> str:
    return html.escape(str(x))


def hero(title: str, subtitle: str = "") -> None:
    st.markdown(f'<div class="pm-hero"><h1>{esc(title)}</h1><p class="sub">{esc(subtitle)}</p></div>',
                unsafe_allow_html=True)


def kpi(label: str, value, hint: str = "", accent: str = BLUE) -> str:
    text = str(value)
    size = "" if len(text) <= 9 else ' style="font-size:1.15rem;line-height:1.35"'  # long text values shrink, never split mid-word
    return (f'<div class="pm-kpi accent" style="--accent:{accent}"><div class="label">{esc(label)}</div>'
            f'<div class="value"{size}>{esc(text)}</div><div class="hint">{esc(hint)}</div></div>')


def kpi_row(items: list[tuple]) -> None:
    """A responsive grid of KPI cards: cards wrap onto new rows instead of squeezing on narrow screens."""
    cards = "".join(kpi(*it) for it in items)
    st.markdown(f'<div class="pm-kpi-grid">{cards}</div>', unsafe_allow_html=True)


def pill(text: str, color: str = "blue") -> str:
    return f'<span class="pm-pill {color}">{esc(text)}</span>'


def bar(pct: float, color: str = BLUE) -> str:
    pct = max(0, min(100, pct or 0))
    return f'<div class="pm-bar"><div style="width:{pct}%;background:{color}"></div></div>'


def card(title: str, body_html: str) -> None:
    st.markdown(f'<div class="pm-card"><h4>{esc(title)}</h4>{body_html}</div>', unsafe_allow_html=True)


def note(text: str) -> None:
    st.markdown(f'<div class="pm-note">{esc(text)}</div>', unsafe_allow_html=True)


def plotly_layout(fig, height: int = 320):
    fig.update_layout(height=height, margin=dict(l=10, r=10, t=30, b=10), paper_bgcolor="rgba(0,0,0,0)",
                      plot_bgcolor="rgba(0,0,0,0)", font=dict(family="Inter, sans-serif", color=TEXT),
                      colorway=PLOTLY_COLORS, legend=dict(orientation="h", y=-0.15))
    fig.update_xaxes(gridcolor="#E7ECF7")
    fig.update_yaxes(gridcolor="#E7ECF7")
    return fig
