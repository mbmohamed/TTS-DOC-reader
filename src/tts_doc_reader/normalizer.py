"""Normalizer: expand numbers, dates, currencies, units, abbreviations and
initialisms into speakable words BEFORE phonemization/TTS.

Examples: "p. 14" -> "page fourteen", "3.5%" -> "three point five percent",
"et al." -> "and others", "Chapter XII" -> "Chapter twelve".
"""
from __future__ import annotations

import re

MONTHS = ["January", "February", "March", "April", "May", "June", "July",
          "August", "September", "October", "November", "December"]
_UNITS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine",
          "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen",
          "seventeen", "eighteen", "nineteen"]
_TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]

ABBREVIATIONS: dict[str, str] = {
    "mr.": "Mister", "mrs.": "Misses", "ms.": "Miss", "dr.": "Doctor",
    "prof.": "Professor", "sr.": "Senior", "jr.": "Junior", "st.": "Saint",
    "vs.": "versus", "etc.": "and so on", "e.g.": "for example", "i.e.": "that is",
    "et al.": "and others", "p.": "page", "pp.": "pages", "fig.": "Figure",
    "figs.": "Figures", "no.": "number", "nos.": "numbers", "vol.": "volume",
    "ed.": "edition", "approx.": "approximately", "dept.": "department",
    "est.": "established", "ca.": "approximately", "cf.": "compare",
    "a.m.": "a m", "p.m.": "p m", "inc.": "Incorporated", "ltd.": "Limited",
    "u.s.a.": "U S A", "u.s.": "U S", "u.k.": "U K",
}
# initialisms spoken letter-by-letter; pronounceable acronyms stay whole
INITIALISMS: dict[str, str] = {
    "USA": "U S A", "US": "U S", "UK": "U K", "EU": "E U", "UN": "U N",
    "API": "A P I", "PDF": "P D F", "OCR": "O C R", "ISBN": "I S B N",
    "DOI": "D O I", "BBC": "B B C", "TV": "T V", "PC": "P C", "AI": "A I",
    "FAQ": "F A Q", "URL": "U R L", "CPU": "C P U", "GPS": "G P S",
}
PRONOUNCED_ACRONYMS = {"NASA", "NATO", "SCUBA", "LASER", "RADAR", "UNESCO", "COVID"}
UNITS_MAP = {
    "km": "kilometers", "cm": "centimeters", "mm": "millimeters", "kg": "kilograms",
    "g": "grams", "mg": "milligrams", "lb": "pounds", "lbs": "pounds", "oz": "ounces",
    "ft": "feet", "yd": "yards", "mi": "miles", "mph": "miles per hour",
    "km/h": "kilometers per hour", "sec": "seconds", "secs": "seconds",
    "min": "minutes", "mins": "minutes", "hr": "hours", "hrs": "hours",
    "kb": "kilobytes", "mb": "megabytes", "gb": "gigabytes", "hz": "hertz",
}
CURRENCIES = {"$": ("dollars", "cents"), "£": ("pounds", "pence"), "€": ("euros", "cents")}


def int_to_words(n: int) -> str:
    if n == 0:
        return "zero"
    if n < 0:
        return "minus " + int_to_words(-n)
    parts = []
    scales = [(1_000_000_000, "billion"), (1_000_000, "million"), (1_000, "thousand")]
    for value, name in scales:
        if n >= value:
            q, n = divmod(n, value)
            parts.append(f"{int_to_words(q)} {name}")
    if n >= 100:
        q, n = divmod(n, 100)
        parts.append(f"{_UNITS[q]} hundred")
    if n >= 20:
        q, n = divmod(n, 10)
        parts.append(_TENS[q] + (f"-{_UNITS[n]}" if n else ""))
    elif n:
        parts.append(_UNITS[n])
    return " ".join(parts)


_ORDINAL_SPECIAL = {"one": "first", "two": "second", "three": "third", "five": "fifth",
                    "eight": "eighth", "nine": "ninth", "twelve": "twelfth"}


def ordinalize(phrase: str) -> str:
    words = phrase.replace("-", " ").split()
    last = words[-1]
    if last in _ORDINAL_SPECIAL:
        words[-1] = _ORDINAL_SPECIAL[last]
    elif last.endswith("y"):
        words[-1] = last[:-1] + "ieth"
    elif last == "hundred":
        words[-1] = "hundredth"
    elif last == "thousand":
        words[-1] = "thousandth"
    elif last == "million":
        words[-1] = "millionth"
    elif last.endswith("ve"):
        words[-1] = last[:-2] + "fth"  # five handled above; twelve handled
    else:
        words[-1] = last + "th"
    return " ".join(words)


def ordinal_to_words(n: int) -> str:
    return ordinalize(int_to_words(n))


def year_to_words(y: int) -> str:
    if 2000 <= y <= 2009:
        return "two thousand" + (f" {int_to_words(y % 100)}" if y % 100 else "")
    if 2010 <= y <= 2099:
        return f"twenty {_UNITS[y % 100] if y % 100 < 20 else int_to_words(y % 100)}"
    if 1900 <= y <= 1999:
        return f"nineteen {int_to_words(y % 100)}" if y % 100 else "nineteen hundred"
    if 1800 <= y <= 1899:
        return f"eighteen {int_to_words(y % 100)}" if y % 100 else "eighteen hundred"
    if 1700 <= y <= 1799:
        return f"seventeen {int_to_words(y % 100)}" if y % 100 else "seventeen hundred"
    return int_to_words(y)


def number_token_to_words(token: str) -> str:
    token = token.replace(",", "")
    neg = token.startswith("-")
    token = token.lstrip("-")
    if "." in token:
        ip, fp = token.split(".", 1)
        digits = " ".join(_UNITS[int(d)] for d in fp if d.isdigit())
        base = f"{int_to_words(int(ip) if ip else 0)} point {digits}"
    else:
        value = int(token)
        # four-digit values in the year range are read as years
        base = year_to_words(value) if 1000 <= value <= 2099 else int_to_words(value)
    return ("minus " + base) if neg else base


def roman_to_int(s: str) -> int | None:
    s = s.upper()
    if not re.fullmatch(r"M{0,4}(CM|CD|D?C{0,3})(XC|XL|L?X{0,3})(IX|IV|V?I{0,3})", s) or not s:
        return None
    vals = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100, "D": 500, "M": 1000}
    total, prev = 0, 0
    for ch in reversed(s):
        v = vals[ch]
        total += v if v >= prev else -v
        prev = max(prev, v)
    return total


def _month_name(name_or_num: str) -> str:
    if name_or_num[0].isdigit():
        n = int(name_or_num)
        return MONTHS[n - 1] if 1 <= n <= 12 else name_or_num
    return name_or_num[:1].upper() + name_or_num[1:].lower()


def normalize_text(text: str, abbreviations: dict | None = None,
                   initialisms: dict | None = None) -> str:
    if not text:
        return text
    abbr = {**ABBREVIATIONS, **(abbreviations or {})}
    init = {**INITIALISMS, **(initialisms or {})}
    s = text
    # a lone Roman numeral is a chapter heading (e.g. "XII" -> "twelve")
    if re.fullmatch(r"[IVXLCDM]{1,7}", s.strip().upper()) and s.strip().isupper():
        val = roman_to_int(s.strip())
        if val is not None and len(s.strip()) >= 1:
            return int_to_words(val)
    s = s.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    s = s.replace("–", "-").replace("—", " — ").replace(" ", " ")
    s = re.sub(r"https?://\S+|www\.\S+", "the following link", s)
    s = re.sub(r"\S+@\S+\.\S+", "an email address", s)

    # dates: ISO / Month D, YYYY / D Month YYYY / M/D/YYYY
    def _iso(m):
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        return f"{_month_name(str(mo))} {ordinal_to_words(d)}, {year_to_words(y)}"
    s = re.sub(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b", _iso, s)

    mon_pat = r"(January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)\.?"
    s = re.sub(rf"\b{mon_pat}\s+(\d{{1,2}})(?:st|nd|rd|th)?,?\s+(\d{{4}})\b",
               lambda m: f"{_month_name(m.group(1))} {ordinal_to_words(int(m.group(2)))}, {year_to_words(int(m.group(3)))}", s, flags=re.I)
    s = re.sub(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?{mon_pat},?\s+(\d{{4}})\b",
               lambda m: f"{_month_name(m.group(2))} {ordinal_to_words(int(m.group(1)))}, {year_to_words(int(m.group(3)))}", s, flags=re.I)
    s = re.sub(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b",
               lambda m: f"{_month_name(m.group(1))} {ordinal_to_words(int(m.group(2)))}, {year_to_words(int(m.group(3)))}"
               if 1 <= int(m.group(1)) <= 12 else m.group(0), s)

    # times
    def _time(m):
        h, mi = int(m.group(1)), int(m.group(2))
        mer = (m.group(3) or "").lower().replace(".", "")
        if mi == 0:
            base = f"{int_to_words(h)} o'clock"
        elif mi < 10:
            base = f"{int_to_words(h)} oh {_UNITS[mi]}"
        else:
            base = f"{int_to_words(h)} {int_to_words(mi)}"
        if mer == "am":
            base += " in the morning" if h < 12 else ""
        elif mer == "pm":
            base += " in the evening" if h >= 17 else " in the afternoon"
        return base
    s = re.sub(r"\b(\d{1,2}):(\d{2})(?::\d{2})?\s*([ap]\.?m\.?)?\b", _time, s, flags=re.I)

    # currency
    def _curr(m):
        sym, tok = m.group(1), m.group(2).replace(",", "")
        major_word, minor_word = CURRENCIES[sym]
        if "." in tok:
            ip, fp = tok.split(".", 1)
            major, cents = int(ip or 0), int((fp + "00")[:2])
        else:
            major, cents = int(tok), 0
        out = int_to_words(major) + f" {major_word if major != 1 else major_word[:-1]}"
        if cents:
            out += f" and {int_to_words(cents)} {minor_word}"
        return out
    s = re.sub(r"([$£€])\s*(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)", _curr, s)
    # percent and degrees
    s = re.sub(r"(-?\d+(?:\.\d+)?)\s*%", lambda m: f"{number_token_to_words(m.group(1))} percent", s)
    s = re.sub(r"(-?\d+(?:\.\d+)?)\s*°\s*([CFcf])",
               lambda m: f"{number_token_to_words(m.group(1))} degrees {'Celsius' if m.group(2).upper() == 'C' else 'Fahrenheit'}", s)
    # fractions (after dates so 1/2/2020 already gone)
    def _frac(m):
        n, d = int(m.group(1)), int(m.group(2))
        if d == 2:
            return "one half" if n == 1 else f"{int_to_words(n)} halves"
        if d == 4:
            return "one quarter" if n == 1 else f"{int_to_words(n)} quarters"
        singular = ordinal_to_words(d)
        return f"{int_to_words(n)} {singular}" if n == 1 else f"{int_to_words(n)} {singular}s"
    s = re.sub(r"\b(\d{1,4})/(\d{1,4})\b",
               lambda m: _frac(m) if int(m.group(2)) not in (0,) and int(m.group(1)) < int(m.group(2)) * 10 else m.group(0), s)
    # ranges between numbers (after fractions/dates)
    s = re.sub(r"\b(\d{4})\s*-\s*(\d{4})\b",
               lambda m: f"{year_to_words(int(m.group(1)))} to {year_to_words(int(m.group(2)))}", s)
    s = re.sub(r"\b(\d+(?:\.\d+)?)\s*-\s*(\d+(?:\.\d+)?)\b",
               lambda m: f"{number_token_to_words(m.group(1))} to {number_token_to_words(m.group(2))}", s)
    # number + unit
    unit_alt = "|".join(sorted(UNITS_MAP, key=len, reverse=True))
    s = re.sub(rf"\b(-?\d+(?:,\d{{3}})*(?:\.\d+)?)\s*({unit_alt})\b\.?",
               lambda m: f"{number_token_to_words(m.group(1))} {UNITS_MAP[m.group(2).lower()]}",
               s, flags=re.I)
    s = re.sub(r"\b(-?\d+(?:\.\d+)?)\s+in\.(?=\s|$)",
               lambda m: f"{number_token_to_words(m.group(1))} inches", s)
    # ordinals, then plain numbers
    s = re.sub(r"\b(\d+)(st|nd|rd|th)\b", lambda m: ordinal_to_words(int(m.group(1))), s, flags=re.I)
    s = re.sub(r"(?<![\w.])-?\d{1,3}(?:,\d{3})+(?:\.\d+)?|-?\d+\.\d+|-?\d+",
               lambda m: number_token_to_words(m.group(0)), s)
    # Roman numerals in context
    def _roman_ctx(m):
        label, roman = m.group(1), m.group(2)
        val = roman_to_int(roman)
        return m.group(0) if val is None else f"{label} {int_to_words(val)}"
    s = re.sub(r"\b(Chapter|Part|Volume|Book|Act|Scene|Page|Figure|Table|Appendix|Section|World War|Canto)\s+([IVXLCDM]{2,})\b",
               _roman_ctx, s, flags=re.I)
    s = re.sub(r"\b([IVXLCDM]{2,})\s+century\b",
               lambda m: f"{ordinal_to_words(roman_to_int(m.group(1)))} century"
               if roman_to_int(m.group(1)) else m.group(0), s, flags=re.I)
    # abbreviations (longest first so "et al." beats "al.")
    for key in sorted(abbr, key=len, reverse=True):
        s = re.sub(rf"(?<![\w]){re.escape(key)}(?=(?:\s|[.,;:!?\"')\]]|$))", abbr[key], s, flags=re.I)
    # initialisms + generic short all-caps tokens
    def _init(m):
        tok = m.group(0)
        if tok in init:
            return init[tok]
        if tok in PRONOUNCED_ACRONYMS or len(tok) > 3:
            return tok
        return " ".join(tok)
    s = re.sub(r"\b[A-Z]{2,6}\b", _init, s)
    s = re.sub(r"\s+", " ", s).strip()
    s = re.sub(r"\s+([.,;:!?])", r"\1", s)
    return s
