"""Loads and cleans the team's checklist CSV so the app gets consistent data.

Each teammate formatted their rows differently (bullets, numbering, severity
wording, links), so everything is normalised here and nowhere else.
"""
import re
from pathlib import Path

import pandas as pd

DATA_PATH = Path(__file__).parent / "data" / "Checklist_Items.csv"

# Cosmetic: nicer display names for sections. Edit freely.
SECTION_NAMES = {
    "Asset/Vulnerability": "Asset & Vulnerability Management",
    "Data Protection": "Data Protection & Encryption",
}

# The five urgency values used in the CSV, most urgent first. Ranking uses this
# order; the app shows each item's own value, not a bucket.
URGENCY_ORDER = ["Immediate", "1-2 Weeks", "2-4 Weeks", "1-3 Months", "3-6 Months"]
UNKNOWN_URGENCY_RANK = 99   # anything else sorts last and shows up in the Data check tab


def normalize_severity(text: str) -> str:
    """Highest level mentioned wins ('Medium to High' -> High)."""
    t = str(text).lower()
    for level in ("high", "medium", "low"):
        if level in t:
            return level.title()
    return "Unrated"


def normalize_urgency(text: str) -> str:
    """Matches a cell to one of URGENCY_ORDER, ignoring case, spaces and en dashes.

    Returns the cleaned text unchanged if it is not one of the five values.
    """
    t = re.sub(r"\s+", " ", str(text).replace("–", "-")).strip()
    t = re.sub(r"\s*-\s*", "-", t)
    for value in URGENCY_ORDER:
        if t.lower() == value.lower():
            return value
    return t


def urgency_rank(value: str) -> int:
    """1 = most urgent. Expects the output of normalize_urgency."""
    if value in URGENCY_ORDER:
        return URGENCY_ORDER.index(value) + 1
    return UNKNOWN_URGENCY_RANK


MARKER = re.compile(r"^\s*(?:[•○\-\*–]|\d{1,2}[\.\)](?=\s*(?:[A-Z][a-z]|\s)))\s*")


def split_actions(text: str) -> list[str]:
    """Turns action-item text into a clean list of steps.

    Two layouts appear in the CSV:
    - Bulleted or numbered ("•", "-", "1."): a step starts at a marker or at
      "Enhancement:"; unmarked lines are wrapped text joined to the step above.
    - Plain: one step per line. "Enhancement:" lines are steps too, so they
      don't switch the cell into the bulleted layout.
    A single paragraph with no line breaks is split into sentences.
    """
    t = str(text).replace("\r\n", "\n").replace("\r", "\n")
    t = re.sub(r"(?<=[.)])[ \t]+(?=Enhancement:)", "\n", t)          # "...retired.  Enhancement:"
    t = re.sub(r"(?<=\s)(?=\d{1,2}\.\s?[A-Z][a-z])", "\n", t)        # inline "2.Confirm"
    lines = t.split("\n")

    has_markers = any(MARKER.match(l) for l in lines)
    if not has_markers:
        non_empty = [l.strip() for l in lines if l.strip()]
        if len(non_empty) > 1:            # one step per line
            return non_empty
        parts = re.split(r"(?<=[a-z\)]\.)\s+(?=[A-Z][a-z]+\s)", non_empty[0])
        return [p.strip() for p in parts if p.strip()]   # one paragraph: one step per sentence

    items: list[str] = []
    for line in lines:
        s = line.strip()
        if not s:
            continue
        if MARKER.match(line) or s.startswith("Enhancement:"):
            items.append(MARKER.sub("", line).strip())
        elif items:
            items[-1] += " " + s
        else:
            items.append(s)
    return items


def extract_links(text) -> list[str]:
    if not isinstance(text, str):
        return []
    urls = re.findall(r"https?://[^\s,;\)\]]+", text)
    seen, clean = set(), []
    for u in urls:
        u = u.rstrip(".")
        if u not in seen:
            seen.add(u)
            clean.append(u)
    return clean


def clean_standard(text: str) -> str:
    t = str(text).replace("\r\n", "\n").replace("\r", "\n").strip()
    t = re.sub(r"^Standard & Control:\s*", "", t)
    return t.replace("○", "•")


def load_checklist() -> pd.DataFrame:
    raw = pd.read_csv(DATA_PATH, encoding="utf-8-sig")
    raw = raw.rename(columns={"#": "ID", "0": "ID"})   # "0" was a leftover pandas index header

    df = pd.DataFrame()
    df["id"] = raw["ID"].astype(int)
    df["title"] = raw["Title"].str.strip()
    section = raw["Section"].str.strip()
    df["section"] = section.replace(SECTION_NAMES)
    df["standard"] = raw["Standard & Control"].map(clean_standard)
    df["question"] = raw["Audit Question"].str.strip()
    df["actions"] = raw["Associated Action Items"].map(split_actions)
    df["severity_raw"] = raw["Risk / Severity"].str.strip()
    df["severity"] = raw["Risk / Severity"].map(normalize_severity)
    df["urgency_raw"] = raw["Urgency"].str.strip()
    df["urgency"] = raw["Urgency"].map(normalize_urgency)
    df["urgency_rank"] = df["urgency"].map(urgency_rank)
    df["justification"] = raw["Justification"].str.strip()
    df["links"] = raw["Links"].map(extract_links)
    return df


if __name__ == "__main__":
    d = load_checklist()
    print(d[["id", "title", "severity", "urgency", "urgency_rank"]].to_string())