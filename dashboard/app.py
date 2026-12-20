"""DhuaanDhyan dashboard. Shows ONLY results produced by the analysis pipeline.
Source: local results/ folder, or the AWS API if DHUAANDHYAN_API_URL is set (or entered)."""
import json
import os
import sys
from pathlib import Path

import pandas as pd
import plotly.express as px
import requests
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

st.set_page_config(page_title="DhuaanDhyan", page_icon="🌫️", layout="wide")


def load(name: str, api_url: str | None):
    """Return parsed JSON for `name`, or None if unavailable."""
    try:
        if api_url:
            r = requests.get(f"{api_url.rstrip('/')}/{name}", timeout=20)
            return r.json() if r.ok else None
        return json.loads((ROOT / "results" / f"{name}.json").read_text(encoding="utf-8"))
    except Exception:
        return None


st.title("🌫️ DhuaanDhyan")
st.caption("Atmospheric source-attribution research for Delhi and the Indo-Gangetic Plain")

with st.sidebar:
    st.header("Data source")
    default_api = os.environ.get("DHUAANDHYAN_API_URL", "")
    use_api = st.toggle("Read from AWS API (API Gateway → Lambda → S3)", value=bool(default_api))
    api_url = st.text_input("API base URL", default_api) if use_api else None
    st.markdown("---")
    st.markdown("**Status:** research prototype. Associations, not proof of sources.")

summary = load("summary", api_url)

tab_over, tab_season, tab_met, tab_ep, tab_model, tab_about = st.tabs(
    ["Overview", "Seasonal", "Meteorology & fires", "Episodes", "Models", "About & limits"])

with tab_over:
    st.markdown(
        "**Research question:** Why does Delhi experience severe winter particulate pollution, and how do "
        "emission sources, atmospheric transport and meteorology interact to produce extreme episodes?")
    c1, c2, c3 = st.columns(3)
    c1.markdown("**A. Emissions**\n\nSatellite fire detections (NASA FIRMS); monitor data (CPCB).")
    c2.markdown("**B. Transport**\n\nWind speed/direction from ERA5-based reanalysis; HYSPLIT trajectories planned.")
    c3.markdown("**C. Accumulation**\n\nBoundary-layer height, ventilation coefficient, humidity, temperature.")
    if summary is None:
        st.warning("No analysis results found. Run the pipeline (see docs/RUNBOOK.md) or connect the API.")
    else:
        a, b, c, d = st.columns(4)
        a.metric("Days analysed", summary["n_days_with_pm25"])
        b.metric("Mean PM2.5 (µg/m³)", f"{summary['pm25_mean']:.0f}")
        c.metric("Max daily PM2.5 (µg/m³)", f"{summary['pm25_max']:.0f}")
        d.metric("Period", f"{summary['date_range'][0]} → {summary['date_range'][1]}")
        cov = summary.get("coverage")
        if cov:
            st.info(
                f"Overlap of valid PM2.5 days with meteorology: {cov['overlap_days_with_valid_pm25']} "
                f"(PM2.5 range {cov['aq_range'][0]} → {cov['aq_range'][1]}; meteorology "
                f"{cov['meteo_range'][0]} → {cov['meteo_range'][1]}). {cov['pblh_note']} "
                f"PBLH gaps: {cov.get('pblh_missing_ranges_in_meteo') or 'none'}.")
        ts = load("timeseries", api_url)
        if ts:
            df = pd.DataFrame(ts)
            df["date"] = pd.to_datetime(df["date"])
            fig = px.line(df, x="date", y="pm25", labels={"pm25": "City-mean PM2.5 (µg/m³)"})
            for y, lab in ((summary["thresholds"]["naaqs_24h"], "NAAQS 24h"),
                           (summary["thresholds"]["very_poor"], "CPCB 'very poor'")):
                fig.add_hline(y=y, line_dash="dot", annotation_text=lab)
            st.plotly_chart(fig, width="stretch")

with tab_season:
    seasonal = load("seasonal", api_url)
    if seasonal:
        sdf = pd.DataFrame(seasonal)
        order = ["winter", "pre-monsoon", "monsoon", "post-monsoon"]
        sdf["season"] = pd.Categorical(sdf["season"], order, ordered=True)
        sdf = sdf.sort_values("season")
        st.plotly_chart(px.bar(sdf, x="season", y="mean", error_y=None,
                               labels={"mean": "Mean PM2.5 (µg/m³)"}), width="stretch")
        st.dataframe(sdf, width="stretch")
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
            st.plotly_chart(px.bar(cdf, x="rho", y="feature", orientation="h", hover_data=["p_value", "n"],
                                   labels={"rho": "Spearman ρ with PM2.5"}), width="stretch")
            st.dataframe(cdf, width="stretch")
        st.caption("Correlation ≠ causation. Features are mutually correlated, and seasonality confounds "
                   "the 'all' subset — compare the winter and non-winter views.")
    if cond:
        cd = pd.DataFrame(cond)
        if len(cd):
            col = st.selectbox("Condition", sorted(cd["bin_col"].unique()))
            sub = cd[cd["bin_col"] == col]
            st.plotly_chart(px.bar(sub, x="bin", y="median_pm25", color="group", barmode="group",
                                   labels={"bin": "Tertile of condition (1 = lowest)",
                                           "median_pm25": "Median PM2.5 (µg/m³)"}), width="stretch")
            st.caption("Tertiles are computed separately within winter and non-winter days.")
    if not corr and not cond:
        st.info("Results not available.")

with tab_ep:
    eps = load("episodes", api_url)
    if eps:
        st.dataframe(pd.DataFrame(eps), width="stretch")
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
        for name, res in model["feature_sets"].items():
            st.subheader(name.replace("_", " ").title())
            if "error" in res:
                st.warning(res["error"]); continue
            st.write(f"Train {res['train_period'][0]} → {res['train_period'][1]} | "
                     f"Test {res['test_period'][0]} → {res['test_period'][1]} (chronological split)")
            st.caption(f"Days with PM2.5: {res['days_with_target']} | used: {res['days_used']} | "
                       f"excluded: {res['days_excluded']} (missing predictors / no previous-day PM2.5). "
                       f"Features: {', '.join(res['features'])}")
            st.dataframe(pd.DataFrame(res["models"]).T, width="stretch")
            if "rf_permutation_importance" in res:
                imp = pd.DataFrame(res["rf_permutation_importance"])
                st.plotly_chart(px.bar(imp, x="importance", y="feature", orientation="h", error_x="std",
                                       title="Random-forest permutation importance (test set)"),
                                width="stretch")
        st.caption(model["caveat"])
    else:
        st.info("Machine-learning results are not available. Run the analysis pipeline to check model status.")

with tab_about:
    st.markdown("### Limitations")
    for item in (summary or {}).get("limitations", []):
        st.markdown(f"- {item}")
    st.markdown("### Data credits\n- *India Air Quality Database*, XKDR Forum (CC BY 4.0): CPCB CAAQM network "
                "hourly PM2.5, doi:10.5281/zenodo.24869180\n- ERA5 reanalysis (Copernicus/ECMWF) via Open-Meteo "
                "(CC BY 4.0)\n- NASA FIRMS active fires (if loaded)")
    st.markdown("### Not claimed\n- Quantitative source apportionment\n- Causal effects\n"
                "- That wind direction alone identifies a source\n- AOD as a substitute for ground PM2.5")
