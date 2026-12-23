import streamlit as st
import pandas as pd
import plotly.express as px
import psycopg2

# ==============================================================================
# KONFIGURASI HALAMAN
# ==============================================================================
st.set_page_config(
    page_title="IPDS Time-Windowed Earthquake Analytics",
    page_icon="🌍",
    layout="wide"
)

# ==============================================================================
# KONEKSI DATABASE & CACHING (SUPABASE SESSION POOLER)
# ==============================================================================
def get_connection():
    return psycopg2.connect(
        host=st.secrets["DB_HOST"],
        port=st.secrets["DB_PORT"],
        dbname=st.secrets["DB_NAME"],
        user=st.secrets["DB_USER"],
        password=st.secrets["DB_PASSWORD"],
        sslmode="require"
    )

@st.cache_data(ttl=300)
def load_fact_data():
    conn = get_connection()
    query = """
        SELECT
            event_id, event_time_utc, utc_date, utc_hour, day_of_week,
            magnitude, magnitude_category, depth_km, depth_category,
            latitude, longitude, place_raw, country_region,
            tsunami, alert_level, event_type, significance, run_id
        FROM earthquakes_fact
        ORDER BY event_time_utc DESC;
    """
    df = pd.read_sql(query, conn)
    conn.close()
    df["event_time_utc"] = pd.to_datetime(df["event_time_utc"], utc=True)
    return df

@st.cache_data(ttl=300)
def load_audit_data():
    conn = get_connection()
    query = """
        SELECT
            run_id, window_start_utc, window_end_utc,
            raw_count, clean_count, rejected_count,
            execution_duration_sec, status, executed_at_utc
        FROM pipeline_run_audit
        ORDER BY executed_at_utc DESC;
    """
    df = pd.read_sql(query, conn)
    conn.close()
    return df

# Load data
try:
    df_fact = load_fact_data()
    df_audit = load_audit_data()
except Exception as e:
    st.error(f"Gagal terhubung ke Supabase: {e}")
    st.stop()

if df_fact.empty:
    st.warning("Tabel earthquakes_fact masih kosong. Jalankan pipeline ETL Colab terlebih dahulu.")
    st.stop()

# ==============================================================================
# SIDEBAR: RICH INTERACTIVE FILTERS
# ==============================================================================
st.sidebar.header("🔎 Filter Analitik")

# 1. UTC Date / Time Range Filter
min_dt = df_fact["event_time_utc"].min().to_pydatetime()
max_dt = df_fact["event_time_utc"].max().to_pydatetime()

date_range = st.sidebar.slider(
    "Rentang Waktu (UTC)",
    min_value=min_dt,
    max_value=max_dt,
    value=(min_dt, max_dt),
    format="YYYY-MM-DD HH:mm"
)

# 2. Country / Region Filter (Searchable Multi-select)
all_regions = sorted(df_fact["country_region"].dropna().unique().tolist())
selected_regions = st.sidebar.multiselect(
    "Negara / Wilayah (Kosong = Semua)",
    options=all_regions,
    default=[]
)

# 3. Magnitude Filters (Slider + Category)
min_mag, max_mag = float(df_fact["magnitude"].min()), float(df_fact["magnitude"].max())
mag_range = st.sidebar.slider(
    "Rentang Magnitudo",
    min_value=min_mag,
    max_value=max_mag,
    value=(min_mag, max_mag),
    step=0.1
)
all_mag_cats = ["Minor", "Light", "Moderate", "Strong"]
avail_mag_cats = [c for c in all_mag_cats if c in df_fact["magnitude_category"].unique()]
selected_mag_cats = st.sidebar.multiselect(
    "Kategori Magnitudo",
    options=avail_mag_cats,
    default=avail_mag_cats
)

# 4. Depth Filters (Slider + Category)
min_depth, max_depth = float(df_fact["depth_km"].min()), float(df_fact["depth_km"].max())
depth_range = st.sidebar.slider(
    "Rentang Kedalaman (km)",
    min_value=min_depth,
    max_value=max_depth,
    value=(min_depth, max_depth),
    step=1.0
)
all_depth_cats = ["Shallow", "Intermediate", "Deep"]
avail_depth_cats = [c for c in all_depth_cats if c in df_fact["depth_category"].unique()]
selected_depth_cats = st.sidebar.multiselect(
    "Zona Kedalaman",
    options=avail_depth_cats,
    default=avail_depth_cats
)

# 5. Domain Risk Filters (Tsunami, Alert Level, Event Type)
st.sidebar.markdown("---")
st.sidebar.subheader("⚠️ Domain Risk Filters")

tsunami_opt = st.sidebar.selectbox(
    "Status Tsunami",
    options=["Semua", "Hanya Tsunami (1)", "Non-Tsunami (0)"]
)

all_alerts = sorted(df_fact["alert_level"].dropna().unique().tolist())
selected_alerts = st.sidebar.multiselect(
    "Alert Level",
    options=all_alerts,
    default=all_alerts
)

all_types = sorted(df_fact["event_type"].dropna().unique().tolist())
selected_types = st.sidebar.multiselect(
    "Tipe Kejadian (Event Type)",
    options=all_types,
    default=all_types
)

# Terapkan seluruh filter
mask = (
    (df_fact["event_time_utc"] >= pd.Timestamp(date_range[0])) &
    (df_fact["event_time_utc"] <= pd.Timestamp(date_range[1])) &
    (df_fact["magnitude"] >= mag_range[0]) &
    (df_fact["magnitude"] <= mag_range[1]) &
    (df_fact["magnitude_category"].isin(selected_mag_cats)) &
    (df_fact["depth_km"] >= depth_range[0]) &
    (df_fact["depth_km"] <= depth_range[1]) &
    (df_fact["depth_category"].isin(selected_depth_cats)) &
    (df_fact["alert_level"].isin(selected_alerts)) &
    (df_fact["event_type"].isin(selected_types))
)

if selected_regions:
    mask &= df_fact["country_region"].isin(selected_regions)

if tsunami_opt == "Hanya Tsunami (1)":
    mask &= (df_fact["tsunami"] == 1)
elif tsunami_opt == "Non-Tsunami (0)":
    mask &= (df_fact["tsunami"] == 0)

df_filtered = df_fact[mask].copy()

# ==============================================================================
# HEADER & KPI SUMMARY CARDS (FILTERED VS TOTAL DATABASE)
# ==============================================================================
st.title("🌍 Time-Windowed Earthquake Analytics Platform")
st.caption("Powered by USGS REST API → PySpark (Colab) → Supabase PostgreSQL → Streamlit Cloud")

total_db = len(df_fact)
filtered_cnt = len(df_filtered)
avg_mag = df_filtered["magnitude"].mean() if filtered_cnt > 0 else 0.0
max_mag_val = df_filtered["magnitude"].max() if filtered_cnt > 0 else 0.0
tsunami_cnt = int(df_filtered["tsunami"].sum()) if filtered_cnt > 0 else 0

c1, c2, c3, c4, c5 = st.columns(5)
c1.metric("Filtered Events", f"{filtered_cnt:,}", f"dari {total_db:,} total DB")
c2.metric("Total Database", f"{total_db:,}")
c3.metric("Rata-rata Magnitudo", f"{avg_mag:.2f}")
c4.metric("Magnitudo Maksimum", f"{max_mag_val:.2f}")
c5.metric("Peringatan Tsunami", f"{tsunami_cnt:,}")

st.markdown("---")

# ==============================================================================
# MULTI-VIEW TABS
# ==============================================================================
tab1, tab2, tab3, tab4 = st.tabs([
    "📊 Overview & Tren",
    "🗺️ Peta Episentrum",
    "🔍 Data Explorer",
    "🛡️ Pipeline Run History"
])

with tab1:
    if df_filtered.empty:
        st.info("Tidak ada data yang cocok dengan kombinasi filter saat ini.")
    else:
        # Time-Series Trend (UTC Daily)
        df_daily = df_filtered.groupby("utc_date").agg(
            event_count=("event_id", "count"),
            avg_mag=("magnitude", "mean")
        ).reset_index()

        fig_trend = px.line(
            df_daily, x="utc_date", y="event_count", markers=True,
            title="Tren Jumlah Kejadian Harian (UTC)",
            labels={"utc_date": "Tanggal (UTC)", "event_count": "Jumlah Kejadian"}
        )
        st.plotly_chart(fig_trend, use_container_width=True)

        # Distribusi Magnitudo & Kedalaman
        col_a, col_b = st.columns(2)
        with col_a:
            fig_mag = px.histogram(
                df_filtered, x="magnitude", color="magnitude_category", nbins=30,
                title="Distribusi Magnitudo",
                labels={"magnitude": "Magnitudo", "magnitude_category": "Kategori"}
            )
            st.plotly_chart(fig_mag, use_container_width=True)

        with col_b:
            fig_depth = px.box(
                df_filtered, x="depth_category", y="depth_km", color="depth_category",
                title="Distribusi Kedalaman per Zona (km)",
                labels={"depth_category": "Zona Kedalaman", "depth_km": "Kedalaman (km)"}
            )
            st.plotly_chart(fig_depth, use_container_width=True)

        # Top 15 Affected Countries / Regions
        top_regions = (
            df_filtered.groupby("country_region")
            .size()
            .reset_index(name="event_count")
            .sort_values("event_count", ascending=False)
            .head(15)
        )
        fig_reg = px.bar(
            top_regions, x="event_count", y="country_region", orientation="h",
            title="Top 15 Wilayah / Negara Terdampak",
            labels={"event_count": "Jumlah Kejadian", "country_region": "Wilayah"}
        )
        fig_reg.update_layout(yaxis=dict(autorange="reversed"))
        st.plotly_chart(fig_reg, use_container_width=True)

with tab2:
    if df_filtered.empty:
        st.info("Tidak ada titik koordinat untuk ditampilkan.")
    else:
        st.subheader("Peta Interaktif Episentrum Gempa")
        df_map = df_filtered.copy()
        df_map["marker_size"] = df_map["magnitude"].clip(lower=0.5) * 3

        fig_map = px.scatter_geo(
            df_map,
            lat="latitude",
            lon="longitude",
            color="magnitude_category",
            size="marker_size",
            hover_name="place_raw",
            hover_data={
                "magnitude": ":.2f",
                "depth_km": ":.1f",
                "depth_category": True,
                "event_time_utc": True,
                "tsunami": True,
                "marker_size": False
            },
            projection="natural earth",
            title="Sebaran Geografis Episentrum (Ukuran = Magnitudo)"
        )
        fig_map.update_layout(height=600)
        st.plotly_chart(fig_map, use_container_width=True)

with tab3:
    st.subheader("Searchable Data Explorer")
    search_text = st.text_input("Cari lokasi, wilayah, atau Event ID:", "")
    df_explore = df_filtered.copy()
    if search_text:
        s = search_text.lower()
        df_explore = df_explore[
            df_explore["place_raw"].fillna("").str.lower().str.contains(s) |
            df_explore["country_region"].fillna("").str.lower().str.contains(s) |
            df_explore["event_id"].fillna("").str.lower().str.contains(s)
        ]
    st.write(f"Menampilkan **{len(df_explore):,}** baris data:")
    st.dataframe(df_explore, use_container_width=True, height=450)

with tab4:
    st.subheader("Pipeline Run-Audit History")
    st.caption("Catatan eksekusi ETL dari tabel `pipeline_run_audit` di Supabase.")
    st.dataframe(df_audit, use_container_width=True)
