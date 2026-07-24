import pandas as pd
import os
import re
import zipfile
import shutil
from datetime import date
from report_paths import get_monthly_report_dir
from validator import detect_delimiter, standardize_columns
import openpyxl
from openpyxl.styles import Font, Alignment, PatternFill, Border, Side
from openpyxl.utils import get_column_letter
from openpyxl.utils.dataframe import dataframe_to_rows

# SQL Schema Constraints based on MySQL tables provided by the user
SQL_CONSTRAINTS = {
    "lengths": {
        "Competitor": 50,
        "Category": 150,
        "Unique Product": 250,
        "Product": 150,
        "Type": 150,
        "SubType / Size": 100,
        "Currency": 50,
        "Price": 100,
        "Calories": 100,
        "Product Id": 100,
        "Store ID": 50,
        "Store Name": 250,
        "Store Address": 200,
        "City": 50,
        "State": 30,
        "Zip Code": 10,
        "Country": 20,
        "Phone": 100,
        "Latitude": 80,
        "Longitude": 80,
        "Product Url": 255,
        "DateExtracted": 30
    },
    "not_null": [
        "Category",
        "Unique Product",
        "Product",
        "Product Id",
        "Store ID",
        "DateExtracted"
    ]
}

def create_zip_archive(report_dir, base_dir, zip_filepath):
    """
    Creates a zip archive containing the report files.
    The archive structure retains relative paths starting from Downlod_Reports.
    """
    with zipfile.ZipFile(zip_filepath, 'w', zipfile.ZIP_DEFLATED) as zipf:
        for root, dirs, files in os.walk(report_dir):
            for file in files:
                if file.endswith('.zip'):
                    continue
                abs_path = os.path.join(root, file)
                rel_path = os.path.relpath(abs_path, base_dir)
                zipf.write(abs_path, rel_path)

def run_duplicate_check(file_path, ftype='RMS'):
    """
    Simulates a MySQL LOAD DATA LOCAL INFILE import check on a file.
    Highly optimized version utilizing fully vectorized operations to handle 100MB+ files instantly.
    """
    output_lines = []
    output_lines.append("============ STARTING SQL DATABASE IMPORT CHECK ============")
    output_lines.append(f"Analyzing file: {os.path.basename(file_path)} (File Type: {ftype})")

    # 1. Load File
    delimiter = detect_delimiter(file_path)
    output_lines.append(f"Detected delimiter: '{delimiter}'")

    try:
        # Enforce quotation and escape character rules from MySQL LOAD DATA screenshot
        df = pd.read_csv(
            file_path,
            sep=delimiter,
            quotechar='"',
            escapechar='\\',
            dtype=str,
            keep_default_na=False
        )
    except Exception as e:
        output_lines.append(f"[WARN] Standard quote/escape parsing failed: {e}. Falling back to simple delimiter parsing.")
        df = pd.read_csv(file_path, sep=delimiter, dtype=str, keep_default_na=False)

    total_rows = len(df)
    output_lines.append(f"Total rows in file: {total_rows}")

    # Standardize columns
    df = standardize_columns(df)

    # Clean strings: strip whitespace
    for col in df.columns:
        df[col] = df[col].astype(str).str.strip()

    pk_cols = ['Category', 'Product', 'Type', 'SubType / Size', 'Product Id', 'Store ID']
    missing_pk_cols = [col for col in pk_cols if col not in df.columns]

    if missing_pk_cols:
        output_lines.append(f"❌ ERROR: Missing primary key columns in dataset: {missing_pk_cols}")
        output_lines.append("Cannot perform SQL import validation.")
        summary = {
            "success": False,
            "error": f"Missing columns: {', '.join(missing_pk_cols)}",
            "total_rows": total_rows,
            "duplicate_rows": 0,
            "skipped_rows": 0,
            "sql_warnings_count": 0,
            "harmless_duplicates": 0,
            "conflicting_duplicates": 0,
            "competitor": "Unknown"
        }
        report_dir, report_month = get_monthly_report_dir("Duplicates", "Unknown", source_filename=file_path)
        txt_path = os.path.join(report_dir, "Duplicates_Error_Report.txt")
        with open(txt_path, 'w', encoding='utf-8') as f:
            f.write("\n".join(output_lines))
        return txt_path, None, None, summary

    # Get competitor and setup directories
    competitor_name = df['Competitor'].iloc[0] if 'Competitor' in df.columns and len(df) > 0 else "Unknown"
    if not competitor_name or competitor_name.lower() in ['nan', 'null', '']:
        competitor_name = "Unknown"

    report_dir, report_month = get_monthly_report_dir("Duplicates", competitor_name, source_filename=file_path)
    base_dir = os.path.dirname(os.path.dirname(os.path.dirname(report_dir)))
    
    safe_name = re.sub(r"[^A-Za-z0-9]+", "_", competitor_name)
    txt_path = os.path.join(report_dir, f"Import_Check_Summary_{safe_name}.txt")
    excel_path = os.path.join(report_dir, f"Import_Check_Analysis_{safe_name}.xlsx")
    zip_path = os.path.join(report_dir, f"Import_Check_Report_{safe_name}.zip")

    # 2. Check SQL Constraints (Length & NOT NULL) - Vectorized warning generation
    sql_warnings = []
    
    # Vectorized Length Checks
    for col, limit in SQL_CONSTRAINTS["lengths"].items():
        if col in df.columns:
            overflow_mask = df[col].str.len() > limit
            if overflow_mask.any():
                warn_df = pd.DataFrame({
                    "line": overflow_mask.index[overflow_mask] + 2,
                    "store_id": df.loc[overflow_mask, "Store ID"],
                    "product_id": df.loc[overflow_mask, "Product Id"],
                    "column": col,
                    "type": "Length Overflow",
                    "value": df.loc[overflow_mask, col],
                    "limit": limit,
                    "message": "Value length (" + df.loc[overflow_mask, col].str.len().astype(str) + ") exceeds MySQL limit (" + str(limit) + "). Data will be truncated in database."
                })
                sql_warnings.extend(warn_df.to_dict('records'))
                    
    # Vectorized NOT NULL Checks
    for col in SQL_CONSTRAINTS["not_null"]:
        if col in df.columns:
            null_mask = (df[col] == '') | (df[col].str.lower() == 'nan') | (df[col].str.lower() == 'null')
            if null_mask.any():
                warn_df = pd.DataFrame({
                    "line": null_mask.index[null_mask] + 2,
                    "store_id": df.loc[null_mask, "Store ID"],
                    "product_id": df.loc[null_mask, "Product Id"],
                    "column": col,
                    "type": "NOT NULL Violation",
                    "value": df.loc[null_mask, col],
                    "limit": "N/A",
                    "message": f"Column '{col}' is empty but defined as NOT NULL in database. Will insert as empty default."
                })
                sql_warnings.extend(warn_df.to_dict('records'))

    # Log SQL Warnings
    output_lines.append(f"\nTotal SQL String/Constraint Warnings: {len(sql_warnings)}")
    if sql_warnings:
        output_lines.append("Sample of SQL constraint warnings:")
        for sw in sql_warnings[:10]:
            output_lines.append(f"  Line {sw['line']} | Store: {sw['store_id']} | Col: {sw['column']} | {sw['type']} | {sw['message']}")
        if len(sql_warnings) > 10:
            output_lines.append(f"  ... and {len(sql_warnings) - 10} more warnings.")

    # 3. Simulate SQL Duplicates & Skipped rows (MySQL LOAD DATA IGNORE) - Vectorized mapping
    dup_mask = df.duplicated(subset=pk_cols, keep=False)
    dup_count = dup_mask.sum()
    output_lines.append(f"\nTotal rows sharing duplicate primary keys: {dup_count}")

    skipped_rows_data = []
    identical_rows_df = pd.DataFrame()
    conflict_rows_df = pd.DataFrame()
    
    total_identical_rows = 0
    total_conflict_rows = 0
    identical_groups_count = 0
    conflict_groups_count = 0
    
    if dup_count > 0:
        # Get all skipped rows (which are all duplicates excluding the very first occurrence)
        skipped_mask = df.duplicated(subset=pk_cols, keep='first')
        skipped_df = df[skipped_mask].copy()
        
        if not skipped_df.empty:
            skipped_df["Line Number"] = skipped_df.index + 2
            
            # Find the line numbers of all first occurrences
            first_occs_df = df[~skipped_mask].copy()
            first_occs_df["Duplicate of Line"] = first_occs_df.index + 2
            first_occs_df = first_occs_df[pk_cols + ["Duplicate of Line"]]
            
            # Vectorized merge to map each duplicate to its original line number
            merged_skipped = pd.merge(skipped_df, first_occs_df, on=pk_cols, how='left')
            skipped_rows_data = merged_skipped.to_dict('records')

        # Group duplicate rows together to analyze harmless vs conflicting
        dup_df = df[dup_mask].copy()
        
        # Assign Group ID vectorially using ngroup (very fast!)
        dup_df["Group ID"] = dup_df.groupby(pk_cols).ngroup() + 1
        dup_df["Line Number"] = dup_df.index + 2
        
        # Check if rows in each PK group are identical across all columns
        # Vectorized classification: drop duplicates across all columns present in the file
        file_cols = [c for c in dup_df.columns if c not in ["Group ID", "Line Number", "Unique Row Count", "Differing Columns"]]
        df_unique_all = dup_df.drop_duplicates(subset=file_cols)
        
        # Group by PK columns on unique rows to count how many versions exist for each PK
        pk_counts_df = df_unique_all.groupby(pk_cols).size().reset_index(name="Unique Row Count")
        
        # Merge this count back to the duplicate rows dataframe
        dup_df = pd.merge(dup_df, pk_counts_df, on=pk_cols, how='left')
        
        # Separate harmless (Unique Row Count == 1) and conflicting (Unique Row Count > 1)
        identical_rows_df = dup_df[dup_df["Unique Row Count"] == 1].copy()
        conflict_rows_df = dup_df[dup_df["Unique Row Count"] > 1].copy()
        
        total_identical_rows = len(identical_rows_df)
        total_conflict_rows = len(conflict_rows_df)
        
        # Count groups
        if not identical_rows_df.empty:
            identical_groups_count = identical_rows_df["Group ID"].nunique()
            identical_rows_df = identical_rows_df.drop(columns=["Unique Row Count"])
            identical_rows_df["Differing Columns"] = ""
        
        # Find differing columns for conflict groups
        if not conflict_rows_df.empty:
            conflict_groups_count = conflict_rows_df["Group ID"].nunique()
            conflict_rows_df = conflict_rows_df.drop(columns=["Unique Row Count"])
            
            # Filter df_unique_all for only conflicting PKs to find which columns differ
            conflict_unique_pks = pk_counts_df[pk_counts_df["Unique Row Count"] > 1]
            conflict_unique_df = pd.merge(df_unique_all, conflict_unique_pks[pk_cols], on=pk_cols, how='inner')
            
            conflict_groups_diff = {}
            if not conflict_unique_df.empty:
                non_pk_cols = [col for col in df.columns if col not in pk_cols]
                # Group conflict_unique_df by pk_cols (typically very small number of rows)
                grouped_conf = conflict_unique_df.groupby(pk_cols)
                for keys, group_df in grouped_conf:
                    diffs = [col for col in non_pk_cols if group_df[col].nunique() > 1]
                    conflict_groups_diff[keys] = ", ".join(diffs)
            
            # Map differing columns string back to conflict_rows_df
            diff_records = []
            for keys, diff_str in conflict_groups_diff.items():
                keys_list = [keys] if not isinstance(keys, tuple) else list(keys)
                rec = dict(zip(pk_cols, keys_list))
                rec["Differing Columns"] = diff_str
                diff_records.append(rec)
                
            if diff_records:
                diff_df = pd.DataFrame(diff_records)
                conflict_rows_df = pd.merge(conflict_rows_df, diff_df, on=pk_cols, how='left')
            else:
                conflict_rows_df["Differing Columns"] = ""

    total_skipped_rows = len(skipped_rows_data)
    output_lines.append(f"Total rows skipped during SQL import: {total_skipped_rows}")
    if skipped_rows_data:
        output_lines.append("Sample of skipped duplicate rows:")
        for sr in skipped_rows_data[:5]:
            output_lines.append(f"  Line {sr['Line Number']}: Duplicate of Line {sr['Duplicate of Line']} | Store: {sr['Store ID']} | Product ID: {sr['Product Id']}")
        if len(skipped_rows_data) > 5:
            output_lines.append(f"  ... and {len(skipped_rows_data) - 5} more skipped rows.")

    output_lines.append(f"\nDuplicate Key Classifications:")
    output_lines.append(f"  - Harmless Duplicates (100% identical data): {total_identical_rows} rows ({identical_groups_count} groups)")
    output_lines.append(f"  - Conflicting Duplicates (Different data): {total_conflict_rows} rows ({conflict_groups_count} groups)")

    # 4. Generate Premium Excel Report in bulk
    wb = openpyxl.Workbook()
    default_sheet = wb.active
    wb.remove(default_sheet)
    
    font_family = "Segoe UI"
    header_fill = PatternFill(start_color="1F4E78", end_color="1F4E78", fill_type="solid")
    header_font = Font(name=font_family, size=11, bold=True, color="FFFFFF")
    title_font = Font(name=font_family, size=16, bold=True, color="1F4E78")
    subtitle_font = Font(name=font_family, size=10, italic=True, color="595959")
    section_font = Font(name=font_family, size=12, bold=True, color="000000")
    bold_font = Font(name=font_family, size=10, bold=True)
    regular_font = Font(name=font_family, size=10)
    
    thin_border = Border(
        left=Side(style='thin', color='D9D9D9'),
        right=Side(style='thin', color='D9D9D9'),
        top=Side(style='thin', color='D9D9D9'),
        bottom=Side(style='thin', color='D9D9D9')
    )
    
    fill_white = PatternFill(start_color="FFFFFF", fill_type="solid")
    fill_light_blue = PatternFill(start_color="F2F5F9", fill_type="solid")
    fill_highlight_diff = PatternFill(start_color="FFE2E2", fill_type="solid")
    
    # --- Tab 1: Summary ---
    ws_sum = wb.create_sheet(title="Summary")
    ws_sum.views.sheetView[0].showGridLines = True
    ws_sum.cell(row=2, column=2, value="MySQL Database Import Verification").font = title_font
    ws_sum.cell(row=3, column=2, value=f"Competitor: {competitor_name} | Date: {date.today().isoformat()}").font = subtitle_font
    
    ws_sum.cell(row=5, column=2, value="Verification Metadata").font = section_font
    metadata = [
        ("Source File Name", os.path.basename(file_path)),
        ("Total Rows Checked", total_rows),
        ("Primary Key Fields", "Category, Product, Type, SubType / Size, Product Id, Store ID")
    ]
    for r_idx, (k, v) in enumerate(metadata, start=6):
        ws_sum.cell(row=r_idx, column=2, value=k).font = bold_font
        ws_sum.cell(row=r_idx, column=3, value=v).font = regular_font
        ws_sum.cell(row=r_idx, column=2).border = thin_border
        ws_sum.cell(row=r_idx, column=3).border = thin_border
        
    ws_sum.cell(row=10, column=2, value="Import Findings").font = section_font
    findings = [
        ("Total Skipped Rows (Duplicates)", total_skipped_rows),
        ("SQL Constraint Warnings (Truncations / Nulls)", len(sql_warnings)),
        ("Harmless Duplicates (100% Identical)", f"{total_identical_rows} rows"),
        ("Conflicting Duplicates (Data Conflict)", f"{total_conflict_rows} rows")
    ]
    for r_idx, (k, v) in enumerate(findings, start=11):
        ws_sum.cell(row=r_idx, column=2, value=k).font = bold_font
        cell_v = ws_sum.cell(row=r_idx, column=3, value=v)
        cell_v.font = regular_font
        
        if ("Skipped" in k or "Warnings" in k or "Conflicting" in k) and (total_skipped_rows > 0 or len(sql_warnings) > 0 or total_conflict_rows > 0):
            cell_v.font = Font(name=font_family, size=10, bold=True, color="FF0000")
            cell_v.fill = fill_highlight_diff
            
        ws_sum.cell(row=r_idx, column=2).border = thin_border
        ws_sum.cell(row=r_idx, column=3).border = thin_border

    # --- Tab 2: SQL Warnings ---
    if sql_warnings:
        ws_warn = wb.create_sheet(title="SQL Warnings")
        ws_warn.views.sheetView[0].showGridLines = True
        
        headers_warn = ["Line Number", "Store ID", "Product Id", "Column", "Warning Type", "Value", "SQL Limit", "Message"]
        for c_idx, h in enumerate(headers_warn, start=1):
            cell = ws_warn.cell(row=1, column=c_idx, value=h)
            cell.font = header_font
            cell.fill = header_fill
            cell.alignment = Alignment(horizontal="center", vertical="center")
        ws_warn.row_dimensions[1].height = 25
        
        warn_df_rows = pd.DataFrame(sql_warnings)
        # Select columns in order
        warn_df_rows = warn_df_rows[["line", "store_id", "product_id", "column", "type", "value", "limit", "message"]]
        
        style_cells_warn = len(warn_df_rows) <= 10000
        for r_data in dataframe_to_rows(warn_df_rows, index=False, header=False):
            ws_warn.append(r_data)
            if style_cells_warn:
                r_idx = ws_warn.max_row
                ws_warn.cell(row=r_idx, column=1).alignment = Alignment(horizontal="center")
                ws_warn.cell(row=r_idx, column=4).font = bold_font
                ws_warn.cell(row=r_idx, column=5).alignment = Alignment(horizontal="center")
                ws_warn.cell(row=r_idx, column=7).alignment = Alignment(horizontal="center")
                
                # Light red highlight on the message cell
                ws_warn.cell(row=r_idx, column=8).fill = fill_highlight_diff
                
                for c_idx in range(1, 9):
                    cell = ws_warn.cell(row=r_idx, column=c_idx)
                    cell.font = regular_font
                    cell.border = thin_border
                    
    # --- Tab 3: Skipped Rows ---
    if skipped_rows_data:
        ws_skip = wb.create_sheet(title="Skipped Rows (Duplicates)")
        ws_skip.views.sheetView[0].showGridLines = True
        
        headers_skip = ["Line Number", "Duplicate of Line"] + pk_cols + non_pk_cols
        for c_idx, h in enumerate(headers_skip, start=1):
            cell = ws_skip.cell(row=1, column=c_idx, value=h)
            cell.font = header_font
            cell.fill = header_fill
            cell.alignment = Alignment(horizontal="center", vertical="center")
        ws_skip.row_dimensions[1].height = 25
        
        skipped_df_rows = pd.DataFrame(skipped_rows_data)
        # Select columns in order of headers_skip
        skipped_df_rows = skipped_df_rows[headers_skip]
        
        style_cells_skip = len(skipped_df_rows) <= 10000
        for r_data in dataframe_to_rows(skipped_df_rows, index=False, header=False):
            ws_skip.append(r_data)
            if style_cells_skip:
                r_idx = ws_skip.max_row
                ws_skip.cell(row=r_idx, column=1).alignment = Alignment(horizontal="center")
                ws_skip.cell(row=r_idx, column=2).alignment = Alignment(horizontal="center")
                
                for col_idx in range(1, len(headers_skip) + 1):
                    cell = ws_skip.cell(row=r_idx, column=col_idx)
                    cell.font = regular_font
                    cell.border = thin_border
                    cell.fill = fill_light_blue

    # --- Tab 4: Conflicting Groups ---
    if total_conflict_rows > 0 and not conflict_rows_df.empty:
        ws_conf = wb.create_sheet(title="Conflicting Duplicates")
        ws_conf.views.sheetView[0].showGridLines = True
        
        headers_conf = ["Group ID", "Line Number", "Differing Columns"] + pk_cols + non_pk_cols
        for c_idx, h in enumerate(headers_conf, start=1):
            cell = ws_conf.cell(row=1, column=c_idx, value=h)
            cell.font = header_font
            cell.fill = header_fill
            cell.alignment = Alignment(horizontal="center", vertical="center")
        ws_conf.row_dimensions[1].height = 25
        
        # Order columns correctly
        conflict_df_rows = conflict_rows_df[["Group ID", "Line Number", "Differing Columns"] + pk_cols + non_pk_cols]
        
        style_cells_conf = len(conflict_df_rows) <= 10000
        for r_data in dataframe_to_rows(conflict_df_rows, index=False, header=False):
            ws_conf.append(r_data)
            if style_cells_conf:
                r_idx = ws_conf.max_row
                diff_str = str(r_data[2]) if r_data[2] else ""
                diff_cols_list = [c.strip() for c in diff_str.split(",") if c.strip()]
                
                g_id = r_data[0]
                row_color = fill_light_blue if g_id % 2 == 0 else fill_white
                
                for col_idx in range(1, len(headers_conf) + 1):
                    cell = ws_conf.cell(row=r_idx, column=col_idx)
                    cell.font = regular_font
                    cell.border = thin_border
                    cell.fill = row_color
                    
                    col_name = headers_conf[col_idx - 1]
                    if col_name in diff_cols_list and col_name not in pk_cols:
                        cell.fill = fill_highlight_diff
                        cell.font = Font(name=font_family, size=10, bold=True)

    # --- Tab 5: Identical Groups ---
    if total_identical_rows > 0 and not identical_rows_df.empty:
        ws_ident = wb.create_sheet(title="Identical Duplicates")
        ws_ident.views.sheetView[0].showGridLines = True
        
        headers_ident = ["Group ID", "Line Number", "Differing Columns"] + pk_cols + non_pk_cols
        for c_idx, h in enumerate(headers_ident, start=1):
            cell = ws_ident.cell(row=1, column=c_idx, value=h)
            cell.font = header_font
            cell.fill = header_fill
            cell.alignment = Alignment(horizontal="center", vertical="center")
        ws_ident.row_dimensions[1].height = 25
        
        # Order columns correctly
        identical_df_rows = identical_rows_df[["Group ID", "Line Number", "Differing Columns"] + pk_cols + non_pk_cols]
        
        style_cells_ident = len(identical_df_rows) <= 10000
        for r_data in dataframe_to_rows(identical_df_rows, index=False, header=False):
            ws_ident.append(r_data)
            if style_cells_ident:
                r_idx = ws_ident.max_row
                g_id = r_data[0]
                row_color = fill_light_blue if g_id % 2 == 0 else fill_white
                
                for col_idx in range(1, len(headers_ident) + 1):
                    cell = ws_ident.cell(row=r_idx, column=col_idx)
                    cell.font = regular_font
                    cell.border = thin_border
                    cell.fill = row_color

    # Auto-fit columns (Scan only first 100 rows to keep it instant)
    for ws in wb.worksheets:
        for col in ws.columns:
            max_len = 0
            for cell in list(col)[:100]:
                if cell.value:
                    max_len = max(max_len, len(str(cell.value)))
            col_letter = get_column_letter(col[0].column)
            ws.column_dimensions[col_letter].width = max(max_len + 3, 10)
            
    import io
    excel_buffer = io.BytesIO()
    wb.save(excel_buffer)
    excel_bytes = excel_buffer.getvalue()
    excel_buffer.close()
    
    output_lines.append("============ IMPORT CHECK COMPLETE ============")
    txt_content = "\n".join(output_lines)
    
    # 5. Package as ZIP file in memory
    zip_buffer = io.BytesIO()
    with zipfile.ZipFile(zip_buffer, 'w', zipfile.ZIP_DEFLATED) as zipf:
        rel_excel_path = f"Duplicates/{report_month}/{safe_name}/Import_Check_Analysis_{safe_name}.xlsx"
        rel_txt_path = f"Duplicates/{report_month}/{safe_name}/Import_Check_Summary_{safe_name}.txt"
        zipf.writestr(rel_excel_path, excel_bytes)
        zipf.writestr(rel_txt_path, txt_content.encode('utf-8'))
        
    zip_bytes = zip_buffer.getvalue()
    zip_buffer.close()

    # Prepare preview samples
    warnings_preview = sql_warnings[:150]
    
    skipped_preview = []
    if skipped_rows_data:
        # Convert dictionary formats for easy display
        skipped_preview = [{
            "Line Number": x.get("Line Number"),
            "Duplicate of Line": x.get("Duplicate of Line"),
            "Store ID": x.get("Store ID"),
            "Product Id": x.get("Product Id"),
            "Category": x.get("Category"),
            "Product": x.get("Product"),
            "Type": x.get("Type"),
            "SubType / Size": x.get("SubType / Size")
        } for x in skipped_rows_data[:200]]

    summary = {
        "success": True,
        "total_rows": total_rows,
        "unique_pks": total_rows - total_skipped_rows,
        "duplicate_rows": dup_count,
        "skipped_rows": total_skipped_rows,
        "sql_warnings_count": len(sql_warnings),
        "harmless_duplicates": total_identical_rows,
        "conflicting_duplicates": total_conflict_rows,
        "competitor": competitor_name,
        "report_month": report_month,
        "report_dir": report_dir,
        "Excel File": f"Import_Check_Analysis_{safe_name}.xlsx",
        "TXT File": f"Import_Check_Summary_{safe_name}.txt",
        "ZIP File": f"Import_Check_Report_{safe_name}.zip",
        "sql_warnings_list": warnings_preview,
        "skipped_rows_sample": skipped_preview
    }
    
    return txt_content, excel_bytes, zip_bytes, summary
