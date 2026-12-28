"""Checks that every number in an AI answer really appears in the query results.

An AI can write a wrong number in a confident sentence. This check is plain
code: it reads the numbers in the text and looks for each one in the data.
"""

import re

NUMBER = re.compile(
    r"(?<![\w.])[-−]?(?:[₹$€£]\s?)?(\d[\d,]*(?:\.\d+)?)\s?"
    r"(%|percent|thousand|million|billion|lakhs?|crores?|cr|bn|k|m|b)?(?![\w])",
    re.I,
)
SCALES = {
    "k": 1e3, "thousand": 1e3, "m": 1e6, "million": 1e6, "b": 1e9, "bn": 1e9,
    "billion": 1e9, "lakh": 1e5, "lakhs": 1e5, "cr": 1e7, "crore": 1e7, "crores": 1e7,
}  # fmt: skip
MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
NOT_FIGURES = [
    re.compile(r"```.*?```|`[^`]*`", re.S),  # code
    re.compile(r"^\s*\d+[.)]\s", re.M),  # list numbers
    re.compile(r"\b100(?:\.0)?\s*[×*x]|[×*x÷/]\s*100\b(?![.,]?\d)"),  # "× 100"
    re.compile(r"\b\d{4}-\d{2}(?:-\d{2})?(?:[ T]\d{2}:\d{2}(?::\d{2})?)?\b"),
    re.compile(rf"\b\d{{1,2}}(?:st|nd|rd|th)?\s+{MONTH}(?:,?\s+\d{{4}})?\b", re.I),
    re.compile(rf"\b{MONTH}\s+\d{{1,2}}(?:st|nd|rd|th)?(?:,?\s+\d{{4}})?\b(?![,.]?\d)", re.I),
    re.compile(r"\b(?:top|first|last|bottom)\s+\d+\b", re.I),
]


def check_numbers(
    text: str, results: list[dict], known_text: str = "", facts: str = ""
) -> dict:
    """Return {"matched": how many were found, "unmatched": [numbers not found]}.

    facts holds sentences that our own code calculated from the results.
    """
    labels = set()
    values = [float(match[1].replace(",", "")) for match in NUMBER.finditer(facts)]

    shares = []  # percentages that follow from two numbers in the same row

    for result in results:
        values.append(float(len(result["rows"])))

        for row in result["rows"][:20]:
            cells = [
                float(cell)
                for cell in row.values()
                if isinstance(cell, (int, float)) and not isinstance(cell, bool) and cell > 0
            ]
            shares += [100 * a / b for a in cells for b in cells if a < b]

        for column in result["columns"]:
            cells = [row.get(column["name"]) for row in result["rows"]]
            numbers = [
                float(cell)
                for cell in cells
                if isinstance(cell, (int, float)) and not isinstance(cell, bool)
            ]
            values += numbers

            if len(numbers) > 1:
                values.append(sum(numbers))

            labels |= {
                str(cell) for cell in cells if isinstance(cell, str) and re.search(r"\d", cell)
            }

    # Numbers in names such as "Model 250" or in the question are not claims
    for label in sorted(labels, key=len, reverse=True):
        text = text.replace(label, " ")

    for pattern in NOT_FIGURES:
        text = pattern.sub(" ", text)

    given = {match[1].replace(",", "") for match in NUMBER.finditer(known_text)}
    matched, unmatched = 0, []

    for match in NUMBER.finditer(text):
        digits, ending = match[1].rstrip(","), (match[2] or "").lower()
        plain = digits.replace(",", "")
        shown = float(plain)

        # Small whole numbers and years are normal words: "both", "in 2026"
        is_plain = "." not in plain and not ending and match[0].strip() == digits
        if is_plain and (shown <= 12 or ("," not in digits and 1900 <= shown <= 2100)):
            continue
        if plain in given:
            continue

        if _is_known(shown, plain, ending, values) or (
            ending in {"%", "percent"} and _is_known(shown, plain, "", shares)
        ):
            matched += 1
        elif match[0].strip() not in unmatched:
            unmatched.append(match[0].strip())

    return {"matched": matched, "unmatched": unmatched}


def _is_known(shown: float, plain: str, ending: str, values: list[float]) -> bool:
    scale = SCALES.get(ending, 1)
    whole, _, decimals = plain.partition(".")
    # Allow for rounding: "2.6 million" may stand for 2,606,036, and "27,000" for
    # 26,980. But "2,606,999" is an exact claim, so it must match exactly.
    zeros = 0 if decimals else len(whole) - len(whole.rstrip("0"))
    allowed = 0.5 * 10 ** (zeros - len(decimals)) * scale * 1.001
    target = shown * scale

    for value in values:
        size = abs(value)
        # With many zeros, "10,000" must still not stand for 6,000
        limit = min(allowed, max(0.01 * size, 0.5 * scale)) if zeros else allowed
        if abs(size - target) <= limit:
            return True
        # A share stored as 0.58 may be written as 58%
        if ending in {"%", "percent"} and size <= 1 and abs(100 * size - target) <= allowed:
            return True

    return False


MONEY = re.compile(r"([₹$€£])\s?(?=[-−]?\d)")
GROUPED = re.compile(r"(?<![\w.,])([₹$€£]?)(\d[\d,]*\d)(\.\d+)?(?![\w,]*\d)")


def tidy_numbers(text: str, units: set[str], question: str = "") -> str:
    """Correct how amounts are written. The values themselves never change.

    AI models sometimes add a currency that the file never mentions, or put
    commas in the wrong place, as in ₹10,70,57,37.
    """
    known = {unit for unit in units if unit and unit != "%"}
    text = MONEY.sub(
        lambda match: match[0].strip() if match[1] in known or match[1] in question else "", text
    )
    indian = "₹" in known

    def regroup(match):
        symbol, digits, decimals = match[1], match[2], match[3] or ""
        if "," not in digits and not symbol:
            return match[0]  # could be a year or a code
        value = int(digits.replace(",", ""))
        return f"{symbol}{group_digits(value, indian and symbol in {'', '₹'})}{decimals}"

    return GROUPED.sub(regroup, text)


def group_digits(value: int, indian: bool) -> str:
    """1234567 -> 12,34,567 in the Indian style, or 1,234,567."""
    if not indian or abs(value) < 100_000:
        return f"{value:,}"

    text, last = str(abs(value))[:-3], str(abs(value))[-3:]
    parts = []
    while text:
        parts.insert(0, text[-2:])
        text = text[:-2]
    return ("-" if value < 0 else "") + ",".join(parts) + "," + last
