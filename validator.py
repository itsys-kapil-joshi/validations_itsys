import pandas as pd
import os
import traceback
import re
import json
from datetime import date
from report_paths import get_monthly_report_dir




# changes By Kapil Joshi 03/07/2026


def detect_delimiter(file_path):
    with open(file_path, 'r', encoding='utf-8') as f:
        sample = f.readline()
        if '|' in sample:
            return '|'
        elif '\t' in sample:
            return '\t'
        else:
            return ','

def normalize_column_name(col):
    col = col.lower()
    col = re.sub(r'[^a-z0-9]', '', col)
    return col

def standardize_columns(df):
    col_mapping = {
        'storeid': 'Store ID',
        'store_id': 'Store ID',
        'storeidnumber': 'Store ID',
        'category': 'Category',
        'product': 'Product',
        'productid': 'Product Id',
        'product_id': 'Product Id',
        'storeaddress': 'Store Address',
        'storename': 'Store Name',
        'city': 'City',
        'storecity': 'City',
        'zipcode': 'Zip Code',
        'zip': 'Zip Code',
        'country': 'Country',
        'latitude': 'Latitude',
        'longitude': 'Longitude',
        'producturl': 'Product Url',
        'tmadid': 'TMAD_ID',
        'pcid': 'PC_ID',
        'pcaddress': 'PC_Address',
        'tricityid': 'TRICITY_ID',
        'caseysid': 'Caseys_Id',
        'uniqueproduct': 'Unique Product',
        'currency': 'Currency',
        'dateextracted': 'DateExtracted',
        'competitor': 'Competitor',
        'type': 'Type',
        'subtypesize': 'SubType / Size',
        'subtype' : 'SubType / Size',
        'description': 'Description',
        'calories': 'Calories',
        'phone': 'Phone',
        # Add more mappings if needed
    }

    df.columns = [col_mapping.get(normalize_column_name(col), col.strip()) for col in df.columns]
    return df

#--file type & distinct count & symbol check--
def type_of_file(c_data, p_data, output_lines, ftype):
    if ftype == 'RMS':
        allowed_symbols = {
            'Unique Product': r'[^a-zA-Z0-9\s,\'\.\-&#@$]',
            'Currency': r'[^a-zA-Z]',
        }
    elif ftype == 'TRICITY':
        allowed_symbols = {
            'TRICITY_ID': r'[^a-zA-Z0-9,\-]'
        }
        output_lines.append(f"Distinct Count(Tricity id): Current: {c_data['TRICITY_ID'].nunique()}, Previous: {p_data['TRICITY_ID'].nunique()}") 
    elif ftype == 'TMAD':
        allowed_symbols = {
            'TMAD_ID': r'[^a-zA-Z0-9,\-]',
            'Currency': r'[^a-zA-Z]'
        }
        output_lines.append(f"Distinct Count(TMAD id): Current: {c_data['TMAD_ID'].nunique()}, Previous: {p_data['TMAD_ID'].nunique()}")
    elif ftype == 'POLLO_CAMPERO':
        allowed_symbols = {
            'PC_ID': r'[^a-zA-Z0-9,\-]',
            'PC_Address': r'[^a-zA-Z0-9\s,\/\'\.\-&,]'
        }
        output_lines.append(f"Distinct Count(POLLO id): Current: {c_data['PC_ID'].nunique()}, Previous: {p_data['PC_ID'].nunique()}")
    elif ftype == 'Caseys':
        allowed_symbols = {
            'Caseys_Id' : r'[^a-zA-Z0-9,\-]'
        }
        output_lines.append(f"Distinct Count(Caseys id): Current: {c_data['Caseys_Id'].nunique()}, Previous: {p_data['Caseys_Id'].nunique()}")
    elif ftype == 'FarmerBoys':
        allowed_symbols = {
            'FB ID': r'[^a-zA-Z0-9,\-]',
            'FB Brand': r'[^a-zA-Z0-9\s,\/\'\.\-&,]'
        }
        output_lines.append(f"Distinct Count(FB id): Current: {c_data['FB ID'].nunique()}, Previous: {p_data['FB ID'].nunique()}")
    elif ftype == 'Ayvaz':
        allowed_symbols = {
            'AYVAZ ID': r'[^a-zA-Z0-9,\-]',            
        }
        output_lines.append(f"Distinct Count(AYVAZ ID): Current: {c_data['AYVAZ ID'].nunique()}, Previous: {p_data['AYVAZ ID'].nunique()}")
    elif ftype == 'LPH':
        allowed_symbols = {
            'Currency': r'[^a-zA-Z]',
            'Calories': r'[^0-9.]',
            'Phone': r'[^0-9\-\+\(\)\s]',
            'Description': r'[^a-zA-Z0-9\s,\/\'\.\-&()]'
        }

    for col, pattern in allowed_symbols.items():
        if col not in c_data.columns:
            output_lines.append(f"[WARN] Column '{col}' not found for symbol check.")
            continue

        try:
            c_data[col] = c_data[col].astype(str).str.strip().replace('nan', '')
            bad_rows = c_data[c_data[col].str.contains(pattern, regex=True, na=False)]

            if not bad_rows.empty:
                store_ids = bad_rows['Store ID'].drop_duplicates().tolist()
                count = len(store_ids)
                if count > 25:
                    preview = store_ids[:25]
                    output_lines.append(
                        f"Special character found in '{col}' for {count} Store IDs "
                        f"(showing first 25): {preview}"
                    )
                else:
                    output_lines.append(
                        f"Special character found in '{col}' for Store IDs: {store_ids}"
                    )
        except Exception as e:
            output_lines.append(f"[ERROR] Issue processing column '{col}' during symbol check: {str(e)}")


#------Category not in current data------
def cat_not_in(c_data, p_data, output_lines):
    try:
        # Ensure required columns are present
        required_columns = {'Store ID', 'Category'}
        if not required_columns.issubset(c_data.columns) or not required_columns.issubset(p_data.columns):
            output_lines.append("Missing required columns in input data.")
            return

        # Group categories by store for both datasets
        try:
            c_grouped = c_data.groupby('Store ID')['Category'].apply(set)
            p_grouped = p_data.groupby('Store ID')['Category'].apply(set)
        except Exception as e:
            output_lines.append(f"Error while grouping data: {e}")
            return

        # Find common stores
        common_ids = c_grouped.index.intersection(p_grouped.index)

        # Check for category differences
        results = []
        missing_categories_stores = []  # To store the store IDs with missing categories
        for store_id in common_ids:
            try:
                diff = p_grouped[store_id] - c_grouped[store_id]
                if diff:
                    results.append(f"{store_id} : {list(diff)}")
                    missing_categories_stores.append(store_id)  # Append to the missing list
            except Exception as e:
                results.append(f"{store_id} : Error comparing categories - {e}")

        if results:
            output_lines.append("Category not in current (Store ID, Category):\n" + "\n".join(results))
        else:
            output_lines.append("No missing categories found in current data.")
        
        # Append the list of stores with missing categories
        if missing_categories_stores:
            output_lines.append(f"Stores with missing categories: {missing_categories_stores}")

    except Exception as e:
        output_lines.append(f"Unexpected error: {e}")


#-------Check For Valid Lat, Long--------
def lat_long_zip(country, c_data, output_lines):
    try:
        bounds = {
            "USA": (18.77, 71.5, -179.14, -66.93),
            "India": (6.75, 35.5, 68.7, 97.4),
            "Germany": (47.3, 55.1, 5.9, 15.0),
            "UK": (49.9, 58.6, -8.15, 1.8),
            "CA": (41.7, 83.1, -141.0, -52.6),
            "PH": (4.5, 21.3, 116.9, 126.6),
            'NZ':(-47.3, 166.4, -34.4, 178.6),
            "AUS": (-43.6, -10.0, 113.3, 153.6),
            "FRA": (41.3, 51.1, -5.2, 9.6),
            "Spain": (36.0, 43.8, -9.3, 3.3),
            "IE": (51.4, 55.5, -10.8, -5.3)
        }.get(country, (None, None, None, None))

        if None in bounds:
            output_lines.append(f"[WARN] No lat/long bounds defined for country: {country}")
            return

        c_data['Latitude'] = pd.to_numeric(c_data['Latitude'], errors='coerce')
        c_data['Longitude'] = pd.to_numeric(c_data['Longitude'], errors='coerce')

        invalid_lat = c_data[(c_data['Latitude'] < bounds[0]) | (c_data['Latitude'] > bounds[1])]
        if not invalid_lat.empty:
            invalid_lat = invalid_lat[['Store ID', 'Latitude']].drop_duplicates()
            output_lines.append("Invalid Latitude entries:")
            output_lines.extend(invalid_lat[['Store ID', 'Latitude']].astype(str).apply(
                lambda x: f"Store ID: {x['Store ID']}, Latitude: {x['Latitude']}", axis=1).tolist())

        invalid_long = c_data[(c_data['Longitude'] < bounds[2]) | (c_data['Longitude'] > bounds[3])]
        if not invalid_long.empty:
            invalid_long = invalid_long[['Store ID', 'Longitude']].drop_duplicates()
            output_lines.append("Invalid Longitude entries:")
            output_lines.extend(invalid_long[['Store ID', 'Longitude']].astype(str).apply(
                lambda x: f"Store ID: {x['Store ID']}, Longitude: {x['Longitude']}", axis=1).tolist())

        # Ensure ZIP column is string and cleaned
        if 'Zip Code' in c_data.columns:
            c_data['Zip Code'] = c_data['Zip Code'].astype(str).str.strip()

        # Remove decimal ".0" if ZIPs came in as float strings
        c_data['Zip Code'] = c_data['Zip Code'].str.replace(r'\.0$', '', regex=True)

        # Pad ZIPs with leading 0s (especially for US ZIPs like 02108)
        if country == "USA":
            c_data['Zip Code'] = c_data['Zip Code'].str.zfill(5)

        zip_regex = {
            "USA": r"^\d{5}$",
            "India": r"^\d{6}$",
            "Germany": r"^\d{5}$",
            "UK": r"^[A-Z]{1,2}\d[A-Z\d]?\s?\d[A-Z]{2}$",
            "CA": r"^[A-Za-z]\d[A-Za-z][ -]?\d[A-Za-z]\d$",
            "PH": r"^\d{4}$",
            "NZ": r"^\d{4}$",
            "AUS": r"^\d{4}$",
            "FRA": r"^\d{5}$",
            "Spain": r"^\d{5}$",
            "IE": r"^[A-Z0-9]{3}\s?[A-Z0-9]{4}$"
        }.get(country, r".*")

        # Filter invalid zip codes
        invalid_zip = c_data[~c_data['Zip Code'].str.match(zip_regex, na=False)]

        # Check if there are any invalid zip codes
        if not invalid_zip.empty:
            output_lines.append("Invalid ZIP codes found:")
            # Create a list of Store ID and Zip Code combinations
            unique_invalid_zips = invalid_zip[['Store ID', 'Zip Code']].drop_duplicates()
            # Format the output and convert it into a list of strings
            formatted_invalid_zips = unique_invalid_zips.apply(
                lambda x: f"Store ID: {x['Store ID']}, Zip: {x['Zip Code']}", axis=1).tolist()
            output_lines.extend(formatted_invalid_zips)


    except Exception as e:
        output_lines.append(f"[ERROR] lat_long_zip() failed: {e}")


#-------Check empty & Special Character-----
def check_null_values(c_data, output_lines, ftype):
    cols_to_check = ['Category', 'Product', 'Price', 'Product Id', 'Store ID', 'Store Name',
                     'Store Address', 'City', 'State', 'Zip Code', 'Country', 'Latitude', 'Longitude', 'Product Url']
    
    if ftype == 'RMS':
        output_lines.append("File type RMS")
        cols_to_check.extend(['Unique Product', 'Currency'])
    elif ftype == 'TMAD':
        output_lines.append("File type TMAD")
        cols_to_check.extend(['TMAD_ID', 'Currency'])
    elif ftype == 'POLLO_CAMPERO':
        output_lines.append("File type POLLO CAMPERO")
        cols_to_check.extend(['PC_ID', 'PC_Address'])
    elif ftype == 'TRICITY':
        output_lines.append("File type TRICITY")
        cols_to_check.append('TRICITY_ID') 
    elif ftype == 'Caseys':
        output_lines.append("File type Caseys")
        cols_to_check.append('Caseys_Id')           
    elif ftype == 'FarmerBoys':
        output_lines.append("File type FarmerBoys")
        cols_to_check.extend(['FB Brand', 'FB ID'])
    elif ftype == 'Ayvaz':
        output_lines.append("File type Ayvaz")
        cols_to_check.append('AYVAZ ID')
    elif ftype == 'LPH':
        output_lines.append("File type LPH")
        cols_to_check.extend(['Type','SubType / Size','Description','Currency','Calories','Phone'])

    missing_cols = [col for col in cols_to_check if col not in c_data.columns]
    if missing_cols:
        for col in missing_cols:
            output_lines.append(f"[WARN] Column '{col}' not found in dataset.")

    for col in cols_to_check:
        if col not in c_data.columns:
            continue

        try:
            c_data[col] = c_data[col].astype(str).str.strip().replace('nan', '')
            empty_mask = c_data[col].eq('')
            if empty_mask.any():
                store_ids = c_data.loc[empty_mask, 'Store ID'].dropna().unique()
                output_lines.append(f"Empty or null '{col}' values in Store IDs: {list(store_ids)}")
        except Exception as e:
            output_lines.append(f"[ERROR] Issue processing column '{col}' during null check: {str(e)}")

    try:
        if 'Price' in c_data.columns:
            c_data['Price'] = pd.to_numeric(c_data['Price'], errors='coerce')
            zero_mask = c_data['Price'] == 0
            
            if zero_mask.any():
                ids = c_data.loc[zero_mask, 'Store ID'].dropna().unique()
                output_lines.append(f"Zero Price found for Store IDs: {list(ids)}")
    except Exception as e:
        output_lines.append(f"[ERROR] Price null check failed: {e}")        

# --------Check for unwanted Symbol-------
def check_symbol_violations(c_data, output_lines):
    # Define regex patterns to find **disallowed** characters
    allowed_symbols = {
        'Category': r'[^a-zA-Z0-9\s,\'\.\-&#@$]',
        'Product': r'[^a-zA-Z0-9\s,\'\.\-&#@$]',
        'Price': r'[^0-9.]',
        'Store Name': r'[^a-zA-Z0-9\s,\/\'\.\-&#@():_$]',
        'Store Address': r'[^a-zA-Z0-9\s,\/\'\.\-&#@():_$]',
        'Latitude': r'[^0-9\.\-]',
        'Longitude': r'[^0-9\.\-]',
        'Store ID': r'[^a-zA-Z0-9,\-]',
        'Product Id': r'[^a-zA-Z0-9,\-]',
        'Description': r'[^a-zA-Z0-9\s,\/\'\.\-&()]',
        'Calories': r'[^0-9.]',
        'Phone': r'[^0-9\-\+\(\)\s]',
    }

    for col, pattern in allowed_symbols.items():
        if col not in c_data.columns:
            output_lines.append(f"[WARN] Column '{col}' not found for symbol check.")
            continue

        try:
            c_data[col] = c_data[col].astype(str).str.strip().replace('nan', '')
            bad_rows = c_data[c_data[col].str.contains(pattern, regex=True, na=False)]

            if not bad_rows.empty:
                store_ids = bad_rows['Store ID'].drop_duplicates().tolist()
                count = len(store_ids)
                if count > 25:
                    preview = store_ids[:25]
                    output_lines.append(
                        f"Special character found in '{col}' for {count} Store IDs "
                        f"(showing first 25): {preview}"
                    )
                else:
                    output_lines.append(
                        f"Special character found in '{col}' for Store IDs: {store_ids}"
                    )
        except Exception as e:
            output_lines.append(f"[ERROR] Issue processing column '{col}' during symbol check: {str(e)}")
        

#----Store Id not in Current----------
def get_missing_stores(c_data, p_data):
    """Previous file me hain par current me nahi — un stores ki details return karo."""
    if 'Store ID' not in c_data.columns or 'Store ID' not in p_data.columns:
        return []

    current_ids = set(c_data['Store ID'].astype(str).str.strip())
    subset = p_data[~p_data['Store ID'].astype(str).str.strip().isin(current_ids)].copy()
    if subset.empty:
        return []

    subset = subset.drop_duplicates(subset=['Store ID'], keep='first')
    records = []
    for _, row in subset.iterrows():
        sid = str(row.get('Store ID', '')).strip()
        if not sid or sid.lower() == 'nan':
            continue
        records.append({
            'Store ID': sid,
            'Store Name': str(row.get('Store Name', '')).strip().replace('nan', ''),
            'Store Address': str(row.get('Store Address', '')).strip().replace('nan', ''),
            'City': str(row.get('City', '')).strip().replace('nan', ''),
            'Zip Code': str(row.get('Zip Code', '')).strip().replace('nan', ''),
            'Competitor': str(row.get('Competitor', '')).strip().replace('nan', ''),
        })
    return records


def not_in_prev(c_data, p_data, output_lines):
    missing = get_missing_stores(c_data, p_data)
    if missing:
        store_ids = [m['Store ID'] for m in missing]
        output_lines.append(f"Store IDs Not in Current Data: {store_ids}")
        output_lines.append(f"Missing stores count: {len(missing)}")
    return missing


# ------- Duplicate Product Check -------
def check_duplicate_products(c_data, output_lines, ftype):
    required_cols = ['Store ID', 'Category', 'Product', 'Type', 'SubType / Size']
    if ftype == 'POLLO_CAMPERO':
        required_cols.append('PC_ID')
    elif ftype == 'TMAD':
        required_cols.append('TMAD_ID')
    elif ftype == 'FarmerBoys':
        required_cols.append('FB ID')
    elif ftype == 'Ayvaz':
        required_cols.append('AYVAZ ID')

    
    if all(col in c_data.columns for col in required_cols):
        dup_mask = c_data.duplicated(subset=required_cols)
        if dup_mask.any():
            dup_ids = c_data.loc[dup_mask, 'Store ID'].dropna().unique()
            output_lines.append(f"🟡 Duplicate product entries in Store IDs: {list(dup_ids)}")
        else:
            output_lines.append("✅ No duplicate product entries found.")
    else:
        missing = [col for col in required_cols if col not in c_data.columns]
        output_lines.append(f"[WARN] Missing columns for product duplicate check: {missing}")


def run_rms_sql_validation(c_data, p_data, output_lines, ftype='RMS'):
    import datetime
    import os

    def format_df(df, max_rows=25):
        if df is None or df.empty:
            return "No records found."
        with pd.option_context('display.max_columns', None, 'display.width', 1000, 'display.max_colwidth', None):
            total = len(df)
            if total > max_rows:
                preview = df.head(max_rows).to_string(index=False)
                return f"{preview}\n... (showing first {max_rows} of {total} rows)"
            else:
                return df.to_string(index=False)

    def format_list(lst, max_items=50):
        if lst is None or len(lst) == 0:
            return "No records found."
        total = len(lst)
        lst_clean = [str(x) for x in lst]
        if total > max_items:
            preview = ", ".join(lst_clean[:max_items])
            return f"[{preview}, ...] (showing first {max_items} of {total} items)"
        else:
            return str(lst_clean)

    def check_and_format_distinct(df, col, allow_null=False):
        if col not in df.columns:
            return "Result: Column not found.\n"
        vals = df[col].fillna('').astype(str).str.strip().unique()
        has_empty = '' in vals or any(v.lower() in ['nan', 'none', 'null', '<na>'] for v in vals)
        display_vals = [('[NULL/EMPTY]' if not v or v.lower() in ['nan', 'none', 'null', '<na>'] else v) for v in vals]
        total_count = len(display_vals)
        if has_empty:
            if allow_null:
                status = "✅ (Null/khali values allowed)"
            else:
                status = "⚠️ [WARNING] Null ya khali values mili hain!"
        else:
            status = "✅ Koi null ya khali value nahi mili."
        max_items = 50
        if total_count > max_items:
            preview = ", ".join(display_vals[:max_items])
            vals_str = f"[{preview}, ...] (showing first {max_items} of {total_count} items)"
        else:
            vals_str = str(display_vals)
        return f"Result: {status} Total distinct values: {total_count}\nList: {vals_str}\n"

    # Section 1: Competitor & Store Checks
    output_lines.append("\n-------- Start: RMS SQL - Competitor & Store Checks --------")
    output_lines.append(f"Query: SELECT DISTINCT competitor FROM `1_tbl_current`;\n{check_and_format_distinct(c_data, 'Competitor')}")
    output_lines.append(f"Query: SELECT DISTINCT competitor FROM `2_tbl_previous`;\n{check_and_format_distinct(p_data, 'Competitor')}")
    
    c_store_id_count = c_data['Store ID'].count() if 'Store ID' in c_data.columns else 0
    output_lines.append(f"Query: SELECT COUNT(`Store ID`) FROM `1_tbl_current`;\nResult: {c_store_id_count}\n")
    p_store_id_count = p_data['Store ID'].count() if 'Store ID' in p_data.columns else 0
    output_lines.append(f"Query: SELECT COUNT(`Store ID`) FROM `2_tbl_previous`;\nResult: {p_store_id_count}\n")
    
    c_store_id_nunique = c_data['Store ID'].nunique() if 'Store ID' in c_data.columns else 0
    output_lines.append(f"Query: SELECT COUNT(DISTINCT `Store ID`) FROM `1_tbl_current`;\nResult: {c_store_id_nunique}\n")
    p_store_id_nunique = p_data['Store ID'].nunique() if 'Store ID' in p_data.columns else 0
    output_lines.append(f"Query: SELECT COUNT(DISTINCT `Store ID`) FROM `2_tbl_previous`;\nResult: {p_store_id_nunique}\n")
    
    output_lines.append(f"Query: SELECT DISTINCT(`Store ID`) FROM `1_tbl_current`;\n{check_and_format_distinct(c_data, 'Store ID')}")
    output_lines.append(f"Query: SELECT DISTINCT(`Store ID`) FROM `2_tbl_previous`;\n{check_and_format_distinct(p_data, 'Store ID')}")
    output_lines.append(f"Query: SELECT DISTINCT(`Store Name`) FROM `1_tbl_current`;\n{check_and_format_distinct(c_data, 'Store Name')}")
    output_lines.append(f"Query: SELECT DISTINCT(`Store Name`) FROM `2_tbl_previous`;\n{check_and_format_distinct(p_data, 'Store Name')}")
    output_lines.append(f"Query: SELECT DISTINCT(`Store Address`) FROM `1_tbl_current`;\n{check_and_format_distinct(c_data, 'Store Address')}")
    output_lines.append(f"Query: SELECT DISTINCT(`Store Address`) FROM `2_tbl_previous`;\n{check_and_format_distinct(p_data, 'Store Address')}")
    
    c_grp_store = pd.DataFrame()
    if 'Store ID' in c_data.columns:
        c_grp_store = c_data.groupby('Store ID').size().reset_index(name='COUNT(*)').sort_values(by='COUNT(*)', ascending=False)
        output_lines.append(f"Query: SELECT `Store ID`,COUNT(*) FROM `1_tbl_current` GROUP BY `Store ID`;\nResult:\n{format_df(c_grp_store, max_rows=len(c_grp_store))}\n")
    else:
        output_lines.append("Query: SELECT `Store ID`,COUNT(*) FROM `1_tbl_current` GROUP BY `Store ID`;\nResult: Column 'Store ID' not found.\n")
        
    p_grp_store = pd.DataFrame()
    if 'Store ID' in p_data.columns:
        p_grp_store = p_data.groupby('Store ID').size().reset_index(name='COUNT(*)').sort_values(by='COUNT(*)', ascending=False)
        output_lines.append(f"Query: SELECT `Store ID`,COUNT(*) FROM `2_tbl_previous` GROUP BY `Store ID`;\nResult:\n{format_df(p_grp_store, max_rows=len(p_grp_store))}\n")
    else:
        output_lines.append("Query: SELECT `Store ID`,COUNT(*) FROM `2_tbl_previous` GROUP BY `Store ID`;\nResult: Column 'Store ID' not found.\n")
    output_lines.append("----- End: RMS SQL - Competitor & Store Checks -----\n")

    # Section 2: Category & Product Checks
    output_lines.append("\n-------- Start: RMS SQL - Category & Product Checks --------")
    output_lines.append(f"Query: SELECT DISTINCT(Category) FROM `1_tbl_current`;\n{check_and_format_distinct(c_data, 'Category')}")
    output_lines.append(f"Query: SELECT DISTINCT(Category) FROM `2_tbl_previous`;\n{check_and_format_distinct(p_data, 'Category')}")
    output_lines.append(f"Query: SELECT DISTINCT(`Product`) FROM `1_tbl_current`;\n{check_and_format_distinct(c_data, 'Product')}")
    output_lines.append(f"Query: SELECT DISTINCT(`Product`) FROM `2_tbl_previous`;\n{check_and_format_distinct(p_data, 'Product')}")
    if ftype != 'FRG':
        output_lines.append(f"Query: SELECT DISTINCT(`Unique Product`) FROM `1_tbl_current`;\n{check_and_format_distinct(c_data, 'Unique Product')}")
        output_lines.append(f"Query: SELECT DISTINCT(`Unique Product`) FROM `2_tbl_previous`;\n{check_and_format_distinct(p_data, 'Unique Product')}")
    output_lines.append(f"Query: SELECT DISTINCT(`Type`) FROM `1_tbl_current`;\n{check_and_format_distinct(c_data, 'Type', allow_null=True)}")
    output_lines.append(f"Query: SELECT DISTINCT(`Type`) FROM `2_tbl_previous`;\n{check_and_format_distinct(p_data, 'Type', allow_null=True)}")
    output_lines.append(f"Query: SELECT DISTINCT(`SubType / Size`) FROM `1_tbl_current`;\n{check_and_format_distinct(c_data, 'SubType / Size', allow_null=True)}")
    output_lines.append(f"Query: SELECT DISTINCT(`SubType / Size`) FROM `2_tbl_previous`;\n{check_and_format_distinct(p_data, 'SubType / Size', allow_null=True)}")
    output_lines.append(f"Query: SELECT DISTINCT(`Product Id`) FROM `1_tbl_current`;\n{check_and_format_distinct(c_data, 'Product Id')}")
    output_lines.append(f"Query: SELECT DISTINCT(`Product Id`) FROM `2_tbl_previous`;\n{check_and_format_distinct(p_data, 'Product Id')}")
    output_lines.append(f"Query: SELECT DISTINCT(`Description`) FROM `1_tbl_current`;\n{check_and_format_distinct(c_data, 'Description', allow_null=True)}")
    output_lines.append(f"Query: SELECT DISTINCT(`Description`) FROM `2_tbl_previous`;\n{check_and_format_distinct(p_data, 'Description', allow_null=True)}")
    output_lines.append("----- End: RMS SQL - Category & Product Checks -----\n")

    # Section 3: Attribute & Price Checks
    output_lines.append("\n-------- Start: RMS SQL - Attribute & Price Checks --------")
    if 'Price' in c_data.columns:
        c_price_comma = c_data[c_data['Price'].astype(str).str.contains(',', na=False)]['Price'].unique()
        c_price_comma = sorted(c_price_comma)
        output_lines.append(f"Query: SELECT DISTINCT(price) FROM `1_tbl_current` WHERE price LIKE('%,%') ORDER BY price;\nResult: {format_list(c_price_comma)}\n")
    else:
        output_lines.append("Query: SELECT DISTINCT(price) FROM `1_tbl_current` WHERE price LIKE('%,%') ORDER BY price;\nResult: Column 'Price' not found.\n")
    if 'Price' in c_data.columns:
        c_price_len4 = c_data[c_data['Price'].astype(str).str.len() > 4]['Price'].unique()
        c_price_len4 = sorted(c_price_len4, reverse=True)
        output_lines.append(f"Query: SELECT DISTINCT(`Price`) FROM `1_tbl_current` WHERE LENGTH(price)>4 ORDER BY price DESC;\nResult: {format_list(c_price_len4)}\n")
    else:
        output_lines.append("Query: SELECT DISTINCT(`Price`) FROM `1_tbl_current` WHERE LENGTH(price)>4 ORDER BY price DESC;\nResult: Column 'Price' not found.\n")
    if 'Price' in p_data.columns:
        p_price_len4 = p_data[p_data['Price'].astype(str).str.len() > 4]['Price'].unique()
        p_price_len4 = sorted(p_price_len4, reverse=True)
        output_lines.append(f"Query: SELECT DISTINCT(`Price`) FROM `2_tbl_previous` WHERE LENGTH(price)>4 ORDER BY price DESC;\nResult: {format_list(p_price_len4)}\n")
    else:
        output_lines.append("Query: SELECT DISTINCT(`Price`) FROM `2_tbl_previous` WHERE LENGTH(price)>4 ORDER BY price DESC;\nResult: Column 'Price' not found.\n")
    c_p5 = list(c_data[c_data['Price'].astype(str).str.len() > 5]['Price'].unique()) if 'Price' in c_data.columns else []
    p_p5 = list(p_data[p_data['Price'].astype(str).str.len() > 5]['Price'].unique()) if 'Price' in p_data.columns else []
    union_p5 = c_p5 + p_p5
    output_lines.append(f"Query: SELECT DISTINCT(`Price`) FROM `1_tbl_current` WHERE LENGTH(price)>5 UNION ALL SELECT...;\nResult: {format_list(union_p5)}\n")
    
    output_lines.append(f"Query: SELECT DISTINCT(`Price`) FROM `1_tbl_current`;\n{check_and_format_distinct(c_data, 'Price')}")
    output_lines.append(f"Query: SELECT DISTINCT(`Price`) FROM `2_tbl_previous`;\n{check_and_format_distinct(p_data, 'Price')}")
    output_lines.append(f"Query: SELECT DISTINCT(`Phone`) FROM `1_tbl_current`;\n{check_and_format_distinct(c_data, 'Phone', allow_null=True)}")
    output_lines.append(f"Query: SELECT DISTINCT(`Phone`) FROM `2_tbl_previous`;\n{check_and_format_distinct(p_data, 'Phone', allow_null=True)}")
    output_lines.append(f"Query: SELECT DISTINCT(`Product Url`) FROM `1_tbl_current`;\n{check_and_format_distinct(c_data, 'Product Url')}")
    output_lines.append(f"Query: SELECT DISTINCT(`Product Url`) FROM `2_tbl_previous`;\n{check_and_format_distinct(p_data, 'Product Url')}")
    output_lines.append(f"Query: SELECT DISTINCT(`Calories`) FROM `1_tbl_current`;\n{check_and_format_distinct(c_data, 'Calories', allow_null=True)}")
    output_lines.append(f"Query: SELECT DISTINCT(`Calories`) FROM `2_tbl_previous`;\n{check_and_format_distinct(p_data, 'Calories', allow_null=True)}")
    output_lines.append("----- End: RMS SQL - Attribute & Price Checks -----\n")

    # Section 4: Location Checks
    output_lines.append("\n-------- Start: RMS SQL - Location Checks --------")
    output_lines.append(f"Query: SELECT DISTINCT(`Country`) FROM `1_tbl_current`;\n{check_and_format_distinct(c_data, 'Country')}")
    output_lines.append(f"Query: SELECT DISTINCT(`Country`) FROM `2_tbl_previous`;\n{check_and_format_distinct(p_data, 'Country')}")
    if ftype != 'FRG':
        output_lines.append(f"Query: SELECT DISTINCT currency FROM `1_tbl_current`;\n{check_and_format_distinct(c_data, 'Currency')}")
        output_lines.append(f"Query: SELECT DISTINCT currency FROM `2_tbl_previous`;\n{check_and_format_distinct(p_data, 'Currency')}")
    output_lines.append(f"Query: SELECT DISTINCT(`City`) FROM `1_tbl_current`;\n{check_and_format_distinct(c_data, 'City')}")
    output_lines.append(f"Query: SELECT DISTINCT(`City`) FROM `2_tbl_previous`;\n{check_and_format_distinct(p_data, 'City')}")
    output_lines.append(f"Query: SELECT DISTINCT(`State`) FROM `1_tbl_current`;\n{check_and_format_distinct(c_data, 'State')}")
    output_lines.append(f"Query: SELECT DISTINCT(`State`) FROM `2_tbl_previous`;\n{check_and_format_distinct(p_data, 'State')}")
    
    if 'Zip Code' in c_data.columns:
        c_zip5 = c_data[c_data['Zip Code'].astype(str).str.len() > 5]['Zip Code'].unique()
        c_zip5 = sorted(c_zip5, reverse=True)
        output_lines.append(f"Query: SELECT DISTINCT(`Zip Code`) FROM `1_tbl_current` WHERE LENGTH(`Zip Code`)>5 ORDER BY `Zip Code` DESC;\nResult: {format_list(c_zip5)}\n")
    else:
        output_lines.append("Query: SELECT DISTINCT(`Zip Code`) FROM `1_tbl_current` WHERE LENGTH(`Zip Code`)>5 ORDER BY `Zip Code` DESC;\nResult: Column 'Zip Code' not found.\n")
    
    c_zip_non_num = pd.DataFrame()
    if 'Zip Code' in c_data.columns:
        c_zip_non_num = c_data[~c_data['Zip Code'].astype(str).str.match(r'^[0-9]+$', na=False)]
        output_lines.append(f"Query: SELECT * FROM `1_tbl_current` WHERE `Zip Code` NOT REGEXP '^[0-9]+$';\nResult:\n{format_df(c_zip_non_num)}\n")
    else:
        output_lines.append("Query: SELECT * FROM `1_tbl_current` WHERE `Zip Code` NOT REGEXP '^[0-9]+$';\nResult: Column 'Zip Code' not found.\n")
    
    output_lines.append(f"Query: SELECT DISTINCT(`Zip Code`) FROM `1_tbl_current`;\n{check_and_format_distinct(c_data, 'Zip Code')}")
    output_lines.append(f"Query: SELECT DISTINCT(`Zip Code`) FROM `2_tbl_previous`;\n{check_and_format_distinct(p_data, 'Zip Code')}")
    
    c_lat_lon = pd.DataFrame()
    if 'Latitude' in c_data.columns and 'Longitude' in c_data.columns and 'Store ID' in c_data.columns:
        grp = c_data.groupby(['Latitude', 'Longitude'])['Store ID'].unique().reset_index()
        grp['COUNT(DISTINCT `store id`)'] = grp['Store ID'].apply(len)
        c_lat_lon = grp[grp['COUNT(DISTINCT `store id`)'] > 1].copy()
        c_lat_lon['Store ID'] = c_lat_lon['Store ID'].apply(lambda x: ", ".join(map(str, x)))
        
        if not c_lat_lon.empty:
            output_lines.append(f"Query: SELECT Latitude,Longitude,COUNT(DISTINCT `store id`) FROM `1_tbl_current` GROUP BY Latitude,Longitude HAVING COUNT(DISTINCT `store id`) > 1;\nResult: ⚠️ [WARNING] Multiple Store IDs sharing same coordinates found:\n{format_df(c_lat_lon)}\n")
        else:
            output_lines.append("Query: SELECT Latitude,Longitude,COUNT(DISTINCT `store id`) FROM `1_tbl_current` GROUP BY Latitude,Longitude HAVING COUNT(DISTINCT `store id`) > 1;\nResult: ✅ No coordinates shared by multiple stores.\n")
    else:
        output_lines.append("Query: SELECT Latitude,Longitude,COUNT(DISTINCT `store id`) FROM `1_tbl_current` GROUP BY Latitude,Longitude HAVING COUNT(DISTINCT `store id`) > 1;\nResult: Missing columns.\n")
        
    p_lat_lon = pd.DataFrame()
    if 'Latitude' in p_data.columns and 'Longitude' in p_data.columns and 'Store ID' in p_data.columns:
        grp = p_data.groupby(['Latitude', 'Longitude'])['Store ID'].unique().reset_index()
        grp['COUNT(DISTINCT `store id`)'] = grp['Store ID'].apply(len)
        p_lat_lon = grp[grp['COUNT(DISTINCT `store id`)'] > 1].copy()
        p_lat_lon['Store ID'] = p_lat_lon['Store ID'].apply(lambda x: ", ".join(map(str, x)))
        
        if not p_lat_lon.empty:
            output_lines.append(f"Query: SELECT Latitude,Longitude,COUNT(DISTINCT `store id`) FROM `2_tbl_previous` GROUP BY Latitude,Longitude HAVING COUNT(DISTINCT `store id`) > 1;\nResult: ⚠️ [WARNING] Multiple Store IDs sharing same coordinates found:\n{format_df(p_lat_lon)}\n")
        else:
            output_lines.append("Query: SELECT Latitude,Longitude,COUNT(DISTINCT `store id`) FROM `2_tbl_previous` GROUP BY Latitude,Longitude HAVING COUNT(DISTINCT `store id`) > 1;\nResult: ✅ No coordinates shared by multiple stores.\n")
    else:
        output_lines.append("Query: SELECT Latitude,Longitude,COUNT(DISTINCT `store id`) FROM `2_tbl_previous` GROUP BY Latitude,Longitude HAVING COUNT(DISTINCT `store id`) > 1;\nResult: Missing columns.\n")
        
    output_lines.append(f"Query: SELECT DISTINCT(`Latitude`) FROM `1_tbl_current`;\n{check_and_format_distinct(c_data, 'Latitude')}")
    output_lines.append(f"Query: SELECT DISTINCT(`Longitude`) FROM `1_tbl_current`;\n{check_and_format_distinct(c_data, 'Longitude')}")
    output_lines.append(f"Query: SELECT DISTINCT(`Latitude`) FROM `2_tbl_previous`;\n{check_and_format_distinct(p_data, 'Latitude')}")
    output_lines.append(f"Query: SELECT DISTINCT(`Longitude`) FROM `2_tbl_previous`;\n{check_and_format_distinct(p_data, 'Longitude')}")
    output_lines.append("----- End: RMS SQL - Location Checks -----\n")

    # Section 5: Date & Comparison Checks
    output_lines.append("\n-------- Start: RMS SQL - Date & Comparison Checks --------")
    
    c_prod_cat = pd.DataFrame()
    if 'Product' in c_data.columns and 'Category' in c_data.columns:
        c_prod_cat = c_data.groupby('Product')['Category'].nunique().reset_index(name='COUNT(DISTINCT category)')
        output_lines.append(f"Query: SELECT product,COUNT(DISTINCT category) FROM `1_tbl_current` GROUP BY product;\nResult:\n{format_df(c_prod_cat)}\n")
    else:
        output_lines.append("Query: SELECT product,COUNT(DISTINCT category) FROM `1_tbl_current` GROUP BY product;\nResult: Missing columns.\n")
        
    p_prod_cat = pd.DataFrame()
    if 'Product' in p_data.columns and 'Category' in p_data.columns:
        p_prod_cat = p_data.groupby('Product')['Category'].nunique().reset_index(name='COUNT(DISTINCT category)')
        output_lines.append(f"Query: SELECT product,COUNT(DISTINCT category) FROM `2_tbl_previous` GROUP BY product;\nResult:\n{format_df(p_prod_cat)}\n")
    else:
        output_lines.append("Query: SELECT product,COUNT(DISTINCT category) FROM `2_tbl_previous` GROUP BY product;\nResult: Missing columns.\n")
        
    output_lines.append(f"Query: SELECT DISTINCT(`DateExtracted`) FROM `1_tbl_current`;\n{check_and_format_distinct(c_data, 'DateExtracted')}")
    output_lines.append(f"Query: SELECT DISTINCT(`DateExtracted`) FROM `2_tbl_previous`;\n{check_and_format_distinct(p_data, 'DateExtracted')}")
    
    c_diff_month = pd.DataFrame()
    if 'DateExtracted' in c_data.columns:
        c_date_dt = pd.to_datetime(c_data['DateExtracted'], errors='coerce')
        now_month = datetime.datetime.now().month
        c_diff_month = c_data[c_date_dt.dt.month != now_month]
        output_lines.append(f"Query: SELECT `DateExtracted` FROM `1_tbl_current` WHERE MONTH(`DateExtracted`) <> MONTH(NOW());\nResult:\n{format_df(c_diff_month)}\n")
    else:
        output_lines.append("Query: SELECT `DateExtracted` FROM `1_tbl_current` WHERE MONTH(`DateExtracted`) <> MONTH(NOW());\nResult: Column 'DateExtracted' not found.\n")
        
    if 'Store ID' in c_data.columns and 'Store ID' in p_data.columns:
        c_stores = set(c_data['Store ID'].dropna().unique())
        p_stores_not_in_c = p_data[~p_data['Store ID'].isin(c_stores)]['Store ID'].dropna().unique()
        output_lines.append(f"Query: SELECT DISTINCT `Store ID` FROM `2_tbl_previous` WHERE `Store ID` NOT IN (SELECT DISTINCT `Store ID` FROM `1_tbl_current`);\nResult: {format_list(p_stores_not_in_c)}\n")
    else:
        output_lines.append("Query: SELECT DISTINCT `Store ID` FROM `2_tbl_previous` WHERE `Store ID` NOT IN ...;\nResult: Missing Store ID columns.\n")
        
    diff_null_stores_df = pd.DataFrame()
    if all(col in c_data.columns for col in ['Store ID', 'Category', 'Product']) and all(col in p_data.columns for col in ['Store ID', 'Category', 'Product']):
        c_counts = c_data.groupby(['Store ID', 'Category', 'Product']).size().reset_index(name='curr_count')
        p_counts = p_data.groupby(['Store ID', 'Category', 'Product']).size().reset_index(name='prev_count')
        merged_counts = pd.merge(p_counts, c_counts, on=['Store ID', 'Category', 'Product'], how='outer')
        merged_counts['diffrence'] = merged_counts['curr_count'] - merged_counts['prev_count']
        diff_null_stores_df = merged_counts[merged_counts['diffrence'].isna()]
        diff_null_stores = diff_null_stores_df['Store ID'].dropna().unique()
        output_lines.append(f"Query: SELECT DISTINCT `Store ID` FROM `vw_category_product_count_previous_vs_current_diffrence` WHERE diffrence IS NULL;\nResult: {format_list(diff_null_stores)}\n")
    else:
        output_lines.append("Query: SELECT DISTINCT `Store ID` FROM `vw_category_product_count_previous_vs_current_diffrence` WHERE diffrence IS NULL;\nResult: Missing required columns.\n")
        
    c_store_address_counts = pd.DataFrame()
    if 'Store ID' in c_data.columns and 'Store Address' in c_data.columns:
        grp = c_data.groupby('Store ID')['Store Address'].unique().reset_index()
        grp['COUNT(DISTINCT`store address`)'] = grp['Store Address'].apply(len)
        c_store_address_violations = grp[grp['COUNT(DISTINCT`store address`)'] > 1].copy()
        c_store_address_violations['Store Address'] = c_store_address_violations['Store Address'].apply(lambda x: ", ".join(map(str, x)))
        
        if not c_store_address_violations.empty:
            output_lines.append(f"Query: SELECT DISTINCT `store id`, COUNT(DISTINCT`store address`) FROM `1_tbl_current` GROUP BY `store id` HAVING COUNT(DISTINCT`store address`) > 1;\nResult: ⚠️ [WARNING] Store IDs with multiple different addresses found:\n{format_df(c_store_address_violations)}\n")
        else:
            output_lines.append("Query: SELECT DISTINCT `store id`, COUNT(DISTINCT`store address`) FROM `1_tbl_current` GROUP BY `store id` HAVING COUNT(DISTINCT`store address`) > 1;\nResult: ✅ No Store IDs found with multiple addresses.\n")
    else:
        output_lines.append("Query: SELECT DISTINCT `store id`, COUNT(DISTINCT`store address`) FROM `1_tbl_current` GROUP BY `store id` HAVING COUNT(DISTINCT`store address`) > 1;\nResult: Missing columns.\n")
        
    c_grp_addr_key = pd.DataFrame()
    cols_q67 = ['Store Name', 'Store Address', 'City', 'State', 'Store ID']
    if all(col in c_data.columns for col in cols_q67):
        grp = c_data.groupby(['Store Name', 'Store Address', 'City', 'State'])['Store ID'].unique().reset_index()
        grp['COUNT(DISTINCT`store id`)'] = grp['Store ID'].apply(len)
        c_grp_addr_key = grp[grp['COUNT(DISTINCT`store id`)'] > 1].copy()
        c_grp_addr_key['Store ID'] = c_grp_addr_key['Store ID'].apply(lambda x: ", ".join(map(str, x)))
        
        if not c_grp_addr_key.empty:
            output_lines.append(f"Query: SELECT `Store Name`,`Store Address`,`City`,`State`, COUNT(DISTINCT`store id`) FROM `1_tbl_current` GROUP BY `Store Name`,`Store Address`,`City`,`State` HAVING COUNT(DISTINCT`store id`) > 1;\nResult: ⚠️ [WARNING] Multiple Store IDs found for identical address keys:\n{format_df(c_grp_addr_key)}\n")
        else:
            output_lines.append("Query: SELECT `Store Name`,`Store Address`,`City`,`State`, COUNT(DISTINCT`store id`) FROM `1_tbl_current` GROUP BY `Store Name`,`Store Address`,`City`,`State` HAVING COUNT(DISTINCT`store id`) > 1;\nResult: ✅ No duplicate Store IDs found for identical address keys.\n")
    else:
        output_lines.append("Query: SELECT `Store Name`,`Store Address`,`City`,`State`, COUNT(DISTINCT`store id`) FROM `1_tbl_current` GROUP BY `Store Name`,`Store Address`,`City`,`State` HAVING COUNT(DISTINCT`store id`) > 1;\nResult: Missing columns.\n")
        
    p_grp_addr_key = pd.DataFrame()
    if all(col in p_data.columns for col in cols_q67):
        grp = p_data.groupby(['Store Name', 'Store Address', 'City', 'State'])['Store ID'].unique().reset_index()
        grp['COUNT(DISTINCT`store id`)'] = grp['Store ID'].apply(len)
        p_grp_addr_key = grp[grp['COUNT(DISTINCT`store id`)'] > 1].copy()
        p_grp_addr_key['Store ID'] = p_grp_addr_key['Store ID'].apply(lambda x: ", ".join(map(str, x)))
        
        if not p_grp_addr_key.empty:
            output_lines.append(f"Query: SELECT `Store Name`,`Store Address`,`City`,`State`, COUNT(DISTINCT`store id`) FROM `2_tbl_previous` GROUP BY `Store Name`,`Store Address`,`City`,`State` HAVING COUNT(DISTINCT`store id`) > 1;\nResult: ⚠️ [WARNING] Multiple Store IDs found for identical address keys:\n{format_df(p_grp_addr_key)}\n")
        else:
            output_lines.append("Query: SELECT `Store Name`,`Store Address`,`City`,`State`, COUNT(DISTINCT`store id`) FROM `2_tbl_previous` GROUP BY `Store Name`,`Store Address`,`City`,`State` HAVING COUNT(DISTINCT`store id`) > 1;\nResult: ✅ No duplicate Store IDs found for identical address keys.\n")
    else:
        output_lines.append("Query: SELECT `Store Name`,`Store Address`,`City`,`State`, COUNT(DISTINCT`store id`) FROM `2_tbl_previous` GROUP BY `Store Name`,`Store Address`,`City`,`State` HAVING COUNT(DISTINCT`store id`) > 1;\nResult: Missing columns.\n")
        
    c_grp_variant = pd.DataFrame()
    cols_q69 = ['Category', 'Product', 'Type', 'SubType / Size', 'Store ID']
    if all(col in c_data.columns for col in cols_q69):
        grp = c_data.groupby(cols_q69).size().reset_index(name='COUNT(*)')
        c_grp_variant = grp[grp['COUNT(*)'] > 1].sort_values(by='COUNT(*)', ascending=False)
        if not c_grp_variant.empty:
            output_lines.append(f"Query: SELECT category,product,`TYPE`,`SubType / Size`,`store id`,COUNT(*) FROM `1_tbl_current` GROUP BY category,product,TYPE,`SubType / Size`,`store id` HAVING COUNT(*) > 1;\nResult: ⚠️ [WARNING] Duplicate variant rows found:\n{format_df(c_grp_variant)}\n")
        else:
            output_lines.append("Query: SELECT category,product,`TYPE`,`SubType / Size`,`store id`,COUNT(*) FROM `1_tbl_current` GROUP BY category,product,TYPE,`SubType / Size`,`store id` HAVING COUNT(*) > 1;\nResult: ✅ No duplicate product variants inside stores.\n")
    else:
        output_lines.append("Query: SELECT category,product,`TYPE`,`SubType / Size`,`store id`,COUNT(*) FROM `1_tbl_current` GROUP BY category,product,TYPE,`SubType / Size`,`store id` HAVING COUNT(*) > 1;\nResult: Missing columns.\n")
        
    p_grp_variant = pd.DataFrame()
    if all(col in p_data.columns for col in cols_q69):
        grp = p_data.groupby(cols_q69).size().reset_index(name='COUNT(*)')
        p_grp_variant = grp[grp['COUNT(*)'] > 1].sort_values(by='COUNT(*)', ascending=False)
        if not p_grp_variant.empty:
            output_lines.append(f"Query: SELECT category,product,`TYPE`,`SubType / Size`,`store id`,COUNT(*) FROM `2_tbl_previous` GROUP BY category,product,TYPE,`SubType / Size`,`store id` HAVING COUNT(*) > 1;\nResult: ⚠️ [WARNING] Duplicate variant rows found:\n{format_df(p_grp_variant)}\n")
        else:
            output_lines.append("Query: SELECT category,product,`TYPE`,`SubType / Size`,`store id`,COUNT(*) FROM `2_tbl_previous` GROUP BY category,product,TYPE,`SubType / Size`,`store id` HAVING COUNT(*) > 1;\nResult: ✅ No duplicate product variants inside stores.\n")
    else:
        output_lines.append("Query: SELECT category,product,`TYPE`,`SubType / Size`,`store id`,COUNT(*) FROM `2_tbl_previous` GROUP BY category,product,TYPE,`SubType / Size`,`store id` HAVING COUNT(*) > 1;\nResult: Missing columns.\n")
    output_lines.append("----- End: RMS SQL - Date & Comparison Checks -----\n")

    # Section 6: Special Characters Checks
    output_lines.append("\n-------- Start: RMS SQL - Special Characters Checks --------")
    q71_res = pd.DataFrame()
    concat_cols = [
        'Competitor', 'Category', 'Product', 'Type', 'SubType / Size', 'Description', 
        'Price', 'Calories', 'Product Id', 'Store ID', 'Store Name', 'Store Address', 
        'City', 'State', 'Zip Code', 'Country', 'Phone', 'Latitude', 'Longitude', 
        'Product Url', 'DateExtracted'
    ]
    present_concat_cols = [col for col in concat_cols if col in c_data.columns]
    if present_concat_cols:
        concat_series = c_data[present_concat_cols].fillna('').agg(''.join, axis=1)
        bad_chars_1 = ['*', '!', '®', '™', '&', '?']
        mask_1 = concat_series.apply(lambda val: any(char in val for char in bad_chars_1))
        q71_res = c_data[mask_1]
        output_lines.append(f"Query: SELECT * FROM `1_tbl_current` WHERE CONCAT(...) LIKE ('%*%') OR ('%!%') OR ('%®%') OR ('%™%') OR ('%&%') OR ('%?%');\nResult:\n{format_df(q71_res, max_rows=10)}\n")
        
        bad_chars_2 = ['*', '!', '®', '™', '?']
        mask_2 = concat_series.apply(lambda val: any(char in val for char in bad_chars_2))
        q72_res = c_data[mask_2]
        output_lines.append(f"Query: SELECT * FROM `1_tbl_current` WHERE CONCAT(...) LIKE ('%*%') OR ('%!%') OR ('%®%') OR ('%™%') OR ('%?%');\nResult:\n{format_df(q72_res, max_rows=10)}\n")
        
        bad_chars_3 = ['*', '®', '™']
        mask_3 = concat_series.apply(lambda val: any(char in val for char in bad_chars_3))
        q73_res = c_data[mask_3]
        output_lines.append(f"Query: SELECT * FROM `1_tbl_current` WHERE CONCAT(...) LIKE ('%*%') OR ('%®%') OR ('%™%');\nResult:\n{format_df(q73_res, max_rows=10)}\n")
        
        bad_chars_4 = ['®', '™']
        mask_4 = concat_series.apply(lambda val: any(char in val for char in bad_chars_4))
        q74_res = c_data[mask_4]
        output_lines.append(f"Query: SELECT * FROM `1_tbl_current` WHERE CONCAT(...) LIKE ('%®%') OR ('%™%');\nResult:\n{format_df(q74_res, max_rows=10)}\n")
    else:
        output_lines.append("Query: CONCAT Special Characters check;\nResult: No relevant columns found for concat check.\n")
    output_lines.append("----- End: RMS SQL - Special Characters Checks -----\n")

    # Section 7: Store Coverage Percentage
    output_lines.append("\n-------- Start: RMS SQL - Store Coverage Percentage --------")
    c_coverage = pd.DataFrame()
    grp_pct_cols = ['Category', 'Product', 'Type', 'SubType / Size']
    present_grp_pct_cols = [col for col in grp_pct_cols if col in c_data.columns]
    if present_grp_pct_cols and 'Store ID' in c_data.columns:
        total_dist_stores = c_data['Store ID'].nunique()
        if total_dist_stores > 0:
            c_coverage = c_data.groupby(present_grp_pct_cols)['Store ID'].nunique().reset_index(name='store_count')
            c_coverage['percentage'] = (c_coverage['store_count'] * 100.0 / total_dist_stores).round(2)
            c_coverage = c_coverage.sort_values(by='percentage', ascending=False)
            output_lines.append(f"Query: SELECT Category,Product,TYPE,`SubType / Size`,COUNT(DISTINCT `Store ID`) AS store_count, ROUND(...) AS percentage FROM `1_tbl_current` GROUP BY Category, Product, TYPE, `SubType / Size` ORDER BY percentage DESC;\nResult:\n{format_df(c_coverage)}\n")
        else:
            output_lines.append("Query: Store Coverage Percentage;\nResult: Total distinct Store ID is 0.\n")
    else:
        output_lines.append("Query: Store Coverage Percentage;\nResult: Missing required columns.\n")
    output_lines.append("----- End: RMS SQL - Store Coverage Percentage -----\n")

    return None


def run_validation(ip1, ip2, country, output_path, ftype):
    output_lines = []
    missing_stores = []
    try:
        output_lines.append("============STARTING VALIDATION ===========")

        delimiter = detect_delimiter(ip1)

        c_data = pd.read_csv(ip1, sep=delimiter, dtype=str)
        c_data = standardize_columns(c_data)

        p_data = pd.read_csv(ip2, sep=delimiter, dtype=str)
        p_data = standardize_columns(p_data)

        output_lines.append(f"✅ Files loaded successfully using delimiter: '{delimiter}'")

        if c_data.duplicated().any():
            dup_rows = c_data[c_data.duplicated()]
            output_lines.append(f"⚠️ Duplicate rows found in current data: {len(dup_rows)}")
            output_lines.append(dup_rows.to_string(index=False))
            c_data = c_data.drop_duplicates()

        # Competitor Check
        output_lines.append("\n-------- Start: Competitor Check --------")
        if 'Competitor' not in c_data.columns or 'Competitor' not in p_data.columns:
            output_lines.append("[WARN] Competitor column missing in one or both files.")
        else:
            c_comp = c_data['Competitor'].dropna().unique()
            p_comp = p_data['Competitor'].dropna().unique()
            if len(c_comp) != 1 or len(p_comp) != 1 or c_comp[0] != p_comp[0]:
                output_lines.append("❌ Competitor mismatch:")
                output_lines.append(f"Current: {list(c_comp)} | Previous: {list(p_comp)}")
            else:
                output_lines.append(f"✅ Competitor({ftype}): {c_comp[0]}")
        output_lines.append("--------- End: Competitor Check ---------\n")

        # Data Counts
        output_lines.append(f"Total Count->   Current: {c_data.shape},  Previous: {p_data.shape}")
        output_lines.append(f"Distinct(Store IDs)->   Current: {c_data['Store ID'].nunique()},  Previous: {p_data['Store ID'].nunique()}")

        try:
            total_rows = c_data.shape[0] + p_data.shape[0]
            if total_rows == 0:
                output_lines.append("⚠️ Both datasets are empty.")
            else:
                diff_percent = ((c_data.shape[0] - p_data.shape[0]) / total_rows) * 100
                if diff_percent > 0:
                    output_lines.append(f"📈 Current data increased by {round(diff_percent, 2)}%")
                else:
                    output_lines.append(f"📉 Current data decreased by {abs(round(diff_percent, 2))}%")
        except Exception as e:
            output_lines.append(f"[ERROR] Calculating data difference: {e}")

        if ftype == 'FRG' or ftype == 'YellowCab':
            output_lines.append(f"file type is {ftype}")
        else:
            output_lines.append("\n------ Start: File Type Check ---------")
            type_of_file(c_data, p_data, output_lines, ftype)
            output_lines.append("------ End: File Type Check -----------\n")

        if c_data['Country'].nunique() > 1:
            output_lines.append("❌ Country more than one")

        # Sectioned function calls
        output_lines.append("\n------- Start: Latitude/Longitude/ZIP Check ------")
        lat_long_zip(country, c_data, output_lines)
        output_lines.append("----- End: Latitude/Longitude/ZIP Check -----\n")

        output_lines.append("\n------ Start: Null Value Check ------")
        check_null_values(c_data, output_lines, ftype)
        output_lines.append("------ End: Null Value Check ------\n")

        output_lines.append("\n----- Start: Symbol Violation Check -----")
        check_symbol_violations(c_data, output_lines)
        output_lines.append("----- End: Symbol Violation Check ------\n")

        output_lines.append("\n------ Start: Duplicate Product Check ----")
        check_duplicate_products(c_data, output_lines, ftype)
        output_lines.append("----- End: Duplicate Product Check -----\n")

        output_lines.append("\n----- Start: Store ID Not in Current -----")
        missing_stores = not_in_prev(c_data, p_data, output_lines)
        output_lines.append("----- End: Store ID Not in Current -----\n")

        output_lines.append("\n--- Start: Category Not in Current ---")
        cat_not_in(c_data, p_data, output_lines)
        output_lines.append("--- End: Category Not in Current ---\n")

        excel_queries_path = None
        if ftype in ['RMS', 'FRG']:
            excel_queries_path = run_rms_sql_validation(c_data, p_data, output_lines, ftype)

        # DateExtracted check
        unique_dates = c_data['DateExtracted'].unique()
        unique_date = [udate.split()[0] for udate in unique_dates]
        unique_date = list(set(unique_date))
        output_lines.append(f"Dates of Scraping: {', '.join(unique_date)}")

        # Compute exact missing products (in previous but not in current)
        missing_products_df = pd.DataFrame()
        try:
            if 'Product' in c_data.columns and 'Product' in p_data.columns:
                c_prods = set(c_data['Product'].dropna().astype(str).str.strip().unique())
                p_prods = set(p_data['Product'].dropna().astype(str).str.strip().unique())
                missing_prods = p_prods - c_prods
                if missing_prods:
                    cols_to_extract = [col for col in ['Store ID', 'Category', 'Product'] if col in p_data.columns]
                    missing_products_df = p_data[p_data['Product'].astype(str).str.strip().isin(missing_prods)][cols_to_extract].drop_duplicates()
        except Exception as mp_err:
            output_lines.append(f"[ERROR] Could not compute exact missing products list: {mp_err}")

        # Compute fuzzy missing products (in previous but not in current, similarity < 75%)
        fuzzy_missing_products_df = pd.DataFrame()
        try:
            if 'Product' in c_data.columns and 'Product' in p_data.columns:
                import difflib
                
                # Get unique cleaned products
                c_prods_clean = [str(x).strip() for x in c_data['Product'].dropna().unique()]
                p_prods_clean = [str(x).strip() for x in p_data['Product'].dropna().unique()]
                
                # Map lowercase to original case for lookup
                c_prods_lower = {x.lower(): x for x in c_prods_clean}
                p_prods_lower = {x.lower(): x for x in p_prods_clean}
                
                # Exact set difference in lowercase
                exact_missing_lower = set(p_prods_lower.keys()) - set(c_prods_lower.keys())
                
                fuzzy_missing_orig_names = []
                c_prods_list_lower = list(c_prods_lower.keys())
                
                for p_prod_l in exact_missing_lower:
                    best_ratio = 0.0
                    for c_prod_l in c_prods_list_lower:
                        ratio = difflib.SequenceMatcher(None, p_prod_l, c_prod_l).ratio()
                        if ratio > best_ratio:
                            best_ratio = ratio
                            if best_ratio >= 0.75:
                                break
                    if best_ratio < 0.75:
                        fuzzy_missing_orig_names.append(p_prods_lower[p_prod_l])
                
                if fuzzy_missing_orig_names:
                    cols_to_extract = [col for col in ['Store ID', 'Category', 'Product'] if col in p_data.columns]
                    fuzzy_missing_products_df = p_data[p_data['Product'].astype(str).str.strip().isin(fuzzy_missing_orig_names)][cols_to_extract].drop_duplicates()
        except Exception as fmp_err:
            output_lines.append(f"[ERROR] Could not compute fuzzy missing products list: {fmp_err}")

        if not missing_products_df.empty:
            output_lines.append("\n--- Start: Missing Products List (Previous but not in Current) ---")
            output_lines.append(f"Total Unique Combinations: {len(missing_products_df)}")
            output_lines.append(missing_products_df.head(50).to_string(index=False))
            if len(missing_products_df) > 50:
                output_lines.append(f"... (showing first 50 of {len(missing_products_df)} rows)")
            output_lines.append("--- End: Missing Products List (Previous but not in Current) ---\n")

        if not fuzzy_missing_products_df.empty:
            output_lines.append("\n--- Start: Fuzzy Missing Products List (Previous but not in Current, Similarity < 75%) ---")
            output_lines.append(f"Total Unique Combinations: {len(fuzzy_missing_products_df)}")
            output_lines.append(fuzzy_missing_products_df.head(50).to_string(index=False))
            if len(fuzzy_missing_products_df) > 50:
                output_lines.append(f"... (showing first 50 of {len(fuzzy_missing_products_df)} rows)")
            output_lines.append("--- End: Fuzzy Missing Products List (Previous but not in Current, Similarity < 75%) ---\n")

        output_lines.append("===== VALIDATION COMPLETE =====")

    except Exception as main_err:
        traceback.print_exc()
        output_lines.append(f"[FATAL ERROR] Validation failed: {main_err}")

    log_text = "\n".join(str(line) for line in output_lines)
    return log_text, missing_stores, missing_products_df, fuzzy_missing_products_df


def _parse_log(log_text):
    sections = []
    current = {"title": "Overview", "items": []}
    issue_counts = {"error": 0, "warn": 0, "pass": 0, "info": 0}

    for raw in log_text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("----") or line.startswith("---"):
            if "Start:" in line:
                title = line.replace("-", "").replace("Start:", "").strip()
                if current["items"]:
                    sections.append(current)
                current = {"title": title or "Section", "items": []}
            continue
        if line.startswith("===="):
            continue

        level = "info"
        if line.startswith("✅") or "No duplicate" in line or "No missing categories" in line:
            level = "pass"
        elif line.startswith("❌") or line.startswith("[FATAL") or line.startswith("[ERROR]"):
            level = "error"
        elif line.startswith("🟡") or line.startswith("[WARN]") or "Special character" in line:
            level = "warn"
        elif line.startswith("📈") or line.startswith("📉") or line.startswith("⚠️"):
            level = "warn"

        issue_counts[level] = issue_counts.get(level, 0) + 1
        current["items"].append({"level": level, "text": line})

    if current["items"]:
        sections.append(current)
    return sections, issue_counts


def _extract_metrics(log_text, missing_stores):
    metrics = {
        "missing_stores": len(missing_stores or []),
        "current_rows": "—",
        "previous_rows": "—",
        "current_stores": "—",
        "previous_stores": "—",
        "competitor": "—",
        "data_change": "—",
    }
    m = re.search(r"Total Count->\s*Current:\s*\((\d+),\s*\d+\),\s*Previous:\s*\((\d+),\s*\d+\)", log_text)
    if m:
        metrics["current_rows"] = m.group(1)
        metrics["previous_rows"] = m.group(2)
    m = re.search(r"Distinct\(Store IDs\)->\s*Current:\s*(\d+),\s*Previous:\s*(\d+)", log_text)
    if m:
        metrics["current_stores"] = m.group(1)
        metrics["previous_stores"] = m.group(2)
    m = re.search(r"Competitor\([^)]+\):\s*(.+)", log_text)
    if m:
        metrics["competitor"] = m.group(1).strip()
    m = re.search(r"Current data (increased|decreased) by ([\d.]+)%", log_text)
    if m:
        metrics["data_change"] = f"{m.group(2)}% {m.group(1)}"
    return metrics


def _level_badge(level):
    return {
        "pass": ("Pass", "#10b981", "rgba(16, 185, 129, 0.15)"),
        "warn": ("Warning", "#f59e0b", "rgba(245, 158, 11, 0.15)"),
        "error": ("Error", "#ef4444", "rgba(239, 68, 68, 0.15)"),
        "info": ("Info", "#6366f1", "rgba(99, 102, 241, 0.15)"),
    }.get(level, ("Info", "#64748b", "rgba(100, 116, 139, 0.15)"))


def _build_html(log_text, meta, missing_stores, chart_lib_tag=""):
    sections, issue_counts = _parse_log(log_text)
    metrics = _extract_metrics(log_text, missing_stores)
    charts = json.dumps({
        "issues": {
            "labels": ["Pass", "Warnings", "Errors", "Info"],
            "data": [
                issue_counts.get("pass", 0),
                issue_counts.get("warn", 0),
                issue_counts.get("error", 0),
                issue_counts.get("info", 0),
            ],
        }
    })

    section_html = ""
    for sec in sections:
        items_html = ""
        for item in sec["items"]:
            label, color, bg = _level_badge(item["level"])
            items_html += (
                f'<div class="finding" style="border-left:4px solid {color};background:{bg}">'
                f'<span class="badge" style="color:{color}">{label}</span>'
                f'<span class="txt">{item["text"]}</span></div>'
            )
        empty_msg = '<p class="empty">No items</p>'
        section_html += (
            f'<div class="sec"><h3>{sec["title"]}</h3>'
            f'{items_html or empty_msg}</div>'
        )

    missing_html = ""
    if missing_stores:
        rows = "".join(
            f"<tr><td>{s.get('Store ID','')}</td><td>{s.get('Store Name','')}</td>"
            f"<td>{s.get('Store Address','')}</td><td>{s.get('City','')}</td>"
            f"<td>{s.get('Zip Code','')}</td></tr>"
            for s in missing_stores[:100]
        )
        extra = (
            f"<p class='note'>Showing first 100 of {len(missing_stores)} missing stores.</p>"
            if len(missing_stores) > 100 else ""
        )
        missing_html = (
            f"<div class='sec'><h3>Missing Stores</h3>"
            f"<table><thead><tr><th>Store ID</th><th>Name</th><th>Address</th>"
            f"<th>City</th><th>Zip</th></tr></thead><tbody>{rows}</tbody></table>{extra}</div>"
        )

    safe_log = log_text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="UTF-8"><title>Validation Report</title>
{chart_lib_tag}
<style>
*{{margin:0;padding:0;box-sizing:border-box}}
body{{font-family:'Segoe UI',Roboto,Arial,sans-serif;background:#0f172a;color:#e2e8f0;padding:28px}}
.wrap{{max-width:1200px;margin:0 auto}}
.hero{{background:linear-gradient(135deg,#0ea5e9,#6366f1);border-radius:18px;padding:28px 32px;margin-bottom:22px}}
.hero h1{{color:#fff;font-size:28px;margin-bottom:8px}}
.hero p{{color:#e0e7ff;font-size:14px}}
.cards{{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:14px;margin-bottom:22px}}
.card{{background:#1e293b;border:1px solid #334155;border-radius:14px;padding:16px 18px}}
.card .lbl{{font-size:11px;color:#94a3b8;text-transform:uppercase}}
.card .val{{font-size:26px;font-weight:700;margin-top:6px;color:#f8fafc}}
.grid2{{display:grid;grid-template-columns:1fr 1fr;gap:18px;margin-bottom:22px}}
.chart-box,.log-box{{background:#1e293b;border:1px solid #334155;border-radius:14px;padding:18px}}
.chart-box h3,.log-box h3{{font-size:15px;margin-bottom:12px;color:#cbd5e1}}
.sec{{background:#1e293b;border:1px solid #334155;border-radius:14px;padding:18px;margin-bottom:16px}}
.sec h3{{font-size:16px;margin-bottom:12px;color:#e2e8f0;border-bottom:1px solid #334155;padding-bottom:8px}}
.finding{{padding:10px 12px;margin-bottom:8px;border-radius:8px;font-size:13px;line-height:1.5}}
.badge{{font-weight:700;margin-right:8px;font-size:12px}}
.txt{{color:#cbd5e1}}
table{{width:100%;border-collapse:collapse;font-size:13px}}
th{{background:#334155;color:#f1f5f9;text-align:left;padding:9px 10px}}
td{{padding:8px 10px;border-bottom:1px solid #273449;color:#cbd5e1}}
pre.log{{background:#0b1220;border-radius:10px;padding:14px;font-size:12px;color:#94a3b8;max-height:420px;overflow:auto;white-space:pre-wrap}}
</style></head><body><div class="wrap">
<div class="hero"><h1>Data Validation Report</h1>
<p>Country: <b>{meta.get('country','')}</b> | Type: <b>{meta.get('ftype','')}</b> |
Date: <b>{meta.get('run_date','')}</b> | Competitor: <b>{metrics['competitor']}</b></p></div>
<div class="cards">
<div class="card"><div class="lbl">Current Rows</div><div class="val">{metrics['current_rows']}</div></div>
<div class="card"><div class="lbl">Previous Rows</div><div class="val">{metrics['previous_rows']}</div></div>
<div class="card"><div class="lbl">Current Stores</div><div class="val">{metrics['current_stores']}</div></div>
<div class="card"><div class="lbl">Missing Stores</div><div class="val" style="color:#f87171">{metrics['missing_stores']}</div></div>
<div class="card"><div class="lbl">Data Change</div><div class="val" style="font-size:18px">{metrics['data_change']}</div></div>
<div class="card"><div class="lbl">Warnings</div><div class="val" style="color:#fbbf24">{issue_counts.get('warn',0)}</div></div>
</div>
<div class="grid2">
<div class="chart-box"><h3>Findings Overview</h3><canvas id="issueChart"></canvas></div>
<div class="log-box"><h3>Full Text Log</h3><pre class="log">{safe_log}</pre></div>
</div>{missing_html}{section_html}
</div>
<script>
const D={charts};
Chart.defaults.color='#94a3b8';
new Chart(document.getElementById('issueChart'),{{type:'doughnut',
data:{{labels:D.issues.labels,datasets:[{{data:D.issues.data,backgroundColor:['#10b981','#f59e0b','#ef4444','#6366f1'],borderWidth:0}}]}},
options:{{plugins:{{legend:{{position:'bottom'}}}},cutout:'60%'}}}});
</script></body></html>"""


def build_validation_reports(log_text, missing_stores, source_filename, country, ftype, missing_products_df=None, fuzzy_missing_products_df=None):
    meta = {
        "country": country,
        "ftype": ftype,
        "run_date": date.today().isoformat(),
        "source_file": source_filename or "",
    }
    name = ftype
    m = re.search(r"Competitor\([^)]+\):\s*(.+)", log_text)
    if m:
        name = m.group(1).strip()
        meta["competitor"] = name

    report_dir, report_month = get_monthly_report_dir(
        "Validation", name, source_filename=source_filename
    )
    safe = re.sub(r"[^A-Za-z0-9]+", "_", str(name)).strip("_") or "Report"
    
    txt_content = log_text

    lib_path = os.path.join(os.path.dirname(__file__), "chart.umd.min.js")
    if os.path.exists(lib_path):
        with open(lib_path, "r", encoding="utf-8") as lf:
            chart_lib = "<script>\n" + lf.read() + "\n</script>"
    else:
        chart_lib = '<script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.1/dist/chart.umd.min.js"></script>'

    html_content = _build_html(log_text, meta, missing_stores, chart_lib)

    xlsx_bytes = None
    if ftype in ['RMS', 'FRG'] or (missing_products_df is not None and not missing_products_df.empty) or (fuzzy_missing_products_df is not None and not fuzzy_missing_products_df.empty):
        import io
        excel_buffer = io.BytesIO()
        try:
            with pd.ExcelWriter(excel_buffer, engine='openpyxl') as writer:
                if missing_products_df is not None and not missing_products_df.empty:
                    missing_products_df.to_excel(writer, sheet_name="Exact Missing Products", index=False)
                else:
                    pd.DataFrame([{"Message": "No exact missing products found. All previous products are present in the current month."}]).to_excel(writer, sheet_name="Exact Missing Products", index=False)
                
                if fuzzy_missing_products_df is not None and not fuzzy_missing_products_df.empty:
                    fuzzy_missing_products_df.to_excel(writer, sheet_name="Fuzzy Missing Products", index=False)
                else:
                    pd.DataFrame([{"Message": "No fuzzy missing products found. All previous products have a close match (>= 75% similarity) in the current month."}]).to_excel(writer, sheet_name="Fuzzy Missing Products", index=False)
            xlsx_bytes = excel_buffer.getvalue()
        except Exception as ex_err:
            print(f"[ERROR] Could not save combined Excel report in memory: {ex_err}")
        finally:
            excel_buffer.close()

    _, issue_counts = _parse_log(log_text)
    metrics = _extract_metrics(log_text, missing_stores)
    summary = {
        **metrics,
        **meta,
        "Report Month": report_month,
        "Reports Folder": report_dir,
        "TXT File": f"Validation_Report_{safe}.txt",
        "HTML File": f"Validation_Report_{safe}.html",
        "Missing Products Excel File": f"Missing_Products_Report_{safe}.xlsx",
        "warnings": issue_counts.get("warn", 0),
        "errors": issue_counts.get("error", 0),
        "passes": issue_counts.get("pass", 0),
    }
    return txt_content, html_content, xlsx_bytes, summary