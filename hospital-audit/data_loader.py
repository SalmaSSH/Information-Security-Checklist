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

URGENCY_LABELS = {
    1: "Immediate",
    2: "1–4 weeks",
    3: "1–3 months",
    4: "3–6 months",
}


def normalize_severity(text: str) -> str:
    """Highest level mentioned wins ('Medium to High' -> High)."""
    t = str(text).lower()
    for level in ("high", "medium", "low"):
        if level in t:
            return level.title()
    return "Unrated"


def urgency_rank(text: str) -> int:
    """Shortest timeline mentioned wins (1 = most urgent)."""
    t = str(text).lower()
    if "immediate" in t:
        return 1
    if "week" in t:
        return 2
    numbers = [int(n) for n in re.findall(r"\d+", t)]
    if "month" in t and numbers and numbers[0] >= 3:
        return 4
    return 3


MARKER = re.compile(r"^\s*(?:[•○\-\*–]|\d{1,2}[\.\)](?=\s*(?:[A-Z][a-z]|\s)))\s*")


def split_actions(text: str) -> list[str]:
    """Turns messy action-item text into a clean list of steps.

    A new step starts only at a bullet, a number ("1." / "2)") or "Enhancement:".
    Lines without one are wrapped text and get joined to the previous step.
    """
    t = str(text).replace("\r\n", "\n").replace("\r", "\n")
    t = re.sub(r"[ \t]{2,}(?=Enhancement:)", "\n", t)                # inline "Enhancement:"
    t = re.sub(r"(?<=\s)(?=\d{1,2}\.\s?[A-Z][a-z])", "\n", t)        # inline "2.Confirm"
    lines = t.split("\n")

    has_markers = any(MARKER.match(l) or l.strip().startswith("Enhancement:") for l in lines)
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
    raw = raw.rename(columns={"0": "ID"})          # leftover pandas index column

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
    df["urgency_rank"] = raw["Urgency"].map(urgency_rank)
    df["urgency"] = df["urgency_rank"].map(URGENCY_LABELS)
    df["justification"] = raw["Justification"].str.strip()
    df["links"] = raw["Links"].map(extract_links)
    return df


if __name__ == "__main__":
    d = load_checklist()
    print(d[["id", "title", "severity", "urgency"]].to_string())