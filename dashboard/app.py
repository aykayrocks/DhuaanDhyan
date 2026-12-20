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
st.markdown(f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Fraunces:opsz,wght@9..144,500;9..144,700&family=Inter:wght@400;500;600&display=swap');

html, body, .stApp {{ font-family: 'Inter', system-ui, sans-serif; }}
h1, h2, h3, h4 {{ font-family: 'Fraunces', Georgia, serif !important; color: {INK}; letter-spacing: -0.01em; }}
.block-container {{ padding-top: 1.6rem; max-width: 1250px; }}

/* hero */
.dd-hero {{
  position: relative; border-radius: 18px; overflow: hidden; min-height: 300px;
  background-image: linear-gradient(100deg, rgba(28,26,24,0.88) 0%, rgba(28,26,24,0.6) 50%, rgba(28,26,24,0.08) 100%),
                    url("data:image/jpeg;base64,{b64(ASSETS / 'delhi_smog_hero.jpg')}");
  background-size: cover; background-position: center 60%;
  display: flex; align-items: center; gap: 1.8rem; padding: 2.4rem 2.6rem; margin-bottom: 1.4rem;
  box-shadow: 0 10px 30px rgba(36,34,31,0.18);
}}
.dd-hero img.dd-logo {{
  width: 132px; height: 132px; object-fit: cover; border-radius: 14px;
  border: 3px solid rgba(244,241,234,0.9); box-shadow: 0 6px 18px rgba(0,0,0,0.35); transform: rotate(-3deg);
}}
.dd-hero .dd-kicker {{ color: #E9C9A0; font-size: 0.78rem; font-weight: 600; letter-spacing: 0.16em; text-transform: uppercase; }}
.dd-hero h1 {{ color: {HAZE} !important; font-size: 3.1rem; line-height: 1.05; margin: 0.25rem 0 0.2rem 0; padding: 0; }}
.dd-hero .dd-hindi {{ color: #E9C9A0; font-family: 'Fraunces', serif; font-size: 1.05rem; margin-bottom: 0.7rem; }}
.dd-hero .dd-tag {{ color: rgba(244,241,234,0.92); font-size: 1.05rem; max-width: 620px; line-height: 1.5; }}
.dd-chips {{ margin-top: 0.9rem; display: flex; flex-wrap: wrap; gap: 0.45rem; }}
.dd-chip {{ font-size: 0.75rem; color: {HAZE}; border: 1px solid rgba(244,241,234,0.45); border-radius: 999px; padding: 0.2rem 0.7rem; }}
.dd-credit {{ position: absolute; right: 14px; bottom: 8px; font-size: 0.68rem; color: rgba(244,241,234,0.7); }}
.dd-credit a {{ color: rgba(244,241,234,0.85); }}

/* stat cards */
.dd-cards {{ display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 0.9rem; margin: 0.6rem 0 1rem 0; }}
.dd-card {{
  background: {CARD}; border: 1px solid #E4DED1; border-left: 6px solid var(--edge); border-radius: 12px;
  padding: 0.9rem 1.1rem; transition: transform .15s ease, box-shadow .15s ease;
}}
.dd-card:hover {{ transform: translateY(-2px); box-shadow: 0 6px 16px rgba(36,34,31,0.10); }}
.dd-card .lab {{ font-size: 0.82rem; color: {MUTED}; font-weight: 500; }}
.dd-card .val {{ font-family: 'Fraunces', serif; font-size: 1.9rem; font-weight: 700; color: {INK}; line-height: 1.2; }}
.dd-card .val.small {{ font-size: 1.05rem; padding-top: 0.45rem; }}
.dd-card .sub {{ font-size: 0.8rem; color: var(--edge); font-weight: 600; }}

/* key findings */
.dd-findings {{ display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 0.9rem; margin: 0.4rem 0 1.2rem 0; }}
.dd-finding {{ background: {INK}; color: {HAZE}; border-radius: 12px; padding: 1rem 1.15rem; line-height: 1.45; font-size: 0.93rem; }}
.dd-finding b {{ color: #F0B98A; font-family: 'Fraunces', serif; font-size: 1.35rem; display: block; margin-bottom: 0.15rem; }}

/* pillars */
.dd-pillar {{ border-top: 3px solid {ACCENT}; padding-top: 0.5rem; }}
.dd-pillar h4 {{ margin: 0 0 0.2rem 0; font-size: 1.05rem; }}
.dd-pillar p {{ color: {MUTED}; font-size: 0.9rem; margin: 0; }}

/* AQI legend */
.dd-legend {{ display: flex; flex-wrap: wrap; gap: 0.35rem 0.9rem; font-size: 0.78rem; color: {MUTED}; margin: -0.3rem 0 0.4rem 0; }}
.dd-legend span::before {{ content: ""; display: inline-block; width: 10px; height: 10px; border-radius: 3px;
  background: var(--c); margin-right: 0.35rem; vertical-align: -1px; }}

/* tabs */
.stTabs [data-baseweb="tab-list"] {{ gap: 0.4rem; border-bottom: 1px solid #DDD6C8; }}
.stTabs [data-baseweb="tab"] {{ font-weight: 500; padding: 0.4rem 0.9rem; }}
.stTabs [aria-selected="true"] {{ color: {ACCENT} !important; }}

section[data-testid="stSidebar"] {{ border-right: 1px solid #E4DED1; }}
.dd-side-logo {{ display: flex; align-items: center; gap: 0.7rem; margin-bottom: 0.6rem; }}
.dd-side-logo img {{ width: 46px; height: 46px; border-radius: 10px; object-fit: cover; }}
.dd-side-logo div {{ font-family: 'Fraunces', serif; font-size: 1.2rem; font-weight: 700; color: {INK}; }}

.dd-footer {{ margin-top: 2.2rem; padding-top: 0.8rem; border-top: 1px solid #DDD6C8; color: {MUTED}; font-size: 0.8rem; }}

@media (max-width: 900px) {{
  .dd-hero {{ flex-direction: column; align-items: flex-start; }}
  .dd-cards, .dd-findings {{ grid-template-columns: 1fr 1fr; }}
}}
@media (prefers-reduced-motion: reduce) {{ .dd-card {{ transition: none; }} .dd-card:hover {{ transform: none; }} }}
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


# ---------------------------------------------------------------- sidebar
logo_b64 = b64(ASSETS / "logo.jpg")
with st.sidebar:
    st.markdown(f'<div class="dd-side-logo"><img src="data:image/jpeg;base64,{logo_b64}"/>'
                f'<div>DhuaanDhyan</div></div>', unsafe_allow_html=True)
    st.header("Data source")
    default_api = os.environ.get("DHUAANDHYAN_API_URL", "")
    use_api = st.toggle("Read from AWS API (API Gateway → Lambda → S3)", value=bool(default_api))
    api_url = st.text_input("API base URL", default_api) if use_api else None
    st.markdown("---")
    st.markdown("**Status:** research prototype. Associations, not proof of sources.")

summary = load("summary", api_url)

# ---------------------------------------------------------------- hero
chips = ["Research prototype", "Delhi · Indo-Gangetic Plain", "CPCB PM2.5 × ERA5 weather"]
if summary:
    chips.insert(1, f"{summary['date_range'][0][:4]}–{summary['date_range'][1][:4]} · {summary['n_days_with_pm25']:,} days")
st.markdown(f"""
<div class="dd-hero">
  <img class="dd-logo" src="data:image/jpeg;base64,{logo_b64}" alt="DhuaanDhyan logo"/>
  <div>
    <div class="dd-kicker">Atmospheric source-attribution research</div>
    <h1>DhuaanDhyan</h1>
    <div class="dd-hindi">धुआँ · ध्यान: paying attention to the smoke</div>
    <div class="dd-tag">Why does Delhi's winter air turn toxic? Emissions, transport and the weather that traps
      them, read from three years of city-wide monitor and reanalysis data.</div>
    <div class="dd-chips">{''.join(f'<span class="dd-chip">{c}</span>' for c in chips)}</div>
  </div>
  <div class="dd-credit">Photo: <a href="https://commons.wikimedia.org/wiki/File:Delhi_air_pollution_2019.jpg"
    target="_blank">Prami.ap90</a>, CC BY-SA 4.0, via Wikimedia Commons</div>
</div>
""", unsafe_allow_html=True)


def aqi_legend():
    st.markdown('<div class="dd-legend">' + "".join(
        f'<span style="--c:{c}">{n} ({lo}–{hi if hi < 10_000 else "+"})</span>'.replace("–+)", "+)")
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
        out.append((f"{summary['pm25_max']:.0f} µg/m³",
                    "Highest daily city-mean PM2.5 in the record."))
    return out


tab_over, tab_season, tab_met, tab_ep, tab_model, tab_about = st.tabs(
    ["Overview", "Seasonal", "Meteorology & fires", "Episodes", "Models", "About & limits"])

with tab_over:
    if summary is None:
        st.warning("No analysis results found. Run the pipeline (see docs/RUNBOOK.md) or connect the API.")
    else:
        mean_cat, mean_col = aqi_category(summary["pm25_mean"])
        max_cat, max_col = aqi_category(summary["pm25_max"])
        cards = [
            ("Days analysed", f"{summary['n_days_with_pm25']:,}", "", "#8A8478", ""),
            ("Mean PM2.5 (µg/m³)", f"{summary['pm25_mean']:.0f}", mean_cat, mean_col, ""),
            ("Max daily PM2.5 (µg/m³)", f"{summary['pm25_max']:.0f}", max_cat, max_col, ""),
            ("Period", f"{pd.Timestamp(summary['date_range'][0]):%b %Y} → {pd.Timestamp(summary['date_range'][1]):%b %Y}",
             "", "#8A8478", "small"),
        ]
        st.markdown('<div class="dd-cards">' + "".join(
            f'<div class="dd-card" style="--edge:{col}"><div class="lab">{lab}</div>'
            f'<div class="val {cls}">{val}</div><div class="sub">{sub or "&nbsp;"}</div></div>'
            for lab, val, sub, col, cls in cards) + "</div>", unsafe_allow_html=True)

        findings = key_findings(summary, load("seasonal", api_url), load("correlations", api_url),
                                load("episodes", api_url))
        if findings:
            st.markdown("#### Key findings")
            st.markdown('<div class="dd-findings">' + "".join(
                f'<div class="dd-finding"><b>{h}</b>{t}</div>' for h, t in findings) + "</div>",
                unsafe_allow_html=True)

        ts = load("timeseries", api_url)
        if ts:
            df = pd.DataFrame(ts)
            df["date"] = pd.to_datetime(df["date"])
            st.markdown("#### Daily city-mean PM2.5")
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
            fig.update_layout(height=420, showlegend=False, yaxis_title="µg/m³", yaxis_range=[0, ymax])
            show(fig)

        cov = summary.get("coverage")
        if cov:
            with st.expander("Data coverage details"):
                st.markdown(
                    f"Overlap of valid PM2.5 days with meteorology: **{cov['overlap_days_with_valid_pm25']}** "
                    f"(PM2.5 range {cov['aq_range'][0]} → {cov['aq_range'][1]}; meteorology "
                    f"{cov['meteo_range'][0]} → {cov['meteo_range'][1]}).\n\n{cov['pblh_note']}\n\n"
                    f"PBLH gaps: {cov.get('pblh_missing_ranges_in_meteo') or 'none'}.")

    st.markdown("#### The research question")
    st.markdown(
        "Why does Delhi experience severe winter particulate pollution, and how do emission sources, atmospheric "
        "transport and meteorology interact to produce extreme episodes?")
    c1, c2, c3 = st.columns(3)
    for col, title, body in (
        (c1, "A · Emissions", "Satellite fire detections (NASA FIRMS); monitor data (CPCB)."),
        (c2, "B · Transport", "Wind speed and direction from ERA5-based reanalysis; HYSPLIT trajectories planned."),
        (c3, "C · Accumulation", "Boundary-layer height, ventilation coefficient, humidity, temperature."),
    ):
        col.markdown(f'<div class="dd-pillar"><h4>{title}</h4><p>{body}</p></div>', unsafe_allow_html=True)

with tab_season:
    seasonal = load("seasonal", api_url)
    if seasonal:
        sdf = pd.DataFrame(seasonal)
        order = ["winter", "pre-monsoon", "monsoon", "post-monsoon"]
        sdf["season"] = pd.Categorical(sdf["season"], order, ordered=True)
        sdf = sdf.sort_values("season")
        sdf["category"] = [aqi_category(v)[0] for v in sdf["mean"]]
        fig = px.bar(sdf, x="season", y="mean", color="category",
                     color_discrete_map={n: c for n, _, _, c in AQI_BANDS},
                     labels={"mean": "Mean PM2.5 (µg/m³)", "season": "", "category": "CPCB category"},
                     category_orders={"category": [n for n, *_ in AQI_BANDS]},
                     title="Mean PM2.5 by season, coloured by CPCB category")
        fig.update_traces(marker_line_width=0, hovertemplate="%{x}<br>%{y:.0f} µg/m³<extra></extra>")
        fig.update_layout(height=420, bargap=0.35)
        show(fig)
        st.dataframe(sdf, width="stretch", hide_index=True, column_config={
            c: st.column_config.NumberColumn(format="%.1f") for c in ("mean", "median", "p90")} | {
            "share_days_above_threshold": st.column_config.NumberColumn("share of days above NAAQS", format="%.2f")})
        st.caption("Seasons are project-defined (winter = Nov–Feb), not official IMD seasons.")
    else:
        st.info("Seasonal results not available.")

with tab_met:
    corr = load("correlations", api_url)
    cond = load("conditional", api_url)
    if corr:
        which = st.radio("Subset", ["all", "winter", "non_winter"], horizontal=True)
        cdf = pd.DataFrame(corr[which])
        if len(cdf):
            cdf = cdf.sort_values("rho")
            cdf["variable"] = [FEATURE_LABELS.get(f, f) for f in cdf["feature"]]
            fig = px.bar(cdf, x="rho", y="variable", orientation="h", hover_data=["p_value", "n"],
                         labels={"rho": "Spearman ρ with PM2.5", "variable": ""},
                         title=f"How each weather variable moves with PM2.5 ({which.replace('_', '-')} days)")
            fig.update_traces(marker_color=[ACCENT if r > 0 else COOL for r in cdf["rho"]], marker_line_width=0)
            fig.update_layout(height=380, xaxis_range=[-1, 1])
            show(fig)
            st.dataframe(cdf.drop(columns="variable"), width="stretch", hide_index=True, column_config={
                "rho": st.column_config.NumberColumn(format="%.2f"),
                "p_value": st.column_config.NumberColumn(format="%.1e")})
        st.caption("Correlation ≠ causation. Features are mutually correlated, and seasonality confounds "
                   "the 'all' subset — compare the winter and non-winter views.")
    if cond:
        cd = pd.DataFrame(cond)
        if len(cd):
            col = st.selectbox("Condition", sorted(cd["bin_col"].unique()))
            sub = cd[cd["bin_col"] == col]
            fig = px.bar(sub, x="bin", y="median_pm25", color="group", barmode="group",
                         color_discrete_map={"winter": ACCENT, "non-winter": COOL},
                         labels={"bin": "Tertile of condition (1 = lowest)", "median_pm25": "Median PM2.5 (µg/m³)"})
            fig.update_traces(marker_line_width=0)
            fig.update_layout(height=380)
            show(fig)
            st.caption("Tertiles are computed separately within winter and non-winter days.")
    if not corr and not cond:
        st.info("Results not available.")

with tab_ep:
    eps = load("episodes", api_url)
    if eps:
        edf = pd.DataFrame(eps)
        st.dataframe(edf, width="stretch", hide_index=True)
        st.caption("Episode = ≥3 consecutive days with city-mean PM2.5 above the CPCB 'very poor' lower bound. "
                   "Meteorology/fire columns are episode means; they are context, not attribution.")
    else:
        st.info("No episodes detected, or results not available.")

with tab_model:
    model = load("model", api_url)
    if model:
        if model.get("status") == "unavailable":
            st.warning(model["message"])
        elif model.get("status") == "insufficient_data":
            st.info(model["message"])
        for name, res in model.get("feature_sets", {}).items():
            st.subheader({"meteo_no_pblh": "Weather, without boundary-layer height",
                          "meteo_with_pblh": "Weather, with boundary-layer height"}.get(
                name, name.replace("_", " ").title()))
            if "error" in res:
                st.warning(res["error"]); continue
            st.write(f"Train {res['train_period'][0]} → {res['train_period'][1]} | "
                     f"Test {res['test_period'][0]} → {res['test_period'][1]} (chronological split)")
            st.caption(f"Days with PM2.5: {res['days_with_target']} | used: {res['days_used']} | "
                       f"excluded: {res['days_excluded']} (missing predictors / no previous-day PM2.5). "
                       f"Features: {', '.join(res['features'])}")
            st.dataframe(pd.DataFrame(res["models"]).T, width="stretch")
            if "rf_permutation_importance" in res:
                imp = pd.DataFrame(res["rf_permutation_importance"]).sort_values("importance")
                fig = px.bar(imp, x="importance", y="feature", orientation="h", error_x="std",
                             labels={"feature": ""}, title="Random-forest permutation importance (test set)")
                fig.update_traces(marker_color=ACCENT, marker_line_width=0)
                show(fig)
        if "caveat" in model:
            st.caption(model["caveat"])
    else:
        st.info("Machine-learning results are not available. Run the analysis pipeline to check model status.")

with tab_about:
    st.markdown("### Limitations")
    for item in (summary or {}).get("limitations", []):
        st.markdown(f"- {item}")
    st.markdown("### Data credits\n- *India Air Quality Database*, XKDR Forum (CC BY 4.0): CPCB CAAQM network "
                "hourly PM2.5, doi:10.5281/zenodo.24869180\n- ERA5 reanalysis (Copernicus/ECMWF) via Open-Meteo "
                "(CC BY 4.0)\n- NASA FIRMS active fires (if loaded)\n- AQI colour bands: CPCB National Air "
                "Quality Index breakpoints for 24-hour PM2.5")
    st.markdown("### Image credits\n- Header photo: [*Delhi air pollution 2019*]"
                "(https://commons.wikimedia.org/wiki/File:Delhi_air_pollution_2019.jpg) by Prami.ap90, "
                "[CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/), via Wikimedia Commons "
                "(resized).\n- Logo: drawn by the project author over a photo of India Gate from Invest India's "
                "[*Project Breathe* blog post](https://www.investindia.gov.in/team-india-blogs/"
                "project-breathe-resolving-delhis-pollution-through-technology-and-innovation).")
    st.markdown("### Not claimed\n- Quantitative source apportionment\n- Causal effects\n"
                "- That wind direction alone identifies a source\n- AOD as a substitute for ground PM2.5")

st.markdown('<div class="dd-footer">DhuaanDhyan · built for WeMakeDevs Winter Hacks 2026 · '
            'a research prototype: associations, not proof of sources.</div>', unsafe_allow_html=True)
