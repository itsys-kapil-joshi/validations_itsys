import os
import re
import pandas as pd
from rapidfuzz import process, fuzz

from validator import detect_delimiter, standardize_columns
from report_paths import get_monthly_report_dir, safe_folder_name

# changes By Kapil Joshi 03/07/2026


# ---------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------
def _norm(text):
    """Lowercase + keep only alphanumerics (used for column / brand matching)."""
    if text is None:
        return ""
    return re.sub(r'[^a-z0-9]', '', str(text).lower())


def _clean_series(series):
    """Return a list of distinct, non-empty, stripped string values."""
    values = (
        series.astype(str)
        .str.strip()
        .replace({'nan': '', 'None': '', 'NaN': ''})
    )
    values = [v for v in values.unique().tolist() if v]
    return values


def _find_column(df, keywords, avoid=None):
    """
    Find the best matching column in df whose normalized name contains one of
    the given keywords (and does NOT contain any of the avoid keywords).
    """
    avoid = avoid or []
    norm_cols = {col: _norm(col) for col in df.columns}

    for kw in keywords:
        for col, ncol in norm_cols.items():
            if kw in ncol and not any(a in ncol for a in avoid):
                return col
    return None


def _detect_mapping_columns(df):
    """Auto-detect Brand / Category / Product / Unique Product columns."""
    brand_col = _find_column(df, ['brandname', 'brand'])
    category_col = _find_column(df, ['category', 'categ'])
    unique_col = _find_column(df, ['uniqueproduct', 'uniqueitem', 'unique'])
    # Product column: must contain "product"/"item" but not be the unique one
    product_col = _find_column(
        df,
        ['productname', 'product', 'itemname', 'item'],
        avoid=['unique'],
    )
    return brand_col, category_col, product_col, unique_col


# ---------------------------------------------------------------
# Brand detection from file name
# ---------------------------------------------------------------
def match_brand_from_filename(file_name, brand_list, threshold=80):
    """
    Match an RMS file name (e.g. '2026_06_BobEvans') to a brand name
    (e.g. 'Bob Evans') using fuzzy matching.

    Returns (best_brand, best_score) or (None, best_score).
    """
    base = os.path.basename(str(file_name))
    base = os.path.splitext(base)[0]

    # Remove leading date-like tokens: 2026_06_ , 2026-06-01_ etc.
    stripped = re.sub(r'^[\d]{2,4}[_\-\. ]+([\d]{1,2}[_\-\. ]+)*', '', base)

    file_norm = _norm(base)
    stripped_norm = _norm(stripped)

    best_brand = None
    best_score = 0.0

    for brand in brand_list:
        b_norm = _norm(brand)
        if not b_norm:
            continue

        # partial_ratio handles the brand being a substring of the file name
        score = max(
            fuzz.partial_ratio(b_norm, file_norm),
            fuzz.partial_ratio(b_norm, stripped_norm),
            fuzz.token_sort_ratio(b_norm, stripped_norm),
        )

        if score > best_score:
            best_score = score
            best_brand = brand

    if best_score >= threshold:
        return best_brand, round(best_score, 2)
    return None, round(best_score, 2)


# ---------------------------------------------------------------
# Product matching
# ---------------------------------------------------------------
def _best_match(query, choices, choices_norm):
    """Best fuzzy match of query against a list of choices. Returns (match, score)."""
    if not choices:
        return None, 0.0
    q = _norm(query)
    if not q:
        return None, 0.0
    result = process.extractOne(q, choices_norm, scorer=fuzz.WRatio)
    if result is None:
        return None, 0.0
    _, score, idx = result
    return choices[idx], round(score, 2)


def generate_product_mapping_report(rms_path, mapping_path, rms_file_name, threshold=80):
    """
    Build a product-mapping report between an RMS scraped file and the
    'RMS Core Item Mappings' Excel (brand-wise products).

    Returns (report_path, summary_dict).
    """
    # --- Load RMS scraped file ---
    delimiter = detect_delimiter(rms_path)
    rms_df = pd.read_csv(rms_path, sep=delimiter, dtype=str)
    rms_df = standardize_columns(rms_df)

    if 'Product' not in rms_df.columns:
        raise ValueError("RMS file me 'Product' column nahi mila.")

    rms_products = _clean_series(rms_df['Product'])
    rms_unique = _clean_series(rms_df['Unique Product']) if 'Unique Product' in rms_df.columns else []

    # Combined candidate list from RMS (product + unique product)
    rms_all = list(dict.fromkeys(rms_products + rms_unique))
    rms_all_norm = [_norm(p) for p in rms_all]

    # Map normalized RMS product/unique-product -> Category (from RMS file).
    # Mapping Excel me category nahi hoti, isliye category RMS file se lete hain.
    rms_cat = {}
    has_cat = 'Category' in rms_df.columns
    if has_cat:
        for _, row in rms_df.iterrows():
            cat = str(row.get('Category', '')).strip()
            if not cat or cat.lower() == 'nan':
                continue
            for col in ['Product', 'Unique Product']:
                if col in rms_df.columns:
                    key = _norm(row.get(col, ''))
                    if key and key not in rms_cat:
                        rms_cat[key] = cat

    # Map normalized RMS product -> set of Store IDs (kitne store pe product hai)
    rms_store = {}
    total_stores = 0
    if 'Store ID' in rms_df.columns:
        total_stores = rms_df['Store ID'].astype(str).str.strip().replace(
            {'nan': '', 'None': ''}).replace('', pd.NA).dropna().nunique()
        for _, row in rms_df.iterrows():
            sid = str(row.get('Store ID', '')).strip()
            if not sid or sid.lower() == 'nan':
                continue
            for col in ['Product', 'Unique Product']:
                if col in rms_df.columns:
                    key = _norm(row.get(col, ''))
                    if key:
                        rms_store.setdefault(key, set()).add(sid)

    # --- Load mapping Excel ---
    map_df = pd.read_excel(mapping_path, dtype=str)
    brand_col, category_col, product_col, unique_col = _detect_mapping_columns(map_df)

    if brand_col is None:
        raise ValueError(
            f"Mapping Excel me Brand column nahi mila. Columns: {list(map_df.columns)}"
        )
    if product_col is None:
        raise ValueError(
            f"Mapping Excel me Product column nahi mila. Columns: {list(map_df.columns)}"
        )

    map_df[brand_col] = map_df[brand_col].astype(str).str.strip()

    # --- Match file name -> brand ---
    brand_list = [b for b in map_df[brand_col].dropna().unique().tolist() if b and b.lower() != 'nan']
    matched_brand, brand_score = match_brand_from_filename(rms_file_name, brand_list, threshold)

    if matched_brand is None:
        raise ValueError(
            f"File name '{rms_file_name}' kisi bhi brand se {threshold}% match nahi hua. "
            f"Best score: {brand_score}%."
        )

    # --- Core products for the matched brand ---
    core_df = map_df[map_df[brand_col] == matched_brand].copy()

    core_records = []
    seen = set()
    for _, row in core_df.iterrows():
        product = str(row[product_col]).strip()
        if not product or product.lower() == 'nan':
            continue
        category = str(row[category_col]).strip() if category_col else ''
        unique_p = str(row[unique_col]).strip() if unique_col else ''
        key = product.lower()
        if key in seen:
            continue
        seen.add(key)
        core_records.append({
            'Category': '' if category.lower() == 'nan' else category,
            'Core Product': product,
            'Core Unique Product': '' if unique_p.lower() == 'nan' else unique_p,
        })

    # --- Match each core product against RMS products ---
    matched_rows = []
    missing_rows = []

    for rec in core_records:
        # Try matching on core product; fall back to core unique product
        best_match, best_score = _best_match(rec['Core Product'], rms_all, rms_all_norm)
        if best_score < threshold and rec['Core Unique Product']:
            m2, s2 = _best_match(rec['Core Unique Product'], rms_all, rms_all_norm)
            if s2 > best_score:
                best_match, best_score = m2, s2

        if best_score >= threshold:
            # Category RMS file se (matched product ke against); fallback core category
            category = rms_cat.get(_norm(best_match), '') or rec['Category']
            stores = len(rms_store.get(_norm(best_match), set()))
            availability = round(stores / total_stores * 100, 2) if total_stores else 0.0
            matched_rows.append({
                'Brand': matched_brand,
                'Category': category,
                'Core Product': rec['Core Product'],
                'Matched RMS Product': best_match,
                'Match Score': best_score,
                'Stores': stores,
                'Availability %': availability,
            })
        else:
            missing_rows.append({
                'Brand': matched_brand,
                'Category': rec['Category'],
                'Core Product': rec['Core Product'],
                'Best RMS Match': best_match if best_match else '',
                'Best Score': best_score,
            })

    # --- Extra RMS products (present in RMS but not in core mapping) ---
    core_names = [r['Core Product'] for r in core_records] + \
                 [r['Core Unique Product'] for r in core_records if r['Core Unique Product']]
    core_norm = [_norm(c) for c in core_names]

    extra_rows = []
    for prod in rms_products:
        best_core, score = _best_match(prod, core_names, core_norm)
        if score < threshold:
            stores = len(rms_store.get(_norm(prod), set()))
            extra_rows.append({
                'Brand': matched_brand,
                'Category': rms_cat.get(_norm(prod), ''),
                'RMS Product': prod,
                'Nearest Core Product': best_core if best_core else '',
                'Best Core Match Score': score,
                'Stores': stores,
            })

    # --- Build report workbook ---
    matched_df = pd.DataFrame(matched_rows,
                              columns=['Brand', 'Category', 'Core Product', 'Matched RMS Product',
                                       'Match Score', 'Stores', 'Availability %'])
    missing_df = pd.DataFrame(missing_rows,
                              columns=['Brand', 'Category', 'Core Product', 'Best RMS Match', 'Best Score'])
    extra_df = pd.DataFrame(extra_rows,
                            columns=['Brand', 'Category', 'RMS Product', 'Nearest Core Product',
                                     'Best Core Match Score', 'Stores'])

    safe_brand = safe_folder_name(matched_brand)

    # Downlod_Reports/Product_Mapping/{YYYY-MM}/{Brand}/
    reports_dir, report_month = get_monthly_report_dir(
        "Product_Mapping",
        matched_brand,
        source_filename=rms_file_name,
    )

    import io
    excel_buffer = io.BytesIO()
    
    def _sheet(name):
        raw = f"{safe_brand} {name}"
        raw = re.sub(r'[\[\]\:\*\?\/\\]', '', raw)
        return raw[:31]

    with pd.ExcelWriter(excel_buffer, engine='openpyxl') as writer:
        matched_df.to_excel(writer, sheet_name=_sheet('Matched'), index=False)
        missing_df.to_excel(writer, sheet_name=_sheet('Missing'), index=False)
        extra_df.to_excel(writer, sheet_name=_sheet('Extra'), index=False)
        
    excel_bytes = excel_buffer.getvalue()
    excel_buffer.close()

    core_count = len(core_records)
    match_pct = round(len(matched_rows) / core_count * 100, 2) if core_count else 0.0
    avg_stores = round(matched_df['Stores'].mean(), 2) if not matched_df.empty else 0.0

    summary = {
        'Brand': matched_brand,
        'Brand Score': brand_score,
        'Core Products': core_count,
        'RMS Products': len(rms_products),
        'Matched': len(matched_rows),
        'Missing': len(missing_rows),
        'Extra': len(extra_rows),
        'Match %': match_pct,
        'Total Stores': int(total_stores),
        'Avg Stores/Product': avg_stores,
        'Reports Folder': reports_dir,
        'Report Month': report_month,
        'Excel File': f"Product_Mapping_{safe_brand}.xlsx",
        'HTML File': f"Product_Mapping_{safe_brand}.html",
    }

    # --- Build HTML analysis report ---
    html_content = _build_html_report(summary, matched_df, missing_df, extra_df)

    return excel_bytes, html_content, summary


# ---------------------------------------------------------------
# HTML analysis report
# ---------------------------------------------------------------
def _build_html_report(summary, matched_df, missing_df, extra_df):
    import json

    brand = summary['Brand']
    total_stores = summary['Total Stores']

    # Coverage data
    coverage = {
        'labels': ['Matched', 'Missing'],
        'data': [summary['Matched'], summary['Missing']],
    }

    # Match score distribution buckets
    buckets = {'80-84': 0, '85-89': 0, '90-94': 0, '95-100': 0}
    if not matched_df.empty:
        for s in matched_df['Match Score']:
            s = float(s)
            if s < 85:
                buckets['80-84'] += 1
            elif s < 90:
                buckets['85-89'] += 1
            elif s < 95:
                buckets['90-94'] += 1
            else:
                buckets['95-100'] += 1
    score_dist = {'labels': list(buckets.keys()), 'data': list(buckets.values())}

    # Top products by store availability
    top = matched_df.sort_values('Stores', ascending=False).head(15) if not matched_df.empty else matched_df
    top_products = {
        'labels': top['Core Product'].astype(str).tolist() if not top.empty else [],
        'data': top['Stores'].tolist() if not top.empty else [],
    }

    # Category-wise matched count
    cat_counts = {}
    if not matched_df.empty:
        vc = matched_df['Category'].replace('', 'Uncategorized').fillna('Uncategorized').value_counts()
        cat_counts = {'labels': vc.index.astype(str).tolist(), 'data': vc.values.tolist()}
    else:
        cat_counts = {'labels': [], 'data': []}

    def _table(df):
        if df.empty:
            return "<p class='empty'>No records.</p>"
        return df.to_html(index=False, border=0, classes='data-table', escape=True)

    # Chart.js ko offline chalane ke liye library ko inline embed karte hain.
    # Local file (chart.umd.min.js) ho to use karo, warna CDN pe fallback.
    lib_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'chart.umd.min.js')
    if os.path.exists(lib_path):
        with open(lib_path, 'r', encoding='utf-8') as lf:
            chart_lib_tag = "<script>\n" + lf.read() + "\n</script>"
    else:
        chart_lib_tag = '<script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.1/dist/chart.umd.min.js"></script>'

    charts_data = json.dumps({
        'coverage': coverage,
        'scoreDist': score_dist,
        'topProducts': top_products,
        'catCounts': cat_counts,
    })

    tpl = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Product Mapping Report - __BRAND__</title>
__CHART_LIB__
<style>
  * { margin:0; padding:0; box-sizing:border-box; }
  body { font-family:'Segoe UI',Roboto,Arial,sans-serif; background:#0f172a; color:#e2e8f0; padding:32px; }
  .container { max-width:1200px; margin:0 auto; }
  .header { background:linear-gradient(135deg,#6366f1,#8b5cf6); border-radius:18px; padding:28px 32px; margin-bottom:26px; box-shadow:0 10px 30px rgba(99,102,241,.35); }
  .header h1 { font-size:26px; color:#fff; margin-bottom:6px; }
  .header p { color:#e0e7ff; font-size:14px; }
  .cards { display:grid; grid-template-columns:repeat(auto-fit,minmax(150px,1fr)); gap:16px; margin-bottom:28px; }
  .card { background:#1e293b; border:1px solid #334155; border-radius:14px; padding:18px 20px; transition:.2s; }
  .card:hover { transform:translateY(-3px); border-color:#6366f1; }
  .card .label { font-size:12px; color:#94a3b8; text-transform:uppercase; letter-spacing:.5px; }
  .card .value { font-size:30px; font-weight:700; margin-top:6px; }
  .card.green .value{color:#34d399;} .card.red .value{color:#f87171;} .card.amber .value{color:#fbbf24;} .card.blue .value{color:#60a5fa;} .card.violet .value{color:#a78bfa;}
  .progress-wrap { background:#1e293b; border:1px solid #334155; border-radius:14px; padding:22px; margin-bottom:28px; }
  .progress-wrap h3 { font-size:15px; margin-bottom:14px; color:#cbd5e1; }
  .bar { background:#0f172a; border-radius:99px; height:26px; overflow:hidden; }
  .bar-fill { height:100%; background:linear-gradient(90deg,#34d399,#10b981); display:flex; align-items:center; justify-content:flex-end; padding-right:12px; color:#04231a; font-weight:700; font-size:13px; border-radius:99px; transition:width 1s ease; }
  .charts { display:grid; grid-template-columns:repeat(auto-fit,minmax(340px,1fr)); gap:20px; margin-bottom:28px; }
  .chart-box { background:#1e293b; border:1px solid #334155; border-radius:14px; padding:20px; }
  .chart-box h3 { font-size:15px; margin-bottom:14px; color:#cbd5e1; }
  .chart-box.wide { grid-column:1 / -1; }
  .section { background:#1e293b; border:1px solid #334155; border-radius:14px; padding:20px; margin-bottom:22px; }
  .section h2 { font-size:18px; margin-bottom:14px; display:flex; align-items:center; gap:10px; }
  .pill { font-size:12px; padding:3px 10px; border-radius:99px; background:#334155; color:#cbd5e1; }
  .table-scroll { max-height:420px; overflow:auto; border-radius:10px; }
  table.data-table { width:100%; border-collapse:collapse; font-size:13px; }
  table.data-table th { position:sticky; top:0; background:#334155; color:#f1f5f9; text-align:left; padding:10px 12px; font-weight:600; }
  table.data-table td { padding:9px 12px; border-bottom:1px solid #273449; color:#cbd5e1; }
  table.data-table tr:hover td { background:#243149; }
  .empty { color:#64748b; font-style:italic; padding:10px; }
  .footer { text-align:center; color:#64748b; font-size:12px; margin-top:30px; }
</style>
</head>
<body>
<div class="container">
  <div class="header">
    <h1>🛒 Product Mapping Report</h1>
    <p>Brand: <b>__BRAND__</b> &nbsp;|&nbsp; Brand match score: <b>__BRAND_SCORE__%</b> &nbsp;|&nbsp; Total stores: <b>__TOTAL_STORES__</b></p>
  </div>

  <div class="cards">
    <div class="card blue"><div class="label">Core Products</div><div class="value">__CORE__</div></div>
    <div class="card violet"><div class="label">RMS Products</div><div class="value">__RMS__</div></div>
    <div class="card green"><div class="label">Matched</div><div class="value">__MATCHED__</div></div>
    <div class="card red"><div class="label">Missing</div><div class="value">__MISSING__</div></div>
    <div class="card amber"><div class="label">Extra</div><div class="value">__EXTRA__</div></div>
    <div class="card green"><div class="label">Avg Stores/Product</div><div class="value">__AVG_STORES__</div></div>
  </div>

  <div class="progress-wrap">
    <h3>Coverage — Core products found in RMS file</h3>
    <div class="bar"><div class="bar-fill" style="width:__MATCH_PCT__%">__MATCH_PCT__%</div></div>
  </div>

  <div class="charts">
    <div class="chart-box"><h3>Match vs Missing</h3><canvas id="coverageChart"></canvas></div>
    <div class="chart-box"><h3>Match Score Distribution</h3><canvas id="scoreChart"></canvas></div>
    <div class="chart-box"><h3>Matched Products by Category</h3><canvas id="catChart"></canvas></div>
    <div class="chart-box wide"><h3>Top Products by Store Availability</h3><canvas id="topChart"></canvas></div>
  </div>

  <div class="section">
    <h2>✅ Matched Products <span class="pill">__MATCHED__</span></h2>
    <div class="table-scroll">__MATCHED_TABLE__</div>
  </div>

  <div class="section">
    <h2>❌ Missing Products (in Core, not in RMS) <span class="pill">__MISSING__</span></h2>
    <div class="table-scroll">__MISSING_TABLE__</div>
  </div>

  <div class="section">
    <h2>➕ Extra Products (in RMS, not in Core) <span class="pill">__EXTRA__</span></h2>
    <div class="table-scroll">__EXTRA_TABLE__</div>
  </div>

  <div class="footer">Generated by RMS Product Mapping Validator</div>
</div>

<script>
const D = __CHARTS_DATA__;
Chart.defaults.color = '#94a3b8';
Chart.defaults.font.family = "'Segoe UI',Roboto,Arial,sans-serif";
const palette = ['#6366f1','#34d399','#fbbf24','#f87171','#60a5fa','#a78bfa','#f472b6','#2dd4bf','#fb923c','#c084fc'];

new Chart(document.getElementById('coverageChart'), {
  type:'doughnut',
  data:{ labels:D.coverage.labels, datasets:[{ data:D.coverage.data, backgroundColor:['#34d399','#f87171'], borderWidth:0 }] },
  options:{ plugins:{ legend:{ position:'bottom' } }, cutout:'62%' }
});

new Chart(document.getElementById('scoreChart'), {
  type:'bar',
  data:{ labels:D.scoreDist.labels, datasets:[{ label:'Products', data:D.scoreDist.data, backgroundColor:'#60a5fa', borderRadius:6 }] },
  options:{ plugins:{ legend:{ display:false } }, scales:{ y:{ beginAtZero:true, grid:{ color:'#273449' } }, x:{ grid:{ display:false } } } }
});

new Chart(document.getElementById('catChart'), {
  type:'pie',
  data:{ labels:D.catCounts.labels, datasets:[{ data:D.catCounts.data, backgroundColor:palette, borderWidth:0 }] },
  options:{ plugins:{ legend:{ position:'right' } } }
});

new Chart(document.getElementById('topChart'), {
  type:'bar',
  data:{ labels:D.topProducts.labels, datasets:[{ label:'Stores', data:D.topProducts.data, backgroundColor:'#a78bfa', borderRadius:6 }] },
  options:{ indexAxis:'y', plugins:{ legend:{ display:false } }, scales:{ x:{ beginAtZero:true, grid:{ color:'#273449' } }, y:{ grid:{ display:false } } } }
});
</script>
</body>
</html>"""

    replacements = {
        '__BRAND__': str(brand),
        '__BRAND_SCORE__': str(summary['Brand Score']),
        '__TOTAL_STORES__': str(total_stores),
        '__CORE__': str(summary['Core Products']),
        '__RMS__': str(summary['RMS Products']),
        '__MATCHED__': str(summary['Matched']),
        '__MISSING__': str(summary['Missing']),
        '__EXTRA__': str(summary['Extra']),
        '__AVG_STORES__': str(summary['Avg Stores/Product']),
        '__MATCH_PCT__': str(summary['Match %']),
        '__MATCHED_TABLE__': _table(matched_df),
        '__MISSING_TABLE__': _table(missing_df),
        '__EXTRA_TABLE__': _table(extra_df),
        '__CHARTS_DATA__': charts_data,
        '__CHART_LIB__': chart_lib_tag,
    }
    for k, v in replacements.items():
        tpl = tpl.replace(k, v)
    return tpl
