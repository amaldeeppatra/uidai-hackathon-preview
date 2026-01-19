import streamlit as st
import pandas as pd
import geopandas as gpd
import plotly.express as px
import json
import re

def normalize_district(s):
    if pd.isna(s):
        return s
    s = str(s).lower().strip()
    s = re.sub(r'\(.*?\)', '', s)
    s = re.sub(r'[^a-z\s]', ' ', s)
    s = re.sub(r'\s+', ' ', s)
    return s

# ================== PAGE CONFIG ==================
st.set_page_config(
    page_title="Aadhaar India Dashboard",
    layout="wide",
    initial_sidebar_state="expanded"
)

st.title("🇮🇳 Aadhaar Insights Dashboard")
st.markdown(
    "Interactive state-level overview and statistically validated "
    "district-level biometric activity analysis"
)

# ================== LOAD DATA ==================
@st.cache_data
def load_state_data():
    enrol = pd.read_csv("data/enrolment_df_aggregated.csv")
    demo = pd.read_csv("data/demographic_df_aggregated.csv")
    bio = pd.read_csv("data/biometric_df_aggregated.csv")
    geo = gpd.read_file("geo/india_states.geojson")
    return enrol, demo, bio, geo

@st.cache_data
def load_district_data():
    gdf = gpd.read_file("geo/2011_Dist.shp")
    district_stats = pd.read_csv("data/district_statistical_results.csv")
    return gdf, district_stats

enrol, demo, bio, india_geo = load_state_data()
gdf_dist, district_stats = load_district_data()

# ================== UTILITIES ==================
def normalize_state(s):
    if pd.isna(s):
        return s
    s = s.lower().strip()
    s = s.replace("&", "and")
    s = s.replace(" islands", "")
    return s

# ------------------ detect state column in geojson ------------------
possible_state_cols = [
    "st_nm", "STATE_NAME", "state", "State",
    "NAME_1", "name", "STATE"
]

state_col = next((c for c in possible_state_cols if c in india_geo.columns), None)

if state_col is None:
    st.error("❌ State name column not found in India GeoJSON")
    st.stop()

# ================== CLEAN ==================
for df in [enrol, demo, bio]:
    df["state_clean"] = df["state_final"].apply(normalize_state)

india_geo["state_clean"] = india_geo[state_col].apply(normalize_state)

# ================== SIDEBAR ==================
st.sidebar.header("🗺️ Map Level")

map_level = st.sidebar.radio(
    "Choose visualization level",
    ["State-level overview", "District-level biometric activity"]
)

# ============================================================
# ================== STATE-LEVEL OVERVIEW ====================
# ============================================================
if map_level == "State-level overview":

    st.sidebar.header("📊 Dataset Selection")

    dataset_option = st.sidebar.selectbox(
        "Select Dataset",
        ["Enrolment", "Demographic", "Biometric"]
    )

    # -------- metric auto-selection --------
    if dataset_option == "Enrolment":
        metric_col = st.sidebar.selectbox(
            "Select Metric",
            enrol.select_dtypes("number").columns
        )
        df = enrol.groupby("state_clean", as_index=False)[metric_col].sum()
        metric_name = metric_col.replace("_", " ").title()

    elif dataset_option == "Demographic":
        metric_col = st.sidebar.selectbox(
            "Select Metric",
            demo.select_dtypes("number").columns
        )
        df = demo.groupby("state_clean", as_index=False)[metric_col].sum()
        metric_name = metric_col.replace("_", " ").title()

    else:
        metric_col = st.sidebar.selectbox(
            "Select Metric",
            bio.select_dtypes("number").columns
        )
        df = bio.groupby("state_clean", as_index=False)[metric_col].sum()
        metric_name = metric_col.replace("_", " ").title()

    df = df.rename(columns={metric_col: "metric"})

    map_df = india_geo.merge(df, on="state_clean", how="left")
    map_df["metric"] = map_df["metric"].fillna(0)

    fig = px.choropleth(
        map_df,
        geojson=map_df.geometry,
        locations=map_df.index,
        color="metric",
        color_continuous_scale="Viridis",
        hover_name=state_col,
        labels={"metric": metric_name}
    )

    fig.update_geos(fitbounds="locations", visible=False)
    fig.update_layout(height=650, margin=dict(l=0, r=0, t=20, b=0))

    st.plotly_chart(fig, use_container_width=True)

    # -------- summary metrics --------
    st.markdown("### 📊 Key Numbers")
    c1, c2, c3 = st.columns(3)
    c1.metric("States", map_df.shape[0])
    c2.metric("Total Value", f"{int(map_df['metric'].sum()):,}")
    c3.metric("Max State Value", f"{int(map_df['metric'].max()):,}")

    with st.expander("📄 View State-wise Data"):
        st.dataframe(
            map_df[[state_col, "metric"]]
            .sort_values("metric", ascending=False)
            .rename(columns={state_col: "State", "metric": metric_name}),
            use_container_width=True
        )

# ============================================================
# ========== DISTRICT-LEVEL STATISTICAL MAP ==================
# ============================================================
else:

    st.subheader("📍 District-level Biometric Update Activity")
    st.caption(
        "Districts classified using z-scores of biometric update rates "
        "relative to their respective state distributions"
    )

    # Ensure district_norm exists in district_stats
    if 'district_norm' not in district_stats.columns:
        if 'district' not in district_stats.columns:
            st.error("❌ district column missing in district_statistical_results.csv")
            st.stop()

        district_stats['district_norm'] = district_stats['district'].apply(
            normalize_district
        )

    # Ensure district_norm exists in shapefile
    if 'district_norm' not in gdf_dist.columns:
        # detect district name column in shapefile
        possible_dist_cols = [
            'DISTRICT', 'district', 'Dist_Name', 'NAME_2', 'name'
        ]

        dist_col = next(
            (c for c in possible_dist_cols if c in gdf_dist.columns),
            None
        )

        if dist_col is None:
            st.error("❌ District name column not found in shapefile")
            st.stop()

        gdf_dist['district_norm'] = gdf_dist[dist_col].apply(normalize_district)

    # Merge safely
    gdf_map = gdf_dist.merge(
        district_stats[['district_norm', 'district_status']],
        on='district_norm',
        how='left'
    )

    gdf_map['district_status'] = gdf_map['district_status'].fillna(
        'No UIDAI data (mapped boundary only)'
    )

    color_map = {
        'Under-activity (High priority)': '#C62828',
        'No biometric reporting': '#EF6C00',
        'Below state average': '#F9A825',
        'At or above state average': '#2E7D32',
        'Low-signal (small population)': '#6A1B9A',
        'Insufficient eligible population': '#1565C0',
        'No UIDAI data (mapped boundary only)': '#9E9E9E'
    }

    legend_order = list(color_map.keys())

    fig = px.choropleth(
        gdf_map,
        geojson=json.loads(gdf_map.to_json()),
        locations='district_norm',
        featureidkey='properties.district_norm',
        color='district_status',
        color_discrete_map=color_map,
        category_orders={'district_status': legend_order},
        hover_data={'district_status': True}
    )

    fig.update_geos(
        visible=False,
        projection_scale=5.2,
        center={"lat": 22.5, "lon": 78.5}
    )

    fig.update_layout(
        height=720,
        legend=dict(
            title="District Classification",
            bgcolor="rgba(0,255,255,0.95)",
            bordercolor="black",
            borderwidth=1
        ),
        margin=dict(l=10, r=10, t=40, b=10)
    )

    fig.add_annotation(
        x=0.01,
        y=0.01,
        xref="paper",
        yref="paper",
        text=(
            "<b>Interpretation note:</b><br>"
            "Districts are statistically evaluated using population-normalized<br>"
            "biometric update rates. Grey regions indicate Census 2011 boundaries<br>"
            "where reliable inference was not possible."
        ),
        showarrow=False,
        align="left",
        bgcolor="rgba(0,255,255,0.92)",
        bordercolor="#B0B0B0",
        borderwidth=1,
        font=dict(size=11)
    )

    st.plotly_chart(fig, use_container_width=True)