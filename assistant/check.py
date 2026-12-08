"""Every number in the answer must appear in the facts the model was given.

The model is told to copy numbers, not to compute them. A number that is not
in the facts (or in the question) is either a calculation or an invention,
and the answer is not shown as it is.
"""

from __future__ import annotations

import re

# Integers and decimals with a dot or a comma, with an optional sign or percent.
_NUMBER = re.compile(r"(?<![\w.,])[-+−]?\d+(?:[.,]\d+)*%?")


def numbers_in(text: str) -> list[str]:
    return _NUMBER.findall(text)


def unsupported_numbers(answer: str, *allowed_texts: str) -> list[str]:
    """Numbers in `answer` that appear in none of `allowed_texts`, in order of appearance.

    A sign written in the answer must match the facts (+0.40 is not -0.40);
    a number written without a sign may stand for either ("negative, at 0.40")."""
    signed, unsigned = set(), set()
    for text in allowed_texts:
        for token in numbers_in(text):
            values = _values(token)
            signed |= values
            unsigned |= {abs(value) for value in values}

    unsupported = []
    for token in numbers_in(answer):
        values = _values(token)
        has_sign = token[0] in "+-−"
        supported = values & signed if has_sign else {abs(v) for v in values} & unsigned
        if not supported and token not in unsupported:
            unsupported.append(token)
    return unsupported


def _values(token: str) -> set[float]:
    """The values a written number can mean: "0,52" is 0.52 in Italian, "3,500" may be 3500.
    A leading minus makes them negative."""
    negative = token[0] in "-−"
    text = token.strip("+-−%")
    candidates = set()
    if "," in text and "." in text:
        candidates.add(text.replace(",", ""))  # 1,234.5
        candidates.add(text.replace(".", "").replace(",", "."))  # 1.234,5
    elif "," in text:
        candidates.add(text.replace(",", "."))  # 0,52
        candidates.add(text.replace(",", ""))  # 3,500
    elif text.count(".") > 1:
        candidates.add(text.replace(".", ""))  # 1.234.567
    else:
        candidates.add(text)
        if re.fullmatch(r"\d{1,3}\.\d{3}", text):
            candidates.add(text.replace(".", ""))  # 3.500 written the Italian way

    values = set()
    for candidate in candidates:
        try:
            value = round(float(candidate), 4)
        except ValueError:
            continue
        values.add(-value if negative else value)
    return values
