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
# HELPER UTILITIES
# ==============================================================================
def to_utc_timestamp(dt) -> pd.Timestamp:
    """Pastikan datetime dari slider selalu bertipe UTC tz-aware."""
    ts = pd.Timestamp(dt)
    return ts.tz_localize("UTC") if ts.tzinfo is None else ts.tz_convert("UTC")


def build_ordered_options(series: pd.Series, preferred_order: list[str]) -> list[str]:
    """Pertahankan urutan kategori standar tanpa membuang kategori baru di luar daftar."""
    unique_vals = series.dropna().unique().tolist()
    ordered = [c for c in preferred_order if c in unique_vals]
    extras = sorted(c for c in unique_vals if c not in preferred_order)
    return ordered + extras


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


def run_query(query: str) -> pd.DataFrame:
    """Eksekusi query dengan jaminan koneksi selalu ditutup meski terjadi error."""
    conn = get_connection()
    try:
        return pd.read_sql(query, conn)
    finally:
        conn.close()


def safe_load(loader_fn) -> pd.DataFrame:
    """Fallback ke DataFrame kosong jika tabel opsional/summary belum terisi."""
    try:
        return loader_fn()
    except Exception:
        return pd.DataFrame()


@st.cache_data(ttl=300)
def load_fact_data() -> pd.DataFrame:
    query = """
        SELECT
            event_id, event_time_utc, utc_date, utc_hour, day_of_week,
            magnitude, magnitude_category, depth_km, depth_category,
            latitude, longitude, place_raw, country_region,
            tsunami, alert_level, event_type, significance, run_id
        FROM earthquakes_fact
        ORDER BY event_time_utc DESC;
    """
    df = run_query(query)
    if df.empty:
        return df

    df["event_time_utc"] = pd.to_datetime(df["event_time_utc"], utc=True)
    df["utc_date"] = pd.to_datetime(df["utc_date"]).dt.date
    df["magnitude"] = pd.to_numeric(df["magnitude"], errors="coerce")
    df["depth_km"] = pd.to_numeric(df["depth_km"], errors="coerce")
    df["tsunami"] = df["tsunami"].fillna(0).astype(int)

    # Normalisasi kolom nullable agar baris dengan NULL tidak terbuang oleh filter
    df["alert_level"] = df["alert_level"].fillna("None").replace("", "None")
    df["event_type"] = df["event_type"].fillna("Unknown").replace("", "Unknown")
    df["country_region"] = df["country_region"].fillna("Unknown").replace("", "Unknown")
    df["magnitude_category"] = df["magnitude_category"].fillna("Unknown").replace("", "Unknown")
    df["depth_category"] = df["depth_category"].fillna("Unknown").replace("", "Unknown")
    return df


@st.cache_data(ttl=300)
def load_agg_magnitude() -> pd.DataFrame:
    query = """
        SELECT
            magnitude_category, event_count, avg_magnitude,
            max_magnitude, avg_depth_km, tsunami_count, updated_at_utc
        FROM agg_by_magnitude
        ORDER BY event_count DESC;
    """
    return run_query(query)


@st.cache_data(ttl=300)
def load_agg_depth() -> pd.DataFrame:
    query = """
        SELECT
            depth_category, event_count, avg_magnitude,
            avg_depth_km, avg_significance, tsunami_count, updated_at_utc
        FROM agg_by_depth
        ORDER BY event_count DESC;
    """
    return run_query(query)


@st.cache_data(ttl=300)
def load_agg_utc_trend() -> pd.DataFrame:
    query = """
        SELECT
            utc_date, utc_hour, event_count,
            avg_magnitude, max_magnitude, updated_at_utc
        FROM agg_utc_trend
        ORDER BY utc_date ASC, utc_hour ASC;
    """
    df = run_query(query)
    if not df.empty:
        df["utc_date"] = pd.to_datetime(df["utc_date"]).dt.date
    return df


@st.cache_data(ttl=300)
def load_agg_region() -> pd.DataFrame:
    query = """
        SELECT
            country_region, event_count, avg_magnitude,
            max_magnitude, avg_depth_km, tsunami_count, updated_at_utc
        FROM agg_by_region
        ORDER BY event_count DESC;
    """
    return run_query(query)


@st.cache_data(ttl=300)
def load_audit_data() -> pd.DataFrame:
    query = """
        SELECT
            run_id, window_start_utc, window_end_utc,
            raw_count, clean_count, rejected_count,
            execution_duration_sec, status, error_message, executed_at_utc
        FROM pipeline_run_audit
        ORDER BY executed_at_utc DESC;
    """
    return run_query(query)


@st.cache_data(ttl=300)
def load_quarantine_summary() -> pd.DataFrame:
    query = """
        SELECT
            rejection_reason,
            COUNT(*) AS rejected_count
        FROM earthquakes_quarantine
        GROUP BY rejection_reason
        ORDER BY rejected_count DESC;
    """
    return run_query(query)


@st.cache_data(ttl=300)
def load_quarantine_data() -> pd.DataFrame:
    query = """
        SELECT
            quarantine_id, run_id, event_id, event_time_raw,
            magnitude_raw, depth_raw, latitude_raw, longitude_raw,
            place_raw, rejection_reason, quarantined_at_utc
        FROM earthquakes_quarantine
        ORDER BY quarantined_at_utc DESC
        LIMIT 500;
    """
    return run_query(query)


# ==============================================================================
# SIDEBAR REFRESH & LOAD DATA
# ==============================================================================
st.sidebar.header("🔎 Filter Analitik")

if st.sidebar.button("🔄 Refresh Data dari Supabase", use_container_width=True):
    st.cache_data.clear()
    st.rerun()

try:
    df_fact = load_fact_data()
    df_audit = load_audit_data()
except Exception as e:
    st.error(f"Gagal terhubung ke Supabase: {e}")
    st.stop()

# Load summary & quarantine tables secara aman
df_agg_mag = safe_load(load_agg_magnitude)
df_agg_depth = safe_load(load_agg_depth)
df_agg_trend = safe_load(load_agg_utc_trend)
df_agg_region = safe_load(load_agg_region)
df_quarantine_summary = safe_load(load_quarantine_summary)
df_quarantine = safe_load(load_quarantine_data)

if df_fact.empty:
    st.warning("Tabel earthquakes_fact masih kosong. Jalankan pipeline ETL Colab terlebih dahulu.")
    st.stop()


# ==============================================================================
# SIDEBAR: RICH INTERACTIVE FILTERS
# ==============================================================================
# 1. UTC Date / Time Range Filter (aman jika hanya 1 data / min == max)
min_dt = df_fact["event_time_utc"].min().to_pydatetime()
max_dt = df_fact["event_time_utc"].max().to_pydatetime()

if min_dt < max_dt:
    date_range = st.sidebar.slider(
        "Rentang Waktu (UTC)",
        min_value=min_dt,
        max_value=max_dt,
        value=(min_dt, max_dt),
        format="YYYY-MM-DD HH:mm"
    )
else:
    st.sidebar.caption(f"Rentang Waktu (UTC): {min_dt.strftime('%Y-%m-%d %H:%M')} (tunggal)")
    date_range = (min_dt, max_dt)

# 2. Country / Region Filter (Searchable Multi-select)
all_regions = sorted(df_fact["country_region"].unique().tolist())
selected_regions = st.sidebar.multiselect(
    "Negara / Wilayah (Kosong = Semua)",
    options=all_regions,
    default=[]
)

# 3. Magnitude Filters (Slider + Category)
min_mag = float(df_fact["magnitude"].min())
max_mag = float(df_fact["magnitude"].max())

if min_mag < max_mag:
    mag_range = st.sidebar.slider(
        "Rentang Magnitudo",
        min_value=min_mag,
        max_value=max_mag,
        value=(min_mag, max_mag),
        step=0.1
    )
else:
    st.sidebar.caption(f"Magnitudo: {min_mag:.1f} (tunggal)")
    mag_range = (min_mag, max_mag)

avail_mag_cats = build_ordered_options(
    df_fact["magnitude_category"],
    ["Minor", "Light", "Moderate", "Strong", "Major", "Great"]
)
selected_mag_cats = st.sidebar.multiselect(
    "Kategori Magnitudo",
    options=avail_mag_cats,
    default=avail_mag_cats
)

# 4. Depth Filters (Slider + Category)
min_depth = float(df_fact["depth_km"].min())
max_depth = float(df_fact["depth_km"].max())

if min_depth < max_depth:
    depth_range = st.sidebar.slider(
        "Rentang Kedalaman (km)",
        min_value=min_depth,
        max_value=max_depth,
        value=(min_depth, max_depth),
        step=1.0
    )
else:
    st.sidebar.caption(f"Kedalaman: {min_depth:.1f} km (tunggal)")
    depth_range = (min_depth, max_depth)

avail_depth_cats = build_ordered_options(
    df_fact["depth_category"],
    ["Shallow", "Intermediate", "Deep"]
)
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

all_alerts = build_ordered_options(
    df_fact["alert_level"],
    ["None", "green", "yellow", "orange", "red"]
)
selected_alerts = st.sidebar.multiselect(
    "Alert Level",
    options=all_alerts,
    default=all_alerts
)

all_types = sorted(df_fact["event_type"].unique().tolist())
selected_types = st.sidebar.multiselect(
    "Tipe Kejadian (Event Type)",
    options=all_types,
    default=all_types
)

# Terapkan seluruh filter dengan perbandingan UTC yang konsisten
start_ts = to_utc_timestamp(date_range[0])
end_ts = to_utc_timestamp(date_range[1])

mask = (
    (df_fact["event_time_utc"] >= start_ts) &
    (df_fact["event_time_utc"] <= end_ts) &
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
tab1, tab2, tab3, tab4, tab5 = st.tabs([
    "📊 Overview & Tren",
    "🗺️ Peta Episentrum",
    "⚡ Warehouse Summaries",
    "🔍 Data Explorer",
    "🛡️ Pipeline Audit & QA"
])

# ------------------------------------------------------------------------------
# TAB 1: OVERVIEW & TREN (DINAMIS MENGIKUTI FILTER SIDEBAR)
# ------------------------------------------------------------------------------
with tab1:
    if df_filtered.empty:
        st.info("Tidak ada data yang cocok dengan kombinasi filter saat ini.")
    else:
        # Time-Series Trend (UTC Daily)
        df_daily = (
            df_filtered.groupby("utc_date", as_index=False)
            .agg(
                event_count=("event_id", "count"),
                avg_mag=("magnitude", "mean")
            )
            .sort_values("utc_date")
        )

        fig_trend = px.line(
            df_daily,
            x="utc_date",
            y="event_count",
            markers=True,
            title="Tren Jumlah Kejadian Harian (UTC)",
            labels={"utc_date": "Tanggal (UTC)", "event_count": "Jumlah Kejadian"},
            hover_data={"avg_mag": ":.2f"}
        )
        st.plotly_chart(fig_trend, use_container_width=True)

        # Distribusi Magnitudo & Kedalaman
        col_a, col_b = st.columns(2)
        with col_a:
            fig_mag = px.histogram(
                df_filtered,
                x="magnitude",
                color="magnitude_category",
                category_orders={"magnitude_category": avail_mag_cats},
                nbins=30,
                title="Distribusi Magnitudo",
                labels={"magnitude": "Magnitudo", "magnitude_category": "Kategori"}
            )
            st.plotly_chart(fig_mag, use_container_width=True)

        with col_b:
            fig_depth = px.box(
                df_filtered,
                x="depth_category",
                y="depth_km",
                color="depth_category",
                category_orders={"depth_category": avail_depth_cats},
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
            top_regions,
            x="event_count",
            y="country_region",
            orientation="h",
            title="Top 15 Wilayah / Negara Terdampak",
            labels={"event_count": "Jumlah Kejadian", "country_region": "Wilayah"}
        )
        fig_reg.update_layout(yaxis=dict(autorange="reversed"))
        st.plotly_chart(fig_reg, use_container_width=True)

# ------------------------------------------------------------------------------
# TAB 2: PETA EPISENTRUM
# ------------------------------------------------------------------------------
with tab2:
    df_map = df_filtered.dropna(subset=["latitude", "longitude"]).copy()
    if df_map.empty:
        st.info("Tidak ada titik koordinat untuk ditampilkan.")
    else:
        st.subheader("Peta Interaktif Episentrum Gempa")
        df_map["marker_size"] = df_map["magnitude"].clip(lower=0.5) * 3

        fig_map = px.scatter_geo(
            df_map,
            lat="latitude",
            lon="longitude",
            color="magnitude_category",
            category_orders={"magnitude_category": avail_mag_cats},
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

# ------------------------------------------------------------------------------
# TAB 3: WAREHOUSE PRE-AGGREGATED SUMMARIES (4 TABEL agg_*)
# ------------------------------------------------------------------------------
with tab3:
    st.subheader("Warehouse Pre-Aggregated Summary Tables")
    st.caption(
        "Tampilan ini membaca langsung 4 tabel agregasi di Supabase "
        "(`agg_by_magnitude`, `agg_by_depth`, `agg_utc_trend`, `agg_by_region`) "
        "untuk performa kueri cepat pada dataset besar (tidak terpengaruh filter sidebar)."
    )

    col_s1, col_s2 = st.columns(2)

    # 1. agg_by_magnitude
    with col_s1:
        st.markdown("**1. Ringkasan per Kategori Magnitudo (`agg_by_magnitude`)**")
        if df_agg_mag.empty:
            st.info("Tabel `agg_by_magnitude` belum terisi.")
        else:
            mag_order = build_ordered_options(
                df_agg_mag["magnitude_category"],
                ["Minor", "Light", "Moderate", "Strong", "Major", "Great"]
            )
            fig_agg_mag = px.bar(
                df_agg_mag,
                x="magnitude_category",
                y="event_count",
                color="magnitude_category",
                category_orders={"magnitude_category": mag_order},
                hover_data={
                    "avg_magnitude": ":.2f",
                    "max_magnitude": ":.2f",
                    "avg_depth_km": ":.1f",
                    "tsunami_count": True
                },
                title="Jumlah Kejadian per Kategori Magnitudo",
                labels={"magnitude_category": "Kategori", "event_count": "Jumlah Kejadian"}
            )
            st.plotly_chart(fig_agg_mag, use_container_width=True)
            st.dataframe(df_agg_mag, use_container_width=True)

    # 2. agg_by_depth
    with col_s2:
        st.markdown("**2. Ringkasan per Zona Kedalaman (`agg_by_depth`)**")
        if df_agg_depth.empty:
            st.info("Tabel `agg_by_depth` belum terisi.")
        else:
            depth_order = build_ordered_options(
                df_agg_depth["depth_category"],
                ["Shallow", "Intermediate", "Deep"]
            )
            fig_agg_depth = px.bar(
                df_agg_depth,
                x="depth_category",
                y="event_count",
                color="depth_category",
                category_orders={"depth_category": depth_order},
                hover_data={
                    "avg_magnitude": ":.2f",
                    "avg_depth_km": ":.1f",
                    "avg_significance": ":.1f",
                    "tsunami_count": True
                },
                title="Jumlah Kejadian per Zona Kedalaman",
                labels={"depth_category": "Zona Kedalaman", "event_count": "Jumlah Kejadian"}
            )
            st.plotly_chart(fig_agg_depth, use_container_width=True)
            st.dataframe(df_agg_depth, use_container_width=True)

    st.markdown("---")

    # 3. agg_utc_trend
    st.markdown("**3. Pola Aktivitas Harian & Per Jam UTC (`agg_utc_trend`)**")
    if df_agg_trend.empty:
        st.info("Tabel `agg_utc_trend` belum terisi.")
    else:
        col_t1, col_t2 = st.columns(2)
        with col_t1:
            df_hourly = (
                df_agg_trend.groupby("utc_hour", as_index=False)
                .agg(
                    total_events=("event_count", "sum"),
                    avg_mag=("avg_magnitude", "mean")
                )
                .sort_values("utc_hour")
            )
            fig_hourly = px.bar(
                df_hourly,
                x="utc_hour",
                y="total_events",
                title="Distribusi Aktivitas Gempa per Jam UTC (0–23)",
                labels={"utc_hour": "Jam (UTC)", "total_events": "Total Kejadian"},
                hover_data={"avg_mag": ":.2f"}
            )
            fig_hourly.update_xaxes(dtick=1)
            st.plotly_chart(fig_hourly, use_container_width=True)

        with col_t2:
            pivot_trend = df_agg_trend.pivot_table(
                index="utc_date",
                columns="utc_hour",
                values="event_count",
                aggfunc="sum",
                fill_value=0
            )
            fig_heat = px.imshow(
                pivot_trend,
                aspect="auto",
                color_continuous_scale="YlOrRd",
                title="Heatmap Aktivitas Gempa (Tanggal vs Jam UTC)",
                labels={"x": "Jam (UTC)", "y": "Tanggal (UTC)", "color": "Kejadian"}
            )
            st.plotly_chart(fig_heat, use_container_width=True)

    st.markdown("---")

    # 4. agg_by_region
    st.markdown("**4. Ringkasan Wilayah Terdampak (`agg_by_region`)**")
    if df_agg_region.empty:
        st.info("Tabel `agg_by_region` belum terisi.")
    else:
        top_agg_reg = df_agg_region.head(15)
        fig_agg_reg = px.bar(
            top_agg_reg,
            x="event_count",
            y="country_region",
            orientation="h",
            color="avg_magnitude",
            color_continuous_scale="Viridis",
            hover_data={
                "max_magnitude": ":.2f",
                "avg_depth_km": ":.1f",
                "tsunami_count": True
            },
            title="Top 15 Wilayah (Pre-Aggregated — Warna = Rata-rata Magnitudo)",
            labels={
                "event_count": "Jumlah Kejadian",
                "country_region": "Wilayah",
                "avg_magnitude": "Avg Mag"
            }
        )
        fig_agg_reg.update_layout(yaxis=dict(autorange="reversed"))
        st.plotly_chart(fig_agg_reg, use_container_width=True)
        st.dataframe(df_agg_region, use_container_width=True, height=350)

# ------------------------------------------------------------------------------
# TAB 4: DATA EXPLORER
# ------------------------------------------------------------------------------
with tab4:
    st.subheader("Searchable Data Explorer")
    search_text = st.text_input("Cari lokasi, wilayah, atau Event ID:", "")
    df_explore = df_filtered.copy()
    if search_text.strip():
        s = search_text.strip().lower()
        df_explore = df_explore[
            df_explore["place_raw"].fillna("").str.lower().str.contains(s, regex=False) |
            df_explore["country_region"].fillna("").str.lower().str.contains(s, regex=False) |
            df_explore["event_id"].fillna("").str.lower().str.contains(s, regex=False)
        ]
    st.write(f"Menampilkan **{len(df_explore):,}** baris data:")
    st.dataframe(df_explore, use_container_width=True, height=450)

# ------------------------------------------------------------------------------
# TAB 5: PIPELINE AUDIT & DATA QUALITY (QUARANTINE)
# ------------------------------------------------------------------------------
with tab5:
    st.subheader("Pipeline Run-Audit History")
    st.caption("Catatan eksekusi ETL dari tabel `pipeline_run_audit` di Supabase.")

    if df_audit.empty:
        st.info("Belum ada riwayat eksekusi di `pipeline_run_audit`.")
    else:
        latest_run = df_audit.iloc[0]
        a1, a2, a3, a4 = st.columns(4)
        a1.metric("Total Pipeline Runs", f"{len(df_audit):,}")
        a2.metric("Status Run Terakhir", str(latest_run["status"]))
        a3.metric("Clean (Run Terakhir)", f"{int(latest_run['clean_count']):,}")
        a4.metric("Rejected (Run Terakhir)", f"{int(latest_run['rejected_count']):,}")

        st.dataframe(df_audit, use_container_width=True)

    st.markdown("---")
    st.subheader("Data Quality: Rejection-Reason Summary")
    st.caption("Rekapitulasi jumlah data yang ditolak per alasan validasi dari seluruh tabel `earthquakes_quarantine`.")

    if df_quarantine_summary.empty:
        st.info("Belum ada data anomali / karantina yang tercatat.")
    else:
        col_q1, col_q2 = st.columns([1, 1.3])
        with col_q1:
            st.dataframe(df_quarantine_summary, use_container_width=True)
        with col_q2:
            fig_rej = px.bar(
                df_quarantine_summary,
                x="rejected_count",
                y="rejection_reason",
                orientation="h",
                title="Distribusi Alasan Penolakan (Rejection Reasons)",
                labels={"rejected_count": "Jumlah Baris", "rejection_reason": "Alasan Penolakan"}
            )
            fig_rej.update_layout(yaxis=dict(autorange="reversed"))
            st.plotly_chart(fig_rej, use_container_width=True)

    st.markdown("---")
    st.subheader("Quarantined / Rejected Records (Detail)")
    st.caption("Detail data anomali terbaru (maks. 500 baris dari `earthquakes_quarantine`).")
    if df_quarantine.empty:
        st.info("Tidak ada data karantina.")
    else:
        st.dataframe(df_quarantine, use_container_width=True)
