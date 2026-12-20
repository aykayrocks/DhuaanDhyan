"""DhuaanDhyan dashboard. Shows ONLY results produced by the analysis pipeline.
Source: local results/ folder, or the AWS API if DHUAANDHYAN_API_URL is set (or entered)."""
import base64
import json
import os
import sys
from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import plotly.io as pio
import requests
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
ASSETS = Path(__file__).resolve().parent / "assets"
sys.path.insert(0, str(ROOT))

st.set_page_config(page_title="DhuaanDhyan · Delhi winter smog", page_icon=str(ASSETS / "logo.jpg"),
                   layout="wide")

# ---------------------------------------------------------------- palette
INK = "#24221F"        # charcoal text
HAZE = "#F4F1EA"       # smog ivory background
CARD = "#FBFAF6"
MUTED = "#6F6A62"
ACCENT = "#9C3D2E"     # brick / maroon accent
COOL = "#4F6D7A"       # slate blue, used for negative correlations

# CPCB National AQI breakpoints for 24-h PM2.5 (µg/m³) and the colours used on every chart.
AQI_BANDS = [
    ("Good", 0, 30, "#7A9E7E"),
    ("Satisfactory", 30, 60, "#B5B867"),
    ("Moderate", 60, 90, "#D9B44A"),
    ("Poor", 90, 120, "#D98A3D"),
    ("Very poor", 120, 250, "#B5523B"),
    ("Severe", 250, 10_000, "#7A2E2E"),
]

FEATURE_LABELS = {
    "temp_mean": "temperature",
    "rh_mean": "relative humidity",
    "wind_speed_mean": "wind speed",
    "pressure_mean": "surface pressure",
    "precip_sum": "rainfall",
    "pblh_mean": "boundary-layer height",
    "ventilation": "ventilation coefficient",
    "fire_count": "fire count",
    "fires_upwind": "fires upwind of Delhi",
    "fires_regional": "fires in the region",
    "frp_upwind_sum": "fire radiative power upwind",
    "month_sin": "season (month, sine)",
    "month_cos": "season (month, cosine)",
}


def aqi_category(value: float):
    for name, lo, hi, colour in AQI_BANDS:
        if lo <= value < hi:
            return name, colour
    return AQI_BANDS[-1][0], AQI_BANDS[-1][3]


def b64(path: Path) -> str:
    return base64.b64encode(path.read_bytes()).decode()


# ---------------------------------------------------------------- chart theme
pio.templates["dhuaan"] = go.layout.Template(layout=go.Layout(
    font=dict(family="Inter, system-ui, sans-serif", color=INK, size=13),
    paper_bgcolor="rgba(0,0,0,0)",
    plot_bgcolor="rgba(0,0,0,0)",
    colorway=[INK, ACCENT, "#D98A3D", COOL, "#7A9E7E", "#8C7AA9"],
    xaxis=dict(gridcolor="rgba(36,34,31,0.08)", zerolinecolor="rgba(36,34,31,0.25)", linecolor="rgba(36,34,31,0.3)"),
    yaxis=dict(gridcolor="rgba(36,34,31,0.08)", zerolinecolor="rgba(36,34,31,0.25)", linecolor="rgba(36,34,31,0.3)"),
    hoverlabel=dict(bgcolor=CARD, font=dict(family="Inter, sans-serif", color=INK), bordercolor="#D8D2C4"),
    legend=dict(bgcolor="rgba(0,0,0,0)"),
    margin=dict(l=10, r=10, t=40, b=10),
    title=dict(font=dict(family="Fraunces, Georgia, serif", size=17)),
))
pio.templates.default = "plotly_white+dhuaan"


def show(fig):
    st.plotly_chart(fig, width="stretch", config={"displaylogo": False})


# ---------------------------------------------------------------- styles
# No cards, pills or boxes: sections are separated by whitespace and type hierarchy only.
st.markdown(f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Fraunces:opsz,wght@9..144,400;9..144,600;9..144,700&family=Inter:wght@400;500;600&display=swap');

html, body, .stApp {{ font-family: 'Inter', system-ui, sans-serif; }}
h1, h2, h3, h4 {{ font-family: 'Fraunces', Georgia, serif !important; color: {INK}; letter-spacing: -0.01em; }}
.block-container {{ max-width: none; padding: 4.5rem 6vw 4rem 6vw; }}

/* top navigation: plain text links, the active page underlined */
header[data-testid="stHeader"] {{ background: {HAZE}; }}
header [data-testid="stTopNav"] {{ gap: 2.6rem !important; padding-left: 1rem; overflow: visible; }}
header a[data-testid="stTopNavLink"], header [data-testid="stTopNavLink"] {{
  background: none !important; border-radius: 0 !important; padding: 0.35rem 0 !important; font-size: 1.08rem;
  border-bottom: 2px solid transparent;
}}
header [data-testid="stTopNavLink"][aria-current="page"], header a[data-testid="stTopNavLink"]:has(span[aria-current]) {{
  border-bottom-color: {ACCENT};
}}

/* hero: full-bleed, fills the first screen */
.dd-hero {{
  position: relative; margin: -4.5rem -6vw 0 -6vw; min-height: calc(100vh - 3.75rem);
  background-image: linear-gradient(100deg, rgba(28,26,24,0.88) 0%, rgba(28,26,24,0.62) 48%, rgba(28,26,24,0.1) 100%),
                    url("data:image/jpeg;base64,{b64(ASSETS / 'delhi_smog_hero.jpg')}");
  background-size: cover; background-position: center 60%;
  display: flex; align-items: center; gap: 3rem; padding: 4rem 8vw;
}}
.dd-hero img.dd-logo {{ width: 170px; height: 170px; object-fit: cover; }}
.dd-hero h1 {{ color: {HAZE} !important; font-size: clamp(3rem, 6vw, 5.2rem); font-weight: 700; line-height: 1; margin: 0; padding: 0; }}
.dd-hero .dd-hindi {{ color: #E9C9A0; font-family: 'Fraunces', serif; font-size: 1.35rem; margin: 0.8rem 0 1.4rem 0; }}
.dd-hero .dd-tag {{ color: rgba(244,241,234,0.92); font-size: 1.2rem; max-width: 640px; line-height: 1.6; }}
.dd-scroll {{ position: absolute; left: 8vw; bottom: 1.6rem; color: rgba(244,241,234,0.75); font-size: 0.85rem; }}
.dd-credit {{ position: absolute; right: 1.4rem; bottom: 1.6rem; font-size: 0.72rem; color: rgba(244,241,234,0.65); }}
.dd-credit a {{ color: rgba(244,241,234,0.8); }}

/* sections */
.dd-section {{ margin-top: 5rem; }}
.dd-section:first-of-type {{ margin-top: 4rem; }}
.dd-h2 {{ font-family: 'Fraunces', serif; font-size: 2rem; font-weight: 600; color: {INK}; margin: 0 0 0.3rem 0; }}
.dd-lede {{ color: {MUTED}; font-size: 1rem; max-width: 760px; margin: 0 0 1.6rem 0; line-height: 1.6; }}

/* numbers: big figures, small labels, no frames */
.dd-stats {{ display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 3rem; }}
.dd-stat .val {{ font-family: 'Fraunces', serif; font-size: 3.4rem; font-weight: 600; line-height: 1; color: {INK}; }}
.dd-stat .val.small {{ font-size: 1.6rem; line-height: 2.1; white-space: nowrap; }}
.dd-stat .lab {{ margin-top: 0.6rem; font-size: 0.95rem; color: {MUTED}; }}
.dd-stat .cat {{ font-size: 0.95rem; font-weight: 600; }}

.dd-findings {{ display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 3rem; }}
.dd-finding .big {{ font-family: 'Fraunces', serif; font-size: 2.3rem; font-weight: 600; color: {ACCENT}; line-height: 1.1; }}
.dd-finding p {{ margin: 0.7rem 0 0 0; font-size: 1rem; line-height: 1.6; color: {INK}; }}

.dd-pillars {{ display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 3rem; }}
.dd-pillars h4 {{ margin: 0 0 0.4rem 0; font-size: 1.2rem; }}
.dd-pillars p {{ color: {MUTED}; margin: 0; line-height: 1.6; }}

.dd-legend {{ display: flex; flex-wrap: wrap; gap: 0.4rem 1.4rem; font-size: 0.85rem; color: {MUTED}; margin: 0 0 0.4rem 0; }}
.dd-legend span::before {{ content: ""; display: inline-block; width: 10px; height: 10px; background: var(--c);
  margin-right: 0.4rem; vertical-align: -1px; }}

.dd-note {{ color: {ACCENT}; font-size: 0.95rem; max-width: 820px; line-height: 1.6; margin: 0.4rem 0 1.2rem 0; }}
.dd-small {{ color: {MUTED}; font-size: 0.88rem; max-width: 900px; line-height: 1.6; }}

/* plain tables */
table.dd-table {{ border-collapse: collapse; width: 100%; font-size: 0.93rem; margin: 0.6rem 0 0.8rem 0; border: none; }}
table.dd-table th {{ text-align: left; color: {MUTED}; font-weight: 500; padding: 0.5rem 1.2rem 0.5rem 0;
  border: none; border-bottom: 1px solid #CFC8BA; }}
table.dd-table td {{ white-space: nowrap; padding: 0.55rem 1.2rem 0.55rem 0; border: none; border-bottom: 1px solid #E6E0D4; color: {INK}; }}
table.dd-table tbody th {{ color: {INK}; font-weight: 500; border-bottom: 1px solid #E6E0D4; }}
[data-testid="stTable"] table {{ border: none !important; border-radius: 0 !important; font-size: 0.92rem; }}
[data-testid="stTable"] th {{ background: none !important; color: {MUTED}; font-weight: 500; border: none !important;
  border-bottom: 1px solid #CFC8BA !important; }}
[data-testid="stTable"] td {{ border: none !important; border-bottom: 1px solid #E6E0D4 !important; }}
[data-testid="stTable"] > div, [data-testid="stTable"] {{ border: none !important; border-radius: 0 !important; }}

section[data-testid="stSidebar"] {{ border-right: none; }}
.dd-footer {{ margin-top: 6rem; color: {MUTED}; font-size: 0.85rem; }}

@media (max-width: 900px) {{
  .dd-hero {{ flex-direction: column; align-items: flex-start; }}
  .dd-stats, .dd-findings, .dd-pillars {{ grid-template-columns: 1fr 1fr; }}
}}
</style>
""", unsafe_allow_html=True)


@st.cache_data(ttl=600, show_spinner="Loading results…")
def _fetch(name: str, api_url: str | None):
    """Fetch and parse one results file. Raises on failure, so failures are never cached."""
    if api_url:
        r = requests.get(f"{api_url.rstrip('/')}/{name}", timeout=20)
        r.raise_for_status()
        return r.json()
    return json.loads((ROOT / "results" / f"{name}.json").read_text(encoding="utf-8"))


def load(name: str, api_url: str | None):
    """Return parsed JSON for `name`, or None if unavailable. Successful reads are cached for 10 minutes."""
    try:
        return _fetch(name, api_url)
    except Exception:
        return None


# ---------------------------------------------------------------- shared helpers
def section(title: str, lede: str = ""):
    st.markdown(f'<div class="dd-section"><div class="dd-h2">{title}</div>'
                + (f'<p class="dd-lede">{lede}</p>' if lede else "") + "</div>", unsafe_allow_html=True)


def page_title(title: str, lede: str = ""):
    st.markdown(f'<div class="dd-h2" style="font-size:2.6rem">{title}</div>'
                + (f'<p class="dd-lede">{lede}</p>' if lede else ""), unsafe_allow_html=True)


def note(text: str):
    st.markdown(f'<p class="dd-note">{text}</p>', unsafe_allow_html=True)


def small(text: str):
    st.markdown(f'<p class="dd-small">{text}</p>', unsafe_allow_html=True)


def table(df: pd.DataFrame, fmt: dict | None = None, index: bool = False):
    """Plain HTML table: header rule and hairline row rules only, no box."""
    out = df.copy()
    for col, f in (fmt or {}).items():
        out[col] = [f.format(v) if pd.notna(v) else "–" for v in out[col]]
    out.columns = [str(c).replace("_", " ") for c in out.columns]
    st.markdown(out.to_html(index=index, classes="dd-table", border=0, na_rep="–"), unsafe_allow_html=True)


def aqi_legend():
    st.markdown('<div class="dd-legend">' + "".join(
        f'<span style="--c:{c}">{n} ({lo}–{hi})</span>' if hi < 10_000 else f'<span style="--c:{c}">{n} ({lo}+)</span>'
        for n, lo, hi, c in AQI_BANDS) + "</div>", unsafe_allow_html=True)


def key_findings(summary, seasonal, corr, eps):
    """Three short findings, each computed from the results files. Returns a list of (headline, text)."""
    out = []
    if seasonal:
        s = {r["season"]: r["mean"] for r in seasonal}
        if "winter" in s and "monsoon" in s and s["monsoon"]:
            out.append((f"{s['winter'] / s['monsoon']:.1f}× dirtier",
                        f"Winter air averages {s['winter']:.0f} µg/m³ of PM2.5 against {s['monsoon']:.0f} in the "
                        f"monsoon, across the same monitors."))
    if corr and corr.get("winter"):
        top = max(corr["winter"], key=lambda r: abs(r["rho"]))
        name = FEATURE_LABELS.get(top["feature"], top["feature"].replace("_", " "))
        direction = "lower" if top["rho"] < 0 else "higher"
        out.append((f"ρ = {top['rho']:+.2f}",
                    f"In winter, the strongest single link is {name}: {direction} {name} goes with higher "
                    f"PM2.5 (Spearman, n = {top['n']}). An association, not a cause."))
    if eps:
        longest = max(eps, key=lambda e: e["duration_days"])
        out.append((f"{len(eps)} episodes",
                    f"Spells of 3+ days above the CPCB 'very poor' line. The longest ran {longest['duration_days']} "
                    f"days from {longest['start']} and peaked at {longest['peak']:.0f} µg/m³."))
    elif summary:
        out.append((f"{summary['pm25_max']:.0f} µg/m³", "Highest daily city-mean PM2.5 in the record."))
    return out


# ---------------------------------------------------------------- sidebar (shared by every page)
with st.sidebar:
    st.header("Data source")
    default_api = os.environ.get("DHUAANDHYAN_API_URL", "")
    use_api = st.toggle("Read from AWS API (API Gateway → Lambda → S3)", value=bool(default_api))
    api_url = st.text_input("API base URL", default_api) if use_api else None
    st.markdown("---")
    st.markdown("**Status:** research prototype. Associations, not proof of sources.")

NO_RESULTS = "No analysis results found. Run the pipeline (see docs/RUNBOOK.md) or connect the API in the sidebar."


# ---------------------------------------------------------------- pages
def page_overview():
    summary = load("summary", api_url)
    st.markdown(f"""
<div class="dd-hero">
  <img class="dd-logo" src="data:image/jpeg;base64,{b64(ASSETS / 'logo.jpg')}" alt="DhuaanDhyan logo"/>
  <div>
    <h1>DhuaanDhyan</h1>
    <div class="dd-hindi">धुआँ · ध्यान: paying attention to the smoke</div>
    <div class="dd-tag">Why does Delhi's winter air turn toxic? Emissions, transport and the weather that traps
      them, read from three years of city-wide monitor and reanalysis data.</div>
  </div>
  <div class="dd-scroll">Scroll for the data ↓</div>
  <div class="dd-credit">Photo: <a href="https://commons.wikimedia.org/wiki/File:Delhi_air_pollution_2019.jpg"
    target="_blank">Prami.ap90</a>, CC BY-SA 4.0, via Wikimedia Commons</div>
</div>
""", unsafe_allow_html=True)

    if summary is None:
        section("At a glance")
        note(NO_RESULTS)
        return

    mean_cat, mean_col = aqi_category(summary["pm25_mean"])
    max_cat, max_col = aqi_category(summary["pm25_max"])
    start, end = (pd.Timestamp(d) for d in summary["date_range"])
    stats = [
        (f"{summary['n_days_with_pm25']:,}", "days analysed", "", "", ""),
        (f"{summary['pm25_mean']:.0f}", "mean PM2.5, µg/m³", mean_cat, mean_col, ""),
        (f"{summary['pm25_max']:.0f}", "highest daily PM2.5, µg/m³", max_cat, max_col, ""),
        (f"{start:%b %Y} – {end:%b %Y}", "study period", "", "", "small"),
    ]
    section("At a glance")
    st.markdown('<div class="dd-stats">' + "".join(
        f'<div class="dd-stat"><div class="val {cls}">{v}</div><div class="lab">{lab}</div>'
        + (f'<div class="cat" style="color:{col}">{cat}</div>' if cat else "") + "</div>"
        for v, lab, cat, col, cls in stats) + "</div>", unsafe_allow_html=True)

    findings = key_findings(summary, load("seasonal", api_url), load("correlations", api_url),
                            load("episodes", api_url))
    if findings:
        section("Key findings")
        st.markdown('<div class="dd-findings">' + "".join(
            f'<div class="dd-finding"><div class="big">{h}</div><p>{t}</p></div>' for h, t in findings)
            + "</div>", unsafe_allow_html=True)

    ts = load("timeseries", api_url)
    if ts:
        df = pd.DataFrame(ts)
        df["date"] = pd.to_datetime(df["date"])
        section("Daily city-mean PM2.5", "Shaded bands are the CPCB air-quality categories for 24-hour PM2.5.")
        aqi_legend()
        ymax = max(df["pm25"].max() * 1.05, 300)
        fig = go.Figure()
        for name, lo, hi, colour in AQI_BANDS:
            if lo < ymax:
                fig.add_hrect(y0=lo, y1=min(hi, ymax), fillcolor=colour, opacity=0.16, line_width=0, layer="below")
        fig.add_trace(go.Scatter(x=df["date"], y=df["pm25"], mode="lines", line=dict(color=INK, width=1.4),
                                 name="PM2.5", hovertemplate="%{x|%d %b %Y}<br>%{y:.0f} µg/m³<extra></extra>"))
        fig.add_hline(y=summary["thresholds"]["naaqs_24h"], line_dash="dot", line_color=MUTED, line_width=1,
                      annotation_text="NAAQS 24h", annotation_position="top left",
                      annotation_font=dict(size=11, color=MUTED))
        fig.update_layout(height=440, showlegend=False, yaxis_title="µg/m³", yaxis_range=[0, ymax])
        show(fig)
        cov = summary.get("coverage")
        if cov:
            small(f"Coverage: {cov['overlap_days_with_valid_pm25']} days have both PM2.5 and meteorology "
                  f"(PM2.5 {cov['aq_range'][0]} → {cov['aq_range'][1]}; meteorology {cov['meteo_range'][0]} → "
                  f"{cov['meteo_range'][1]}). {cov['pblh_note']} PBLH gaps: "
                  f"{cov.get('pblh_missing_ranges_in_meteo') or 'none'}.")

    section("The research question",
            "Why does Delhi experience severe winter particulate pollution, and how do emission sources, atmospheric "
            "transport and meteorology interact to produce extreme episodes?")
    st.markdown('<div class="dd-pillars">'
                '<div><h4>Emissions</h4><p>Satellite fire detections (NASA FIRMS); monitor data (CPCB).</p></div>'
                '<div><h4>Transport</h4><p>Wind speed and direction from ERA5-based reanalysis; HYSPLIT '
                'trajectories planned.</p></div>'
                '<div><h4>Accumulation</h4><p>Boundary-layer height, ventilation coefficient, humidity, '
                'temperature.</p></div></div>', unsafe_allow_html=True)


def page_seasonal():
    page_title("Seasonal", "Mean PM2.5 by season. Bars are coloured by the CPCB category of the seasonal mean.")
    seasonal = load("seasonal", api_url)
    if not seasonal:
        note("Seasonal results not available. " + NO_RESULTS)
        return
    sdf = pd.DataFrame(seasonal)
    order = ["winter", "pre-monsoon", "monsoon", "post-monsoon"]
    sdf["season"] = pd.Categorical(sdf["season"], order, ordered=True)
    sdf = sdf.sort_values("season")
    sdf["category"] = [aqi_category(v)[0] for v in sdf["mean"]]
    fig = px.bar(sdf, x="season", y="mean", color="category",
                 color_discrete_map={n: c for n, _, _, c in AQI_BANDS},
                 category_orders={"category": [n for n, *_ in AQI_BANDS], "season": order},
                 labels={"mean": "Mean PM2.5 (µg/m³)", "season": "", "category": "CPCB category"})
    fig.update_traces(marker_line_width=0, hovertemplate="%{x}<br>%{y:.0f} µg/m³<extra></extra>")
    fig.update_layout(height=440, bargap=0.4)
    show(fig)
    table(sdf.rename(columns={"share_days_above_threshold": "share of days above NAAQS"}),
          {"mean": "{:.1f}", "median": "{:.1f}", "p90": "{:.1f}", "share of days above NAAQS": "{:.2f}"})
    small("Seasons are project-defined (winter = Nov–Feb), not official IMD seasons.")


def page_meteo():
    page_title("Meteorology & fires", "How each weather variable moves with daily PM2.5.")
    corr = load("correlations", api_url)
    cond = load("conditional", api_url)
    if not corr and not cond:
        note("Results not available. " + NO_RESULTS)
        return
    if corr:
        which = st.radio("Subset", ["all", "winter", "non_winter"], horizontal=True)
        cdf = pd.DataFrame(corr[which])
        if len(cdf):
            cdf = cdf.sort_values("rho")
            cdf["variable"] = [FEATURE_LABELS.get(f, f) for f in cdf["feature"]]
            fig = px.bar(cdf, x="rho", y="variable", orientation="h", hover_data=["p_value", "n"],
                         labels={"rho": "Spearman ρ with PM2.5", "variable": ""})
            fig.update_traces(marker_color=[ACCENT if r > 0 else COOL for r in cdf["rho"]], marker_line_width=0)
            fig.update_layout(height=380, xaxis_range=[-1, 1])
            show(fig)
            table(cdf[["variable", "rho", "p_value", "n"]].sort_values("rho", key=abs, ascending=False),
                  {"rho": "{:+.2f}", "p_value": "{:.1e}"})
        small("Correlation ≠ causation. Features are mutually correlated, and seasonality confounds the 'all' "
              "subset, so compare the winter and non-winter views.")
    if cond:
        cd = pd.DataFrame(cond)
        if len(cd):
            section("Conditional medians", "Median PM2.5 in each tertile of a weather condition.")
            col = st.selectbox("Condition", sorted(cd["bin_col"].unique()),
                               format_func=lambda c: FEATURE_LABELS.get(c, c))
            sub = cd[cd["bin_col"] == col]
            fig = px.bar(sub, x="bin", y="median_pm25", color="group", barmode="group",
                         color_discrete_map={"winter": ACCENT, "non-winter": COOL},
                         labels={"bin": "Tertile of condition (1 = lowest)", "median_pm25": "Median PM2.5 (µg/m³)",
                                 "group": ""})
            fig.update_traces(marker_line_width=0)
            fig.update_layout(height=380)
            show(fig)
            small("Tertiles are computed separately within winter and non-winter days.")


def page_episodes():
    page_title("Episodes", "Runs of 3 or more consecutive days with city-mean PM2.5 above the CPCB 'very poor' "
                           "lower bound (120 µg/m³).")
    eps = load("episodes", api_url)
    if not eps:
        note("No episodes detected, or results not available.")
        return
    edf = pd.DataFrame(eps)
    num = {c: "{:.1f}" for c in edf.select_dtypes("number").columns if c not in ("duration_days",
                                                                                "pblh_days_available")}
    table(edf, num)
    small("Meteorology and fire columns are episode means. They are context, not attribution.")


def page_models():
    page_title("Models", "Chronological train/test split. Same-day associations, not forecasts of causes.")
    model = load("model", api_url)
    if not model:
        note("Machine-learning results are not available. Run the analysis pipeline to check model status.")
        return
    if model.get("status") in ("unavailable", "insufficient_data"):
        note(model["message"])
    names = {"meteo_no_pblh": "Weather, without boundary-layer height",
             "meteo_with_pblh": "Weather, with boundary-layer height",
             "meteo_no_pblh_plus_fires": "Weather plus fire counts"}
    for name, res in model.get("feature_sets", {}).items():
        section(names.get(name, name.replace("_", " ").title()))
        if "error" in res:
            note(res["error"])
            continue
        small(f"Train {res['train_period'][0]} → {res['train_period'][1]} · Test {res['test_period'][0]} → "
              f"{res['test_period'][1]} · days used {res['days_used']} of {res['days_with_target']} "
              f"({res['days_excluded']} excluded: missing predictors or no previous-day PM2.5) · "
              f"features: {', '.join(res['features'])}")
        mdf = pd.DataFrame(res["models"]).T
        table(mdf, {c: "{:.3f}" for c in mdf.select_dtypes("number").columns}, index=True)
        if "rf_permutation_importance" in res:
            imp = pd.DataFrame(res["rf_permutation_importance"]).sort_values("importance")
            imp["feature"] = [FEATURE_LABELS.get(f, f) for f in imp["feature"]]
            fig = px.bar(imp, x="importance", y="feature", orientation="h", error_x="std",
                         labels={"feature": ""}, title="Random-forest permutation importance (test set)")
            fig.update_traces(marker_color=ACCENT, marker_line_width=0)
            show(fig)
    if "caveat" in model:
        small(model["caveat"])


def page_about():
    page_title("About & limits")
    summary = load("summary", api_url)
    section("Limitations")
    lims = (summary or {}).get("limitations", [])
    st.markdown("\n".join(f"- {i}" for i in lims) if lims else "Load results to see the recorded limitations.")
    section("Data credits")
    st.markdown("- *India Air Quality Database*, XKDR Forum (CC BY 4.0): CPCB CAAQM network hourly PM2.5, "
                "doi:10.5281/zenodo.24869180\n- ERA5 reanalysis (Copernicus/ECMWF) via Open-Meteo (CC BY 4.0)\n"
                "- NASA FIRMS active fires (if loaded)\n- AQI colour bands: CPCB National Air Quality Index "
                "breakpoints for 24-hour PM2.5")
    section("Image credits")
    st.markdown("- Header photo: [*Delhi air pollution 2019*]"
                "(https://commons.wikimedia.org/wiki/File:Delhi_air_pollution_2019.jpg) by Prami.ap90, "
                "[CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/), via Wikimedia Commons "
                "(resized).\n- Logo: drawn by the project author over a photo of India Gate from Invest India's "
                "[*Project Breathe* blog post](https://www.investindia.gov.in/team-india-blogs/"
                "project-breathe-resolving-delhis-pollution-through-technology-and-innovation).")
    section("Not claimed")
    st.markdown("- Quantitative source apportionment\n- Causal effects\n"
                "- That wind direction alone identifies a source\n- AOD as a substitute for ground PM2.5")


pg = st.navigation([
    st.Page(page_overview, title="Overview", url_path="overview", default=True),
    st.Page(page_seasonal, title="Seasonal", url_path="seasonal"),
    st.Page(page_meteo, title="Meteorology & fires", url_path="meteorology"),
    st.Page(page_episodes, title="Episodes", url_path="episodes"),
    st.Page(page_models, title="Models", url_path="models"),
    st.Page(page_about, title="About & limits", url_path="about"),
], position="top")
pg.run()

st.markdown('<div class="dd-footer">DhuaanDhyan · built for WeMakeDevs Winter Hacks 2026 · '
            'a research prototype: associations, not proof of sources.</div>', unsafe_allow_html=True)
