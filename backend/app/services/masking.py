import re

PAN_CANDIDATE_PATTERN = re.compile(r"(?<!\d)(?P<value>\d(?:[ -]?\d){12,18})(?!\d)")
SUPPORTED_PAN_LENGTHS = (13, 15, 16, 19)
DETECTOR_VERSION = "pan-redactor-v1"


def _luhn_check(value: str) -> bool:
    digits = [int(ch) for ch in value if ch.isdigit()]
    if not digits:
        return False

    total = 0
    should_double = False
    for digit in reversed(digits):
        current = digit
        if should_double:
            current *= 2
            if current > 9:
                current -= 9
        total += current
        should_double = not should_double
    return total % 10 == 0


def sanitize_pan_candidates(text: str) -> tuple[str, int, list[str]]:
    warnings = [
        "Supported PAN candidate lengths: 13, 15, 16 and 19 digits.",
        "Common spaces and hyphens are treated as separators; this is a heuristic only and not proof of an active or valid card.",
        "This detection does not establish PCI DSS compliance and should be reviewed in card-number fields with uncertain values.",
    ]

    candidate_count = 0
    pieces: list[str] = []
    last_index = 0

    for match in PAN_CANDIDATE_PATTERN.finditer(text):
        candidate = match.group("value")
        normalized = re.sub(r"[\s-]", "", candidate)
        if len(normalized) not in SUPPORTED_PAN_LENGTHS:
            continue

        candidate_count += 1
        pieces.append(text[last_index:match.start()])
        pieces.append("[PAN_REDACTED]")
        last_index = match.end()

        if not _luhn_check(normalized):
            warnings.append(
                "Uncertain PAN-like value detected; Luhn validation failed and the value should be flagged for manual review."
            )

    if last_index:
        pieces.append(text[last_index:])
        sanitised_text = "".join(pieces)
    else:
        sanitised_text = text

    if candidate_count == 0:
        warnings.append("No PAN candidates were detected in this input; this heuristic does not guarantee a value is absent.")

    return sanitised_text, candidate_count, warnings
