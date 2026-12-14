"""Paths are relative to the distribution root and independent of the shell's directory."""
from pathlib import Path

TOOL = Path(__file__).resolve().parent
ROOT = TOOL.parent
MANIFESTS = TOOL / "manifests"
MARKDOWN = ROOT / "markdown"
INDEX = MARKDOWN / "index.jsonl"
REVIEW = TOOL / "review.html"
WORK = Path("crawler/data")
B5 = "aao_nonprecedent_b5"
DHANASAR = "precedent_dhanasar"
POLICY = "policy_manual_eb2_niw"
EXPORT = "policy_manual_eb2_niw_export_html"
POLICY_NAME = "USCIS_Policy_Manual_6_F_5"
POLICY_PAGE = "uscis_policy_manual_vol6_partf_ch5.html"
POLICY_EXPORT = "uscis_policy_manual_vol6_partf_ch5_export.html"
POLICY_SNAPSHOT = Path("crawler/sources") / (POLICY_NAME + ".html")
DHANASAR_NAME = "Matter_of_Dhanasar"
PDFS = Path("pdfs")
DHANASAR_PDF = PDFS / (DHANASAR_NAME + ".pdf")
POLICY_PDF = PDFS / (POLICY_NAME + ".pdf")
LIBRARY_SLUG = "eb2-niw-case-library"
