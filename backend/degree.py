"""
Reads degree requirements out of a job post with plain regexes - no AI.

Two things are read:

1. Degree tiers: years of experience that depend on the degree.
       "PhD with 1+ year, Master's with 2+ years or Bachelor's with 3+ years of experience"
       -> {phd: 1, masters: 2, bachelors: 3}
       "5+ years of experience with a Bachelor's, 3+ years with a Master's, or a PhD"
       -> {bachelors: 5, masters: 3, phd: 0}
   With highest_degree: bachelors only the bachelors line counts (3 years), not the PhD one (1 year).

2. The lowest degree the job accepts.
       "Master's or PhD in Computer Science required"   -> masters   (a bachelors candidate is rejected)
       "Bachelor's degree required, Master's preferred" -> bachelors (preferred / plus / nice to have don't count)
       "Master's degree or equivalent experience"       -> none      (no degree needed)
   A job that names no degree at all needs none.

Like experience.py this is strict on purpose: a mention whose sentence is about the company ("our team of PhDs"),
is only preferred, or says the degree is not required, is skipped. Skipping keeps the job visible.
"""

import re

from experience import CEILING_BEFORE, DASH, DASH_LOOKALIKES, MAX_SANE_YEARS, NUM, UNIT

# Lowest to highest. profile.yaml highest_degree is one of these names.
DEGREE_LEVELS = {"bachelors": 1, "masters": 2, "phd": 3}
LEVEL_NAMES = {1: "bachelors", 2: "masters", 3: "phd"}

# Spelled-out words: any case. "graduate degree" / "advanced degree" mean a master's or higher (US wording).
PHD_WORDS = r"ph\.?\s?d\.?s?|doctorate|doctoral"
MASTERS_WORDS = (
    r"master'?s|masters|master\s+(?:of|in)(?=\s)|post[\s-]?graduat(?:e|ion)|m\.\s?tech|mtech|m\.\s?sc|msc|m\.\s?s\.|m\.\s?e\."
    r"|mca|mba|m\.\s?b\.\s?a\.|(?:graduate|advanced|higher)\s+degree"
)
BACHELORS_WORDS = (
    r"bachelor'?s|bachelors|bachelor\s+(?:of|in|degree)(?=\s|\b)|under[\s-]?graduate|graduat(?:e|ion)|b\.\s?tech|btech|b\.\s?sc|bsc|b\.\s?s\."
    r"|b\.\s?e\.|bca|b\.\s?com|bcom"
)
# Short capital-letter forms ("MS in CS", "BS/MS", "BE or B.Tech", "PG: M.Tech") only count in capitals and only
# when a degree-like word follows, so "MS Excel", "BE PART OF US" and "be able to" are not read as degrees.
ACRONYM_FOLLOWS = r"(?=\s*(?:/|,|\bor\b|\bin\b|\bdegree|\(|:|\+|\band\b|\bwith\b))"
PHD_ACRONYM = r"PHD|DPhil"
MASTERS_ACRONYM = r"MS|ME|PG"
BACHELORS_ACRONYM = r"BS|BE|UG"

DEGREE_PATTERNS = [
    (3, re.compile(rf"(?<![a-z])(?:{PHD_WORDS})(?![a-z])", re.I)),
    (3, re.compile(rf"(?<![A-Za-z])(?:{PHD_ACRONYM})(?![A-Za-z]){ACRONYM_FOLLOWS}")),
    (2, re.compile(rf"(?<![a-z])(?:{MASTERS_WORDS})(?![a-z])", re.I)),
    (2, re.compile(rf"(?<![A-Za-z])(?:{MASTERS_ACRONYM})(?![A-Za-z]){ACRONYM_FOLLOWS}")),
    (1, re.compile(rf"(?<![a-z])(?:{BACHELORS_WORDS})(?![a-z])", re.I)),
    (1, re.compile(rf"(?<![A-Za-z])(?:{BACHELORS_ACRONYM})(?![A-Za-z]){ACRONYM_FOLLOWS}")),
]

# "2+ years", "3 yrs", "1.5 years", "1-3 years" - a number of years in a degree sentence (a range counts as its
# low end: "1-3 years" asks for at least 1).
YEARS = re.compile(rf"{NUM}(?:\s*{DASH}\s*{NUM})?\s*(?:\+|plus)?\s*{UNIT}", re.I)
# "4-year bachelor's degree", "a 2 years master's programme": the length of the degree, not experience.
DEGREE_LENGTH_AFTER = re.compile(
    r"^\W{0,3}(?:[\w'.-]+\s+){0,1}?(?:" + PHD_WORDS + "|" + MASTERS_WORDS + "|" + BACHELORS_WORDS
    + r"|degree|program|programme|course|full[\s-]?time)", re.I
)

# A sentence with one of these does not demand the degree.
NOT_REQUIRED = re.compile(
    r"\b(?:prefer(?:red|ably|ence)?|nice[\s-]to[\s-]have|bonus|desir(?:ed|able)|advantage(?:ous)?|ideally"
    r"|not\s+(?:required|mandatory|necessary|needed|compulsory)|no\s+degree|optional|good\s+to\s+have"
    r"|would\s+be\s+(?:great|good)|a\s+(?:big\s+|strong\s+|huge\s+)?plus|is\s+plus)\b",
    re.I,
)
# "Master's degree or equivalent experience": no degree really needed.
OR_EQUIVALENT = re.compile(
    r"\bor\s+(?:an?\s+)?(?:equivalent|relevant|related|comparable|practical)\b[^.\n]{0,30}\b(?:experience|work)\b"
    r"|\bequivalent\s+(?:practical\s+|work\s+|industry\s+)?experience\b",
    re.I,
)
# Just before the degree word: the sentence is about the company or the team, not the candidate.
# (Not a bare "we" / "our": "We need someone with a Master's", "Our ideal candidate has a PhD" are requirements.)
COMPANY_BEFORE = re.compile(
    r"\b(?:we\s+have|we're\s+a|our\s+(?:team|founders?|company|researchers|scientists|engineers|people)"
    r"|team\s+of|work(?:ing)?\s+with|alongside|collaborat\w*|founded|founders?|led\s+by|mentored\s+by)\b",
    re.I,
)
# Where a sentence or bullet ends: ! ? ; a line break, or ". " before a capital - but not the dots of
# "Ph.D. Preferred", "M.S. Required" or "M.Tech. Preferred" (the word after them still belongs to the degree).
SENTENCE_END = re.compile(r"[!?;\n•]|(?<![A-Za-z]\.[A-Za-z])(?<![Tt]ech)(?<![Ss]c)\.(?=\s+[A-Z])")


def _sentences(text: str) -> list[str]:
    parts = []
    start = 0
    for end in SENTENCE_END.finditer(text):
        parts.append(text[start:end.start()])
        start = end.end()
    parts.append(text[start:])
    result = []
    for part in parts:
        if part.strip():
            result.append(part)
    return result


def _degree_mentions(sentence: str) -> list[tuple[int, int, int]]:
    """Every degree word in the sentence as (start, end, level), in order; overlapping matches count once."""
    found = []
    for level, pattern in DEGREE_PATTERNS:
        for m in pattern.finditer(sentence):
            found.append((m.start(), m.end(), level))
    found.sort(key=lambda item: (item[0], -item[1]))
    mentions = []
    covered_until = -1
    for start, end, level in found:
        if start < covered_until:
            continue
        covered_until = end
        mentions.append((start, end, level))
    return mentions


def _year_mentions(sentence: str) -> list[tuple[int, int, int]]:
    """Every "N years" in the sentence as (start, end, years), except a degree's length ("4-year bachelor's")
    and a ceiling ("up to 3 years")."""
    mentions = []
    for m in YEARS.finditer(sentence):
        years = float(m.group(1))
        if m.group(2) is not None and float(m.group(2)) < years:
            years = float(m.group(2))
        if years > MAX_SANE_YEARS:
            continue
        if DEGREE_LENGTH_AFTER.search(sentence[m.end():m.end() + 30]):
            continue
        if CEILING_BEFORE.search(sentence[max(0, m.start(1) - 20):m.start(1)]):
            continue
        mentions.append((m.start(), m.end(), int(years)))
    return mentions


def _counts(sentence: str, start: int) -> bool:
    """False when the sentence doesn't demand the degree: only preferred, not required, or about the company."""
    if NOT_REQUIRED.search(sentence):
        return False
    lead_in = sentence[max(0, start - 40):start]
    if COMPANY_BEFORE.search(lead_in):
        return False
    return True


def degree_tiers(text: str | None) -> dict[int, int]:
    """Years of experience per degree level, from sentences that tie the two together.
    {} = the job has no such sentence."""
    tiers = {}
    if not text:
        return tiers
    text = DASH_LOOKALIKES.sub("-", text)
    for sentence in _sentences(text):
        degrees = _degree_mentions(sentence)
        years = _year_mentions(sentence)
        if not degrees or not years:
            continue
        if not _counts(sentence, degrees[0][0]):
            continue
        tokens = []
        for start, end, level in degrees:
            tokens.append((start, "degree", level))
        for start, end, value in years:
            tokens.append((start, "years", value))
        tokens.sort()
        for level, value in _pair_tokens(tokens):
            if level not in tiers or value < tiers[level]:
                tiers[level] = value
    return tiers


def _pair_tokens(tokens: list[tuple[int, str, int]]) -> list[tuple[int, int]]:
    """Pair each degree with its years. The sentence's first token decides the wording:
        degree first: "PhD with 1 year, Master's with 2 years"   -> years belong to the degrees before them
        years first:  "5 years with a Bachelor's, 3 with a Master's" -> years belong to the degrees after them
    Degrees next to each other share their years ("MS/PhD with 2 years"). A degree left without years at the end
    of the sentence needs none ("..., or a PhD")."""
    pairs = []
    group = []  # degrees still waiting for their years
    if tokens[0][1] == "degree":
        for _, kind, value in tokens:
            if kind == "degree":
                group.append(value)
            else:
                for level in group:
                    pairs.append((level, value))
                group = []
    else:
        pending_years = None  # a number still waiting for its degree (each number is used once)
        for _, kind, value in tokens:
            if kind == "years":
                pending_years = value
            elif pending_years is not None:
                pairs.append((value, pending_years))
                pending_years = None
            else:
                group.append(value)
    for level in group:
        pairs.append((level, 0))
    return pairs


def lowest_degree_accepted(text: str | None) -> int | None:
    """The lowest degree level the job accepts: 1 bachelors, 2 masters, 3 phd. 0 = "or equivalent experience"
    (no degree needed). None = the job names no degree it demands."""
    if not text:
        return None
    text = DASH_LOOKALIKES.sub("-", text)
    lowest = None
    for sentence in _sentences(text):
        degrees = _degree_mentions(sentence)
        if not degrees:
            continue
        if OR_EQUIVALENT.search(sentence):
            return 0
        for start, end, level in degrees:
            if not _counts(sentence, start):
                continue
            if lowest is None or level < lowest:
                lowest = level
    return lowest


def years_for_degree(text: str | None, highest_degree: str) -> int | None:
    """The minimum years a candidate with highest_degree needs, read from the degree tiers: the lowest number
    among the tiers at or below that degree (a PhD also meets a Master's line). None = no tier for that degree."""
    my_level = DEGREE_LEVELS[highest_degree]
    best = None
    for level, years in degree_tiers(text).items():
        if level > my_level:
            continue
        if best is None or years < best:
            best = years
    return best


def degree_too_high(text: str | None, highest_degree: str) -> str | None:
    """The name of the lowest degree the job accepts when that is above highest_degree ("masters", "phd"),
    else None (the job accepts your degree, or names none)."""
    lowest = lowest_degree_accepted(text)
    if lowest is None or lowest <= DEGREE_LEVELS[highest_degree]:
        return None
    return LEVEL_NAMES[lowest]
