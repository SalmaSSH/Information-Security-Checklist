"""Keeps English citations readable inside Arabic text.

In a right-to-left paragraph the browser can reorder mixed runs, so
"الممارسة 9.M.A" may display as "M.A.9". Wrapping each run of Latin text
(codes, standard titles) in Unicode isolate marks (LRI ... PDI) keeps it in
left-to-right order. The marks are invisible and only change the display.
"""
import re

LRI, PDI = "⁦", "⁩"

# A Latin "token": letters/digits with the punctuation used in codes such as
# 9.M.A, ID.AM-01, 27001:2022, 405(d), AC-18(1), SHA-256, WPA2/WPA3.
# A token ends on a letter, digit or ")", so trailing punctuation stays outside.
_TOKEN = (r"[A-Za-z0-9](?:[A-Za-z0-9.:/_&'’+\-]*[A-Za-z0-9])?"
          r"(?:\([A-Za-z0-9.]+\)(?:[A-Za-z0-9.\-]*[A-Za-z0-9])?)*")
# Tokens joined by spaces, commas, dots or dashes form one run
# ("ISO 27001:2022", "A 5.9 – Inventory of ...", "SP 800-53 Rev. 5", "45 CFR § 164.312").
_RUN = re.compile(rf"{_TOKEN}(?:[ ,.–\-§]+{_TOKEN})*")
_LIST_NUMBER = re.compile(r"^(\s*\d{1,2}\.\s+)(.*)$")


def _isolate_line(line: str) -> str:
    # Leave a leading list number ("2. ") outside, so it stays at the start of the line.
    m = _LIST_NUMBER.match(line)
    prefix, rest = (m.group(1), m.group(2)) if m else ("", line)
    return prefix + _RUN.sub(lambda r: f"{LRI}{r.group(0)}{PDI}", rest)


def isolate_latin(text: str) -> str:
    return "\n".join(_isolate_line(line) for line in str(text).split("\n"))
