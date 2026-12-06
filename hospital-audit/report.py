"""Builds the final prioritized list of unresolved items and its download files."""
from io import BytesIO

import pandas as pd
from openpyxl.styles import Alignment, Font, PatternFill

SEVERITY_ORDER = {"High": 0, "Medium": 1, "Low": 2, "Unrated": 3}
SHEET = "Remediation roadmap"


def build_report(df: pd.DataFrame, completed: set, order: str = "urgency") -> pd.DataFrame:
    """Unresolved items only, ranked overall (not per section).

    order="urgency":  most urgent first, then highest severity   (project description)
    order="severity": highest severity first, then most urgent
    """
    open_df = df[~df["id"].isin(completed)].copy()
    open_df["_sev"] = open_df["severity"].map(SEVERITY_ORDER)
    keys = ["urgency_rank", "_sev", "id"] if order == "urgency" else ["_sev", "urgency_rank", "id"]
    open_df = open_df.sort_values(keys).reset_index(drop=True)
    open_df.insert(0, "rank", range(1, len(open_df) + 1))
    return open_df.drop(columns="_sev")


def to_export(report: pd.DataFrame) -> pd.DataFrame:
    """Flat, client-friendly table for CSV / Excel."""
    return pd.DataFrame(
        {
            "Rank": report["rank"],
            "ID": report["id"],
            "Item": report["title"],
            "Section": report["section"],
            "Severity": report["severity"],
            "Urgency": report["urgency"],
            "Urgency (as written)": report["urgency_raw"],
            "Audit question": report["question"],
            "Action items": report["actions"].map(
                lambda a: "\n".join(f"{i}. {x}" for i, x in enumerate(a, 1))
            ),
            "Standard & control": report["standard"],
            "Justification": report["justification"],
            "References": report["links"].map(lambda links: "\n".join(links)),
        }
    )


def to_csv_bytes(export: pd.DataFrame) -> bytes:
    return export.to_csv(index=False).encode("utf-8-sig")  # utf-8-sig so Excel reads it correctly


def to_xlsx_bytes(export: pd.DataFrame) -> bytes:
    widths = {"A": 7, "B": 6, "C": 34, "D": 28, "E": 11, "F": 14, "G": 28,
              "H": 50, "I": 80, "J": 50, "K": 60, "L": 50}
    buf = BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        export.to_excel(writer, index=False, sheet_name=SHEET)
        ws = writer.sheets[SHEET]
        for col, width in widths.items():
            ws.column_dimensions[col].width = width
        for row in ws.iter_rows():
            for cell in row:
                cell.alignment = Alignment(wrap_text=True, vertical="top")
        for cell in ws[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="1F3A5F")
        ws.freeze_panes = "A2"
    return buf.getvalue()
