"""
Google Maps store status checker — missing stores ke liye dynamic module.
Created By kapil joshi 23-06-2026 | Refactored for RMS Validator UI
"""

import os
import re
import time
import math
from datetime import date
from urllib.parse import quote_plus
from concurrent.futures import ThreadPoolExecutor, as_completed

from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from webdriver_manager.chrome import ChromeDriverManager

from report_paths import get_monthly_report_dir, safe_folder_name

# CRETED BY KAPIL JOSHI 07/06/2026 | Refactored for RMS Validator UI

BASE_REPORTS_DIR = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "Downlod_Reports",
    "Store_Status_Check",
)

STATUS_FOLDERS = {
    "DELETED": "Permanently_Closed",
    "Temporarily Closed": "Temporarily_Closed",
    "EXIST": "Open",
    "ERROR": "Error",
}


def clean_filename(name):
    return re.sub(r'[\\/*?:"<>|]', "_", str(name))


def _safe_competitor(name):
    return safe_folder_name(name)


def get_status_folders(competitor, source_filename=None, base_dir=None):
    """Month / Competitor wise — Downlod_Reports/Store_Status_Check/{YYYY-MM}/{Competitor}/"""
    report_root, _ = get_monthly_report_dir(
        "Store_Status_Check",
        competitor,
        source_filename=source_filename,
        base_dir=os.path.dirname(BASE_REPORTS_DIR) if base_dir is None else base_dir,
    )
    folders = {}
    for status_key, folder_name in STATUS_FOLDERS.items():
        path = os.path.join(report_root, folder_name)
        os.makedirs(path, exist_ok=True)
        folders[status_key] = path
    return report_root, folders


def _build_query(competitor, address, city, zipcode):
    """Clean query — extra commas / spaces hatao."""
    parts = [competitor, address, city, zipcode]
    cleaned = []
    for p in parts:
        p = str(p or "").strip().strip(",")
        if p and p.lower() != "nan":
            cleaned.append(p)
    return ", ".join(cleaned)


def create_driver(headless=False):
    options = webdriver.ChromeOptions()
    
    # Auto-detect Linux (Streamlit Community Cloud is Linux)
    import platform
    is_linux = platform.system() == "Linux"
    
    if headless or is_linux:
        options.add_argument("--headless=new")
        options.add_argument("--no-sandbox")
        options.add_argument("--disable-dev-shm-usage")
        options.add_argument("--disable-gpu")
        options.add_argument("--window-size=1920,1080")
        
    options.add_argument("--start-maximized")
    options.add_argument("--disable-notifications")
    options.add_argument("--lang=en-US")
    options.add_argument("--disable-blink-features=AutomationControlled")
    options.add_experimental_option("excludeSwitches", ["enable-automation"])
    
    # On Linux (Streamlit Cloud), try to use the system installed Chromium & chromedriver directly first
    if is_linux:
        try:
            return webdriver.Chrome(options=options)
        except Exception as linux_err:
            print(f"System Chromium init failed: {linux_err}. Trying ChromeDriverManager fallback...")
            
    # For Windows/macOS local runs or fallback, use ChromeDriverManager
    try:
        return webdriver.Chrome(
            service=Service(ChromeDriverManager().install()),
            options=options,
        )
    except Exception as e:
        raise RuntimeError(
            f"Failed to initialize Chrome Driver.\n"
            f"Error: {e}\n"
            f"Please ensure Google Chrome is installed. If running on Streamlit Cloud, "
            f"ensure packages.txt exists at the root with 'chromium' and 'chromium-driver'."
        )


def _dismiss_consent(driver):
    """Google cookie / consent popup band karo agar aaye."""
    consent_xpaths = [
        "//button[contains(., 'Accept all')]",
        "//button[contains(., 'Reject all')]",
        "//button[contains(., 'I agree')]",
        "//button[@aria-label='Accept all']",
    ]
    for xp in consent_xpaths:
        try:
            buttons = driver.find_elements(By.XPATH, xp)
            for btn in buttons:
                if btn.is_displayed():
                    btn.click()
                    time.sleep(1.5)
                    return
        except Exception:
            pass


def _get_page_text(driver):
    """Poori page ka visible text — status detect karne ke liye."""
    texts = []
    try:
        texts.append(driver.find_element(By.TAG_NAME, "body").text or "")
    except Exception:
        pass

    selectors = [
        "div[role='main']",
        "div.m6QErb",
        "h1",
        "span",
    ]
    for sel in selectors:
        try:
            for el in driver.find_elements(By.CSS_SELECTOR, sel):
                t = (el.text or "").strip()
                if t:
                    texts.append(t)
        except Exception:
            pass

    return " ".join(texts)


def _detect_status(driver):
    """Google Maps page se status nikalna."""
    combined_text = _get_page_text(driver)

    if "Permanently closed" in combined_text:
        return "DELETED", "Permanently Closed"
    if "Temporarily closed" in combined_text:
        return "Temporarily Closed", "Temporarily Closed"
    return "EXIST", "Open"


def _open_maps_search(driver, query, wait_seconds=10):
    """Direct search URL — search box element ki zarurat nahi."""
    url = "https://www.google.com/maps/search/" + quote_plus(query)
    driver.get(url)

    try:
        WebDriverWait(driver, wait_seconds).until(
            EC.presence_of_element_located((By.TAG_NAME, "body"))
        )
    except Exception:
        pass

    time.sleep(4)
    _dismiss_consent(driver)
    time.sleep(2)

    # Side panel scroll (status text dikhne ke liye)
    try:
        panel = driver.find_element(By.CSS_SELECTOR, "div.m6QErb.DxyBCb.kA9KIf.dS8AEf")
        driver.execute_script("arguments[0].scrollTop += 200;", panel)
        time.sleep(1.5)
    except Exception:
        pass


def check_single_store(driver, store, folders, competitor_fallback=""):
    """
    Ek store Google Maps pe check karo.
    store dict: Store ID, Store Address, City, Zip Code, Competitor
    """
    store_id = store.get("Store ID", "")
    address = store.get("Store Address", "")
    city = store.get("City", "")
    zipcode = store.get("Zip Code", "")
    competitor = (store.get("Competitor") or competitor_fallback or "").strip()

    query = _build_query(competitor, address, city, zipcode)
    filename = clean_filename(f"{store_id}_{address}_{city}_{zipcode}")

    result = {
        "Store ID": store_id,
        "Store Name": store.get("Store Name", ""),
        "Store Address": address,
        "City": city,
        "Zip Code": zipcode,
        "Competitor": competitor,
        "Query": query,
        "Status Code": "ERROR",
        "Status Label": "Error",
        "Screenshot": "",
        "Error": "",
    }

    if not address and not city:
        result["Error"] = "Store Address / City missing in previous file"
        return result

    try:
        _open_maps_search(driver, query)

        status_code, status_label = _detect_status(driver)
        folder = folders.get(status_code, folders.get("ERROR"))
        screenshot_path = os.path.join(folder, f"{filename}.png")
        driver.save_screenshot(screenshot_path)

        result["Status Code"] = status_code
        result["Status Label"] = status_label
        result["Screenshot"] = screenshot_path
        time.sleep(2)

    except Exception as exc:
        result["Error"] = str(exc).split("\n")[0][:300]
        try:
            err_folder = folders.get("ERROR")
            if err_folder:
                screenshot_path = os.path.join(err_folder, f"{filename}.png")
                driver.save_screenshot(screenshot_path)
                result["Screenshot"] = screenshot_path
        except Exception:
            pass

    return result


def _process_chunk(stores_chunk, folders, competitor, headless):
    """Ek thread / ek Chrome — apne chunk ke saare stores check karo."""
    driver = create_driver(headless=headless)
    chunk_results = []
    try:
        for store in stores_chunk:
            comp = store.get("Competitor") or competitor
            chunk_results.append(
                check_single_store(driver, store, folders, competitor_fallback=comp)
            )
    finally:
        driver.quit()
    return chunk_results


def _summarize_results(results):
    return {
        "deleted": sum(1 for r in results if r.get("Status Code") == "DELETED"),
        "temp": sum(1 for r in results if r.get("Status Code") == "Temporarily Closed"),
        "open": sum(1 for r in results if r.get("Status Code") == "EXIST"),
        "errors": sum(1 for r in results if r.get("Status Code") == "ERROR"),
    }


def check_missing_stores(
    stores,
    progress_callback=None,
    headless=False,
    source_filename=None,
    max_workers=3,
):
    """
    Missing stores pe Google Maps check — parallel threads (har thread apna Chrome).
    Returns: (results_list, report_root_folder)
    """
    if not stores:
        return [], None

    competitor = "Unknown"
    for s in stores:
        if s.get("Competitor"):
            competitor = s["Competitor"]
            break

    report_root, folders = get_status_folders(competitor, source_filename=source_filename)
    total = len(stores)
    workers = max(1, min(int(max_workers), total, 8))

    # Stores ko workers me baant do — har worker ek Chrome reuse karega
    chunk_size = math.ceil(total / workers)
    chunks = [stores[i:i + chunk_size] for i in range(0, total, chunk_size)]

    results = [None] * total
    completed = 0
    all_done = []

    with ThreadPoolExecutor(max_workers=workers) as executor:
        future_map = {}
        offset = 0
        for chunk in chunks:
            future = executor.submit(_process_chunk, chunk, folders, competitor, headless)
            future_map[future] = offset
            offset += len(chunk)

        for future in as_completed(future_map):
            start_idx = future_map[future]
            chunk_results = future.result()
            for j, res in enumerate(chunk_results):
                results[start_idx + j] = res
                all_done.append(res)
            completed += len(chunk_results)

            if progress_callback:
                stats = _summarize_results([r for r in results if r])
                progress_callback(
                    completed,
                    total,
                    chunk_results[-1] if chunk_results else {},
                    stats,
                    workers,
                )

    return results, report_root


if __name__ == "__main__":
    from validator import get_missing_stores, detect_delimiter, standardize_columns
    import pandas as pd

    ip1 = r"2026_07_SmashBurger.txt"
    ip2 = r"2026_06_SmashBurger.txt"
    d = detect_delimiter(ip1)
    c = standardize_columns(pd.read_csv(ip1, sep=d, dtype=str))
    p = standardize_columns(pd.read_csv(ip2, sep=d, dtype=str))
    stores = get_missing_stores(c, p)

    def _print_progress(i, total, store, stats=None, workers=1):
        print(f"[{i}/{total}] workers={workers} | last={store.get('Store ID')} | stats={stats}")

    out, folder = check_missing_stores(
        stores, progress_callback=_print_progress, headless=True, max_workers=2
    )
    for r in out:
        print(f"{r['Store ID']} | {r['Status Label']} | Error: {r.get('Error','')}")
    print(f"Saved in: {folder}")
