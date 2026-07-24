import streamlit as st
import streamlit.components.v1 as components
import pandas as pd
import re
from validator import run_validation, build_validation_reports
from product_mapping import generate_product_mapping_report
from googl_maps_checked_status import check_missing_stores
from duplicate_checker import run_duplicate_check
import tempfile
import os
import shutil
import math
from datetime import date

# streamlit run app.py
# changes By Kapil Joshi 03/07/2026
# large-file support: upload limit raised + local path option

st.set_page_config(page_title="RMS Data Validator", layout="wide", page_icon="📊")

st.markdown("""
<style>
    .main-header {
        background: linear-gradient(135deg, #0ea5e9 0%, #6366f1 100%);
        padding: 1.4rem 2rem; border-radius: 16px; color: white;
        margin-bottom: 1.5rem; box-shadow: 0 8px 24px rgba(99,102,241,0.25);
    }
    .main-header h1 { margin: 0; font-size: 1.9rem; font-weight: 700; }
    .main-header p { margin: 0.4rem 0 0; opacity: 0.92; font-size: 0.95rem; }
    div[data-testid="stMetric"] {
        background: #1e293b; padding: 14px 18px; border-radius: 12px;
        border: 1px solid #334155;
    }
    div[data-testid="stMetric"] label,
    div[data-testid="stMetric"] [data-testid="stMetricLabel"] {
        color: #94a3b8 !important;
    }
    div[data-testid="stMetric"] [data-testid="stMetricValue"] {
        color: #ffffff !important;
    }
    .stTabs [data-baseweb="tab-list"] { gap: 8px; }
    .stTabs [data-baseweb="tab"] {
        background: #1e293b; border-radius: 10px 10px 0 0;
        padding: 10px 20px; border: 1px solid #334155;
        color: #94a3b8 !important;
    }
    .stTabs [data-baseweb="tab"][aria-selected="true"] {
        background: #334155 !important;
        color: #ffffff !important;
        border-bottom: 2px solid #6366f1 !important;
    }
    div[data-testid="stAlert"] {
        background-color: #1e293b !important;
        color: #e2e8f0 !important;
        border: 1px solid #334155 !important;
        border-radius: 12px !important;
    }
    div[data-testid="stAlert"] p, div[data-testid="stAlert"] div {
        color: #e2e8f0 !important;
    }
</style>
<div class="main-header">
    <h1>📊 Data Validator</h1>
    <p>Validation • Google Maps Store Check • Product Mapping — all in one dashboard</p>
</div>
""", unsafe_allow_html=True)

tab_val, tab_maps, tab_map = st.tabs([
    "📋 Data Validation",
    "🗺️ Store Status Check",
    "🛒 Product Mapping",
])


def _save_upload(uploaded_file):
    """Save Streamlit upload to a temp file; returns (path, display_name)."""
    suffix = '.' + uploaded_file.name.split('.')[-1]
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        # Chunked write — large files me memory pressure kam
        uploaded_file.seek(0)
        shutil.copyfileobj(uploaded_file, tmp, length=8 * 1024 * 1024)
        return tmp.name, uploaded_file.name


def _resolve_file(mode, uploaded_file, path_text, label="File"):
    """
    Returns (path, display_name, is_temp).
    is_temp=True => caller should delete the path after use.
    """
    if mode == "Upload":
        if uploaded_file is None:
            return None, None, False
        path, name = _save_upload(uploaded_file)
        return path, name, True

    path = (path_text or "").strip().strip('"').strip("'")
    if not path:
        return None, None, False
    if not os.path.isfile(path):
        raise FileNotFoundError(f"{label} nahi mili: {path}")
    return path, os.path.basename(path), False


with tab_val:
    # ============================================================
    # VALIDATION SECTION
    # ============================================================
    st.caption(
        "Bade files (200MB+) ke liye **Local Path** mode use karein — "
        "browser upload ki limit / memory issue nahi aayegi. "
        "Upload mode ab tak ~2 GB allow karta hai."
    )

    val_mode = st.radio(
        "📂 File input mode (Validation)",
        ["Upload", "Local Path"],
        horizontal=True,
        key="val_mode",
    )

    if val_mode == "Upload":
        uploaded_file1 = st.file_uploader(
            "📁 Upload Current Dataset (CSV or TXT)", type=["csv", "txt"], key="file1"
        )
        uploaded_file2 = st.file_uploader(
            "📁 Upload Previous Dataset (CSV or TXT)", type=["csv", "txt"], key="file2"
        )
        path1_text = path2_text = ""
    else:
        uploaded_file1 = uploaded_file2 = None
        path1_text = st.text_input(
            "📁 Current Dataset full path",
            placeholder=r"C:\Users\...\2026_06_BobEvans.txt",
            key="path1",
        )
        path2_text = st.text_input(
            "📁 Previous Dataset full path",
            placeholder=r"C:\Users\...\2026_05_BobEvans.txt",
            key="path2",
        )

    country = st.selectbox(
        "🌍 Select Country",
        ["USA", "India", "Germany", "UK", "CA", "PH", "AUS", "NZ", "FRA", "Spain", "IE"],
    )
    ftype = st.selectbox(
        "🌍 Select File Type",
        ["FRG", "RMS", "TRICITY", "POLLO_CAMPERO", "TMAD", "Caseys", "YellowCab", "FarmerBoys", "Ayvaz", "LPH"],
    )

    ready_val = (
        (val_mode == "Upload" and uploaded_file1 and uploaded_file2)
        or (val_mode == "Local Path" and path1_text.strip() and path2_text.strip())
    )
    
    ready_dup = (
        (val_mode == "Upload" and uploaded_file1 is not None)
        or (val_mode == "Local Path" and path1_text.strip() != "")
    )

    btn_col1, btn_col2, btn_col3 = st.columns(3)
    run_val_clicked = btn_col1.button("✅ Run Validation", disabled=not ready_val, use_container_width=True)
    run_dup_clicked = btn_col2.button("🔍 Import Check", disabled=not ready_dup, use_container_width=True)
    clear_clicked = btn_col3.button("🗑️ Clear Reports", use_container_width=True)

    if clear_clicked:
        for k in ["val_summary", "val_log", "val_html_content", "val_txt_content", "val_missing_products_xlsx", "missing_stores", "val_current_file",
                  "dup_summary", "dup_txt_content", "dup_xlsx_bytes", "dup_zip_bytes", "dup_summary_prev", "dup_txt_content_prev", "dup_xlsx_bytes_prev", "dup_zip_bytes_prev"]:
            st.session_state.pop(k, None)
        st.rerun()

    if ready_val and run_val_clicked:
        temp1_path = temp2_path = None
        try:
            path1, name1, is_temp1 = _resolve_file(val_mode, uploaded_file1, path1_text, "Current file")
            path2, _, is_temp2 = _resolve_file(val_mode, uploaded_file2, path2_text, "Previous file")
            if is_temp1:
                temp1_path = path1
            if is_temp2:
                temp2_path = path2

            st.info("🚀 Running validation... Please wait.")
            log_text, missing_stores, missing_products_df, fuzzy_missing_products_df = run_validation(
                path1, path2, country, "output_summary.txt", ftype
            )

            st.session_state["val_log"] = log_text
            st.session_state["missing_stores"] = missing_stores
            st.session_state["val_current_file"] = name1 or os.path.basename(path1)

            val_txt_content, val_html_content, val_xlsx_bytes, val_summary = build_validation_reports(
                st.session_state["val_log"],
                missing_stores,
                st.session_state["val_current_file"],
                country,
                ftype,
                missing_products_df=missing_products_df,
                fuzzy_missing_products_df=fuzzy_missing_products_df,
            )
            st.session_state["val_summary"] = val_summary
            st.session_state["val_missing_products_xlsx"] = val_xlsx_bytes
            st.session_state["val_html_content"] = val_html_content
            st.session_state["val_txt_content"] = val_txt_content

            # Nayi validation pe purane Google Maps results clear
            for k in ["gmaps_results", "gmaps_folder", "gmaps_excel_bytes", "gmaps_excel_name"]:
                st.session_state.pop(k, None)
            
            st.toast("✅ Validation completed!")

        except Exception as e:
            st.error(f"❌ Error during validation: {e}")

        finally:
            for f in [temp1_path, temp2_path]:
                if f and os.path.exists(f):
                    os.remove(f)

    if ready_dup and run_dup_clicked:
        temp1_path = temp2_path = None
        try:
            path1, name1, is_temp1 = _resolve_file(val_mode, uploaded_file1, path1_text, "Current file")
            if is_temp1:
                temp1_path = path1

            st.info("🚀 Running SQL Import Check on Current file... Please wait.")
            dup_txt_content, dup_xlsx_bytes, dup_zip_bytes, dup_summary = run_duplicate_check(path1, ftype=ftype)

            st.session_state["dup_summary"] = dup_summary
            st.session_state["dup_txt_content"] = dup_txt_content
            st.session_state["dup_xlsx_bytes"] = dup_xlsx_bytes
            st.session_state["dup_zip_bytes"] = dup_zip_bytes

            # Optional: Previous file check if available
            has_prev = (val_mode == "Upload" and uploaded_file2 is not None) or (val_mode == "Local Path" and path2_text.strip() != "")
            if has_prev:
                path2, name2, is_temp2 = _resolve_file(val_mode, uploaded_file2, path2_text, "Previous file")
                if is_temp2:
                    temp2_path = path2
                st.info("🚀 Running SQL Import Check on Previous file... Please wait.")
                dup_txt_content_prev, dup_xlsx_bytes_prev, dup_zip_bytes_prev, dup_summary_prev = run_duplicate_check(path2, ftype=ftype)
                st.session_state["dup_summary_prev"] = dup_summary_prev
                st.session_state["dup_txt_content_prev"] = dup_txt_content_prev
                st.session_state["dup_xlsx_bytes_prev"] = dup_xlsx_bytes_prev
                st.session_state["dup_zip_bytes_prev"] = dup_zip_bytes_prev
            else:
                st.session_state.pop("dup_summary_prev", None)
                st.session_state.pop("dup_txt_content_prev", None)
                st.session_state.pop("dup_xlsx_bytes_prev", None)
                st.session_state.pop("dup_zip_bytes_prev", None)
            
            st.toast("✅ Import Check completed!")

        except Exception as e:
            st.error(f"❌ Error during Import Check: {e}")

        finally:
            for f in [temp1_path, temp2_path]:
                if f and os.path.exists(f):
                    os.remove(f)

    # Validation results — session se (rerun pe gayab na hon)
    if "val_summary" in st.session_state:
        vs = st.session_state["val_summary"]
        st.success("Validation completed successfully!")

        m1, m2, m3, m4, m5, m6 = st.columns(6)
        m1.metric("Current Rows", vs.get("current_rows", "—"))
        m2.metric("Previous Rows", vs.get("previous_rows", "—"))
        m3.metric("Current Stores", vs.get("current_stores", "—"))
        m4.metric("Missing Stores", vs.get("missing_stores", 0))
        m5.metric("Warnings", vs.get("warnings", 0))
        m6.metric("Errors", vs.get("errors", 0))

        if vs.get("Reports Folder"):
            st.info(
                f"Reports saved: `{vs['Reports Folder']}` | Month: `{vs.get('Report Month', '')}`"
            )

        has_xlsx = "val_missing_products_xlsx" in st.session_state and st.session_state["val_missing_products_xlsx"] is not None

        num_cols = 2
        if has_xlsx:
            num_cols += 1

        cols = st.columns(num_cols)
        curr_col = 0

        cols[curr_col].download_button(
            "Download TXT Report",
            data=st.session_state.get("val_txt_content", ""),
            file_name=os.path.basename(vs.get("TXT File", "validation.txt")),
            mime="text/plain",
            key="dl_val_txt",
        )
        curr_col += 1

        cols[curr_col].download_button(
            "Download HTML Report",
            data=st.session_state.get("val_html_content", ""),
            file_name=os.path.basename(vs.get("HTML File", "validation.html")),
            mime="text/html",
            key="dl_val_html",
        )
        curr_col += 1

        if has_xlsx:
            cols[curr_col].download_button(
                "Download Missing Products (Excel)",
                data=st.session_state["val_missing_products_xlsx"],
                file_name=f"Missing_Products_Report_{re.sub(r'[^A-Za-z0-9]+', '_', vs.get('competitor', 'RMS'))}_{vs.get('Report Month', '')}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                key="dl_val_missing_products_xlsx",
            )
            curr_col += 1

        st.markdown("### Validation Report Preview")
        components.html(st.session_state.get("val_html_content", ""), height=850, scrolling=True)

        missing_stores = st.session_state.get("missing_stores", [])
        if missing_stores:
            st.markdown("### Missing Stores (Previous me hain, Current me nahi)")
            st.dataframe(pd.DataFrame(missing_stores), use_container_width=True)
        else:
            st.info("Koi missing store nahi mila — sab stores current file me hain.")

    elif "val_log" in st.session_state:
        st.success("Validation completed!")
        st.code(st.session_state["val_log"], language="text")

    if "dup_summary" in st.session_state:
        ds = st.session_state["dup_summary"]
        st.success("Import Check completed successfully!")
        
        # Check if there is a previous dataset analysis to show
        has_prev_analysis = "dup_summary_prev" in st.session_state
        
        if has_prev_analysis:
            tab_curr, tab_prev = st.tabs(["📊 Current Dataset", "📊 Previous Dataset"])
        else:
            tab_curr = st.container()
            
        with tab_curr:
            st.subheader(f"Results for: {os.path.basename(ds.get('TXT File', 'Current File'))}")
            
            # KPI Metrics
            m1, m2, m3, m4, m5, m6 = st.columns(6)
            m1.metric("Total Rows", ds.get("total_rows", "—"))
            m2.metric("Skipped (Duplicates)", ds.get("skipped_rows", 0))
            m3.metric("SQL Warnings", ds.get("sql_warnings_count", 0))
            m4.metric("Unique PKs", ds.get("unique_pks", "—"))
            m5.metric("Harmless Duplicates", ds.get("harmless_duplicates", 0))
            m6.metric("Conflicting Duplicates", ds.get("conflicting_duplicates", 0))
            
            if ds.get("report_dir"):
                st.info(f"Reports saved in: `{ds['report_dir']}` | Month: `{ds.get('report_month', '')}`")
                
            # Download Buttons
            dl_cols = st.columns(3)
            # ZIP Download (Satisfies "Downloads folder me structural folders create krale")
            if st.session_state.get("dup_zip_bytes"):
                dl_cols[0].download_button(
                    "📥 Download Reports Folder (ZIP)",
                    data=st.session_state["dup_zip_bytes"],
                    file_name=os.path.basename(ds.get("ZIP File", "import_check_report.zip")),
                    mime="application/zip",
                    key="dl_dup_zip_curr",
                    use_container_width=True,
                    help="Downloads a ZIP file that recreates the full folder structure (Duplicates/Month/Competitor) in your local Downloads when extracted!"
                )
            if st.session_state.get("dup_xlsx_bytes"):
                dl_cols[1].download_button(
                    "📊 Download Excel Report",
                    data=st.session_state["dup_xlsx_bytes"],
                    file_name=os.path.basename(ds.get("Excel File", "import_check_analysis.xlsx")),
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    key="dl_dup_xlsx_curr",
                    use_container_width=True
                )
            dl_cols[2].download_button(
                "📝 Download Summary (TXT)",
                data=st.session_state.get("dup_txt_content", ""),
                file_name=os.path.basename(ds.get("TXT File", "import_check_summary.txt")),
                mime="text/plain",
                key="dl_dup_txt_curr",
                use_container_width=True
            )
            
            # Interactive Previews Tabs
            prev_tabs = st.tabs(["⚠️ SQL Warnings & Errors", "🚫 Skipped Rows (Duplicates)", "📋 TXT Log Output"])
            
            with prev_tabs[0]:
                if ds.get("sql_warnings_count", 0) > 0 and "sql_warnings_list" in ds:
                    st.markdown("#### SQL Warnings & Data Truncation Errors")
                    st.caption("These lines exceed varchar lengths or have empty values in NOT NULL columns. They will trigger SQL errors/truncation warnings during import.")
                    warn_df = pd.DataFrame(ds["sql_warnings_list"])
                    warn_df.columns = ["Line Number", "Store ID", "Product ID", "Column", "Warning Type", "Value", "SQL Limit", "Message"]
                    st.dataframe(warn_df, use_container_width=True, height=350)
                else:
                    st.success("✅ No SQL schema warnings or text truncation issues found! All fields fit perfectly within SQL schema limits.")
                    
            with prev_tabs[1]:
                if ds.get("skipped_rows", 0) > 0 and "skipped_rows_sample" in ds:
                    st.markdown("#### Skipped Duplicate Key Rows")
                    st.caption("These rows share primary keys with preceding lines. During `LOAD DATA LOCAL INFILE ... IGNORE`, these lines are skipped.")
                    skip_df = pd.DataFrame(ds["skipped_rows_sample"])
                    fixed_cols = ["Line Number", "Duplicate of Line", "Store ID", "Product Id", "Category", "Product", "Type", "SubType / Size"]
                    other_cols = [c for c in skip_df.columns if c not in fixed_cols]
                    skip_df = skip_df[fixed_cols + other_cols]
                    st.dataframe(skip_df, use_container_width=True, height=350)
                else:
                    st.success("✅ No duplicate key rows found! Every row has a unique primary key.")
                    
            with prev_tabs[2]:
                st.code(st.session_state.get("dup_txt_content", ""), language="text")

        if has_prev_analysis:
            with tab_prev:
                ds_prev = st.session_state["dup_summary_prev"]
                st.subheader(f"Results for: {os.path.basename(ds_prev.get('TXT File', 'Previous File'))}")
                
                # KPI Metrics
                pm1, pm2, pm3, pm4, pm5, pm6 = st.columns(6)
                pm1.metric("Total Rows", ds_prev.get("total_rows", "—"))
                pm2.metric("Skipped (Duplicates)", ds_prev.get("skipped_rows", 0))
                pm3.metric("SQL Warnings", ds_prev.get("sql_warnings_count", 0))
                pm4.metric("Unique PKs", ds_prev.get("unique_pks", "—"))
                pm5.metric("Harmless Duplicates", ds_prev.get("harmless_duplicates", 0))
                pm6.metric("Conflicting Duplicates", ds_prev.get("conflicting_duplicates", 0))
                
                if ds_prev.get("report_dir"):
                    st.info(f"Reports saved in: `{ds_prev['report_dir']}` | Month: `{ds_prev.get('report_month', '')}`")
                    
                # Download Buttons
                pdl_cols = st.columns(3)
                if st.session_state.get("dup_zip_bytes_prev"):
                    pdl_cols[0].download_button(
                        "📥 Download Prev Reports (ZIP)",
                        data=st.session_state["dup_zip_bytes_prev"],
                        file_name=os.path.basename(ds_prev.get("ZIP File", "import_check_report_prev.zip")),
                        mime="application/zip",
                        key="dl_dup_zip_prev",
                        use_container_width=True
                    )
                if st.session_state.get("dup_xlsx_bytes_prev"):
                    pdl_cols[1].download_button(
                        "📊 Download Prev Excel Report",
                        data=st.session_state["dup_xlsx_bytes_prev"],
                        file_name=os.path.basename(ds_prev.get("Excel File", "import_check_analysis_prev.xlsx")),
                        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        key="dl_dup_xlsx_prev",
                        use_container_width=True
                    )
                pdl_cols[2].download_button(
                    "📝 Download Prev Summary (TXT)",
                    data=st.session_state.get("dup_txt_content_prev", ""),
                    file_name=os.path.basename(ds_prev.get("TXT File", "import_check_summary_prev.txt")),
                    mime="text/plain",
                    key="dl_dup_txt_prev",
                    use_container_width=True
                )
                
                # Interactive Previews Tabs
                prev_tabs_prev = st.tabs(["⚠️ SQL Warnings & Errors", "🚫 Skipped Rows (Duplicates)", "📋 TXT Log Output"])
                
                with prev_tabs_prev[0]:
                    if ds_prev.get("sql_warnings_count", 0) > 0 and "sql_warnings_list" in ds_prev:
                        st.markdown("#### SQL Warnings & Data Truncation Errors")
                        st.caption("These lines exceed varchar lengths or have empty values in NOT NULL columns. They will trigger SQL errors/truncation warnings during import.")
                        warn_df_prev = pd.DataFrame(ds_prev["sql_warnings_list"])
                        warn_df_prev.columns = ["Line Number", "Store ID", "Product ID", "Column", "Warning Type", "Value", "SQL Limit", "Message"]
                        st.dataframe(warn_df_prev, use_container_width=True, height=350)
                    else:
                        st.success("✅ No SQL schema warnings or text truncation issues found!")
                        
                with prev_tabs_prev[1]:
                    if ds_prev.get("skipped_rows", 0) > 0 and "skipped_rows_sample" in ds_prev:
                        st.markdown("#### Skipped Duplicate Key Rows")
                        st.caption("These rows share primary keys with preceding lines. During `LOAD DATA LOCAL INFILE ... IGNORE`, these lines are skipped.")
                        skip_df_prev = pd.DataFrame(ds_prev["skipped_rows_sample"])
                        fixed_cols = ["Line Number", "Duplicate of Line", "Store ID", "Product Id", "Category", "Product", "Type", "SubType / Size"]
                        other_cols = [c for c in skip_df_prev.columns if c not in fixed_cols]
                        skip_df_prev = skip_df_prev[fixed_cols + other_cols]
                        st.dataframe(skip_df_prev, use_container_width=True, height=350)
                    else:
                        st.success("✅ No duplicate key rows found!")
                        
                with prev_tabs_prev[2]:
                    st.code(st.session_state.get("dup_txt_content_prev", ""), language="text")


# ============================================================
# GOOGLE MAPS STATUS CHECK (Missing Stores)
# ============================================================
with tab_maps:
    st.header("Google Maps Store Status Check")
    st.caption(
        "Validation ke baad jo stores **Current me missing** hain, unke liye Google Maps pe "
        "Permanently Closed / Temporarily Closed / Open status check + screenshot."
    )

    if "missing_stores" in st.session_state and st.session_state["missing_stores"]:
        missing_stores = st.session_state["missing_stores"]
        competitor_name = next(
            (s.get("Competitor") for s in missing_stores if s.get("Competitor")), "Unknown"
        )
        st.info(f"Competitor (file se): **{competitor_name}** | Missing stores: **{len(missing_stores)}**")

        col_h1, col_h2 = st.columns(2)
        with col_h1:
            headless_mode = st.checkbox(
                "Headless browser (background me chale)", value=True, key="gmaps_headless"
            )
        with col_h2:
            max_workers = st.slider(
                "Parallel browsers (threads)",
                min_value=1,
                max_value=8,
                value=min(5, max(1, len(missing_stores) // 50 + 2)),
                help="Zyada stores = zyada threads (max 8). Har thread apna Chrome chalata hai.",
                key="gmaps_workers",
            )

        if len(missing_stores) > 50:
            est_mins = round(len(missing_stores) * 12 / max_workers / 60, 1)
            st.caption(
                f"~{len(missing_stores)} stores × {max_workers} parallel browsers — "
                f"approx **{est_mins} min** lag sakte hain. Progress neeche live dikhega."
            )

        if st.button("🗺️ Check Missing Stores on Google Maps", key="run_gmaps"):
            progress_bar = st.progress(0)
            status_box = st.empty()
            stats_box = st.empty()

            def _progress(current, total, store, stats=None, workers=1):
                pct = current / total if total else 0
                progress_bar.progress(pct)
                stats = stats or {}
                status_box.markdown(
                    f"### ⏳ Checking stores: **{current} / {total}** ({round(pct * 100, 1)}%)\n"
                    f"Parallel browsers: **{workers}** | "
                    f"Last checked: Store `{store.get('Store ID', '')}`"
                )
                stats_box.info(
                    f"🟢 Open: **{stats.get('open', 0)}** | "
                    f"🟡 Temp Closed: **{stats.get('temp', 0)}** | "
                    f"🔴 Perm Closed: **{stats.get('deleted', 0)}** | "
                    f"⚪ Errors: **{stats.get('errors', 0)}** | "
                    f"Remaining: **{total - current}**"
                )

            try:
                with st.spinner(
                    f"Google Maps check chal raha hai ({max_workers} parallel browsers)..."
                ):
                    results, report_folder = check_missing_stores(
                        missing_stores,
                        progress_callback=_progress,
                        headless=headless_mode,
                        source_filename=st.session_state.get("val_current_file"),
                        max_workers=max_workers,
                    )

                progress_bar.empty()
                status_box.empty()
                stats_box.empty()

                st.session_state["gmaps_results"] = results
                st.session_state["gmaps_folder"] = report_folder

                if report_folder:
                     import io
                     excel_buffer = io.BytesIO()
                     pd.DataFrame(results).to_excel(excel_buffer, index=False)
                     st.session_state["gmaps_excel_bytes"] = excel_buffer.getvalue()
                     excel_buffer.close()
                     st.session_state["gmaps_excel_name"] = f"Store_Status_Summary_{date.today().isoformat()}.xlsx"

                st.success(f"✅ Google Maps check complete! Reports: `{report_folder}`")

            except Exception as e:
                st.error(f"❌ Google Maps check failed: {e}")

    elif "val_log" in st.session_state:
        st.info("Pehle validation run karein — agar missing stores honge to yahan dikhenge.")

    if "gmaps_results" in st.session_state:
        results = st.session_state["gmaps_results"]
        report_folder = st.session_state.get("gmaps_folder", "")

        deleted = sum(1 for r in results if r.get("Status Code") == "DELETED")
        temp_closed = sum(1 for r in results if r.get("Status Code") == "Temporarily Closed")
        open_count = sum(1 for r in results if r.get("Status Code") == "EXIST")
        errors = sum(1 for r in results if r.get("Status Code") == "ERROR")

        m1, m2, m3, m4, m5 = st.columns(5)
        m1.metric("Total Checked", len(results))
        m2.metric("Permanently Closed", deleted)
        m3.metric("Temporarily Closed", temp_closed)
        m4.metric("Open", open_count)
        m5.metric("Errors", errors)

        if report_folder:
            st.info(f"📁 Screenshots saved: `{report_folder}`")

        if "gmaps_excel_bytes" in st.session_state:
            st.download_button(
                "📥 Download Status Summary (Excel)",
                data=st.session_state["gmaps_excel_bytes"],
                file_name=st.session_state.get("gmaps_excel_name", "Store_Status.xlsx"),
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                key="dl_gmaps_excel",
            )

        st.markdown("### 📋 Summary Table")
        st.dataframe(
            pd.DataFrame(results)[
                ["Store ID", "Store Name", "City", "Status Label", "Store Address", "Error"]
            ],
            use_container_width=True,
            height=min(400, 35 * len(results) + 38),
        )

        st.markdown("### 📸 Store-wise Screenshots")
        page_size = 10
        total_pages = max(1, math.ceil(len(results) / page_size))
        if len(results) > page_size:
            page = st.number_input(
                f"Page (1–{total_pages}, {page_size} stores per page)",
                min_value=1,
                max_value=total_pages,
                value=1,
                key="gmaps_page",
            )
            start = (page - 1) * page_size
            page_results = results[start : start + page_size]
            st.caption(f"Showing {start + 1}–{min(start + page_size, len(results))} of {len(results)}")
        else:
            page_results = results

        for r in page_results:
            status = r.get("Status Label", "Unknown")
            icon = {"Open": "🟢", "Temporarily Closed": "🟡", "Permanently Closed": "🔴"}.get(status, "⚪")
            with st.expander(f"{icon} Store `{r.get('Store ID')}` — {status}", expanded=False):
                c1, c2 = st.columns([1, 1])
                with c1:
                    st.markdown(f"**Query:** `{r.get('Query', '')}`")
                    st.markdown(f"**Address:** {r.get('Store Address', '')}")
                    st.markdown(f"**City:** {r.get('City', '')} | **Zip:** {r.get('Zip Code', '')}")
                    st.markdown(f"**Competitor:** {r.get('Competitor', '')}")
                    if r.get("Error"):
                        st.error(r["Error"])
                with c2:
                    shot = r.get("Screenshot", "")
                    if shot and os.path.exists(shot):
                        st.image(shot, caption=os.path.basename(shot), use_container_width=True)
                    else:
                        st.warning("Screenshot available nahi.")

        if st.button("🗑️ Clear Google Maps Results", key="clear_gmaps"):
            for k in ["gmaps_results", "gmaps_folder", "gmaps_excel_bytes", "gmaps_excel_name"]:
                st.session_state.pop(k, None)
            st.rerun()


with tab_map:
    st.header("Product Mapping Validation")
    st.caption(
        "RMS file ka naam brand se match hota hai (fuzzy), phir uske products ko "
        "'RMS Core Item Mappings' Excel ke products se compare karta hai."
    )

    DEFAULT_MAPPING_PATH = os.path.join(os.path.dirname(__file__), "RMS Core Item Mappings_.xlsx")

    if os.path.exists(DEFAULT_MAPPING_PATH):
        st.info("✔️ Default mapping file use ho rahi hai: RMS Core Item Mappings_.xlsx (folder se)")
    else:
        st.warning("⚠️ 'RMS Core Item Mappings_.xlsx' folder me nahi mili. Neeche se upload / path den.")

    mapping_file = st.file_uploader(
        "📁 (Optional) Alag Core Item Mappings.xlsx upload karein",
        type=["xlsx"],
        key="mapping",
    )

    map_mode = st.radio(
        "📂 RMS file input mode",
        ["Upload", "Local Path"],
        horizontal=True,
        key="map_mode",
    )

    if map_mode == "Upload":
        rms_file = st.file_uploader(
            "📁 Upload RMS File (CSV or TXT)", type=["csv", "txt"], key="rms"
        )
        rms_path_text = ""
    else:
        rms_file = None
        rms_path_text = st.text_input(
            "📁 RMS File full path",
            placeholder=r"C:\Users\...\2026_06_BobEvans.txt",
            key="rms_path",
        )

    map_score = st.slider(
        "🎯 Minimum Match Score (%)",
        min_value=60,
        max_value=100,
        value=80,
        key="map_score",
    )

    has_mapping = mapping_file is not None or os.path.exists(DEFAULT_MAPPING_PATH)
    ready_map = (
        (map_mode == "Upload" and rms_file is not None)
        or (map_mode == "Local Path" and rms_path_text.strip())
    ) and has_mapping

    if ready_map and st.button("🚀 Generate Product Mapping Report"):
        map_temp = rms_temp = None
        try:
            if mapping_file is not None:
                map_temp, _ = _save_upload(mapping_file)
                mapping_path = map_temp
            else:
                mapping_path = DEFAULT_MAPPING_PATH

            rms_path, rms_name, is_rms_temp = _resolve_file(
                map_mode, rms_file, rms_path_text, "RMS file"
            )
            if is_rms_temp:
                rms_temp = rms_path

            with st.spinner("🔎 Matching brand & products..."):
                excel_bytes, html_content, summary = generate_product_mapping_report(
                    rms_path,
                    mapping_path,
                    rms_name,
                    map_score,
                )

            st.session_state["map_excel_bytes"] = excel_bytes
            st.session_state["map_html_content"] = html_content
            st.session_state["map_excel_name"] = summary["Excel File"]
            st.session_state["map_html_name"] = summary["HTML File"]
            st.session_state["map_summary"] = summary

        except Exception as e:
            st.error(f"❌ {e}")

        finally:
            for f in [map_temp, rms_temp]:
                if f and os.path.exists(f):
                    os.remove(f)

    # Results + downloads — session se, jab tak naya run na ho
    if "map_summary" in st.session_state:
        summary = st.session_state["map_summary"]
        html_content = st.session_state["map_html_content"]

        st.success(f"✅ Brand matched: {summary['Brand']} ({summary['Brand Score']}%)")
        if summary.get("Reports Folder"):
            st.info(
                f"📁 Reports saved in folder: `{summary['Reports Folder']}`\n\n"
                f"- Month: `{summary.get('Report Month', '')}`\n"
                f"- Excel: `{os.path.basename(summary.get('Excel File', ''))}`\n"
                f"- HTML: `{os.path.basename(summary.get('HTML File', ''))}`"
            )

        c1, c2, c3, c4 = st.columns(4)
        c5, c6, c7, c8 = st.columns(4)
        c1.metric("Core Products", summary["Core Products"])
        c2.metric("RMS Products", summary["RMS Products"])
        c3.metric("Matched", summary["Matched"])
        c4.metric("Match %", f"{summary['Match %']}%")
        c5.metric("Missing", summary["Missing"])
        c6.metric("Extra", summary["Extra"])
        c7.metric("Total Stores", summary["Total Stores"])
        c8.metric("Avg Stores/Product", summary["Avg Stores/Product"])

        col_dl1, col_dl2, col_clear = st.columns([2, 2, 1])
        col_dl1.download_button(
            "📥 Download Excel Report",
            data=st.session_state["map_excel_bytes"],
            file_name=st.session_state["map_excel_name"],
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            key="dl_excel",
        )
        col_dl2.download_button(
            "📊 Download HTML Analysis Report",
            data=html_content,
            file_name=st.session_state["map_html_name"],
            mime="text/html",
            key="dl_html",
        )
        if col_clear.button("🗑️ Clear", key="clear_map_report"):
            for k in [
                "map_summary",
                "map_excel_bytes",
                "map_html_content",
                "map_excel_name",
                "map_html_name",
            ]:
                st.session_state.pop(k, None)
            st.rerun()

        st.markdown("### 📊 Analysis Preview")
        components.html(html_content, height=900, scrolling=True)
