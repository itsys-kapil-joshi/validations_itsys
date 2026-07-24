"""Report folder paths — Month / Competitor structure."""

import os
import re
from datetime import date


def month_from_filename(filename):
    """
    File name se month nikalo.
    2026_07_SmashBurger.txt -> 2026-07
    2026-06-BobEvans.csv   -> 2026-06
    """
    if not filename:
        return date.today().strftime("%Y-%m")

    base = os.path.basename(str(filename))
    match = re.match(r"^(\d{4})[_\-\.](\d{1,2})", base)
    if match:
        return f"{match.group(1)}-{int(match.group(2)):02d}"
    return date.today().strftime("%Y-%m")


def safe_folder_name(name):
    cleaned = re.sub(r"[^A-Za-z0-9]+", "_", str(name or "Unknown")).strip("_")
    return cleaned or "Unknown"


def get_monthly_report_dir(report_type, name, source_filename=None, base_dir=None):
    """
    Downlod_Reports/{report_type}/{YYYY-MM}/{Name}/
    Example: Downlod_Reports/Product_Mapping/2026-07/SmashBurger/
    """
    base_dir = base_dir or os.path.join(
        os.path.dirname(os.path.abspath(__file__)),
        "Downlod_Reports",
    )
    month = month_from_filename(source_filename)
    safe_name = safe_folder_name(name)
    folder = os.path.join(base_dir, report_type, month, safe_name)
    return folder, month
