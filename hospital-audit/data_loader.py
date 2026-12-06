"""Loads and cleans the team's checklist CSV so the app gets consistent data.

Each teammate formatted their rows differently (bullets, numbering, severity
wording, links), so everything is normalised here and nowhere else.
"""
import re
from pathlib import Path

import pandas as pd

DATA_DIR = Path(__file__).parent / "data"
DATA_PATH = DATA_DIR / "Checklist_Items.csv"        # English: the source of truth for ranking
DATA_PATH_AR = DATA_DIR / "Checklist_Items_AR.csv"  # Arabic: same rows and column order

# Both files have these 10 columns in this order (the Arabic headers are in
# Arabic), so columns are matched by position and rows are joined on "#".
COLUMNS = ["ID", "Title", "Section", "Standard & Control", "Audit Question",
           "Associated Action Items", "Risk / Severity", "Urgency", "Justification", "Links"]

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


AR = "\u0600-\u06FF"                             # Arabic letters
WORD_START = rf"(?:[A-Z][a-z]|[{AR}])"            # start of an English or Arabic word
ENHANCEMENT = r"(?:Enhancement|تحسين):"            # the Arabic file uses "تحسين:"
MARKER = re.compile(rf"^\s*(?:[•○\-\*–]|\d{{1,2}}[\.\)](?=\s*(?:{WORD_START}|\s)))\s*")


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
    t = re.sub(rf"(?<=[.)])[ \t]+(?={ENHANCEMENT})", "\n", t)       # "...retired.  Enhancement:"
    t = re.sub(rf"(?<=\s)(?=\d{{1,2}}\.\s?{WORD_START})", "\n", t)   # inline "2.Confirm"
    lines = t.split("\n")

    has_markers = any(MARKER.match(l) for l in lines)
    if not has_markers:
        non_empty = [l.strip() for l in lines if l.strip()]
        if len(non_empty) > 1:            # one step per line
            return non_empty
        parts = re.split(rf"(?<=[a-z\){AR}]\.)\s+(?=(?:[A-Z][a-z]+|[{AR}]+)\s)", non_empty[0])
        return [p.strip() for p in parts if p.strip()]   # one paragraph: one step per sentence

    items: list[str] = []
    for line in lines:
        s = line.strip()
        if not s:
            continue
        if MARKER.match(line) or re.match(ENHANCEMENT, s):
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


def _read(path: Path) -> pd.DataFrame:
    raw = pd.read_csv(path, encoding="utf-8-sig")
    if len(raw.columns) != len(COLUMNS):
        raise ValueError(f"{path.name}: expected {len(COLUMNS)} columns, found {len(raw.columns)}")
    raw.columns = COLUMNS
    raw["ID"] = raw["ID"].astype(int)
    return raw


def load_checklist(lang: str = "en") -> pd.DataFrame:
    """One row per item.

    severity / urgency / urgency_rank / section_key always come from the English
    file, so ranking and filters work the same in both languages.
    severity_label / urgency_label / section and the text fields are in `lang`.
    """
    raw = _read(DATA_PATH)

    df = pd.DataFrame()
    df["id"] = raw["ID"]
    df["title"] = raw["Title"].str.strip()
    df["section_key"] = raw["Section"].str.strip().replace(SECTION_NAMES)
    df["section"] = df["section_key"]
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
    df["severity_label"] = df["severity"]
    df["urgency_label"] = df["urgency"]

    if lang == "ar":
        ar = _read(DATA_PATH_AR).set_index("ID")
        if sorted(ar.index) != sorted(df["id"]):
            raise ValueError("The Arabic file's # column doesn't match the English file")
        ar = ar.loc[df["id"]].reset_index(drop=True)
        df["title"] = ar["Title"].str.strip()
        df["section"] = ar["Section"].str.strip()
        df["standard"] = ar["Standard & Control"].map(clean_standard)
        df["question"] = ar["Audit Question"].str.strip()
        df["actions"] = ar["Associated Action Items"].map(split_actions)
        df["justification"] = ar["Justification"].str.strip()
        df["links"] = ar["Links"].map(extract_links)
        df["severity_label"] = ar["Risk / Severity"].str.strip()
        df["urgency_label"] = ar["Urgency"].str.strip()
    return df


if __name__ == "__main__":
    d = load_checklist()
    print(d[["id", "title", "severity", "urgency", "urgency_rank"]].to_string())