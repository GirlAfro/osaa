from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass


SUPPORTED_PAN_LENGTHS = tuple(range(13, 20))
DETECTOR_VERSION = "pan-redactor-v4-union"
_GROUP_RUN_PATTERN = re.compile(r"\d+(?:[ -]\d+)*")
_DIGIT_GROUP_PATTERN = re.compile(r"\d+")


@dataclass(frozen=True)
class _DigitGroup:
    value: str
    reference: int | None = None
    start: int | None = None
    end: int | None = None


@dataclass(frozen=True)
class _Window:
    start: int
    end: int


@dataclass(frozen=True)
class _WindowScan:
    valid: tuple[_Window, ...]
    failed_count: int
    candidate_count: int


def _luhn_check(value: str) -> bool:
    digits = [int(ch) for ch in value if ch.isdigit()]
    if not digits:
        return False

    total = 0
    should_double = False
    for digit in reversed(digits):
        current = digit * 2 if should_double else digit
        total += current - 9 if current > 9 else current
        should_double = not should_double
    return total % 10 == 0


def _window_digit_count(groups: Sequence[_DigitGroup], start: int, end: int) -> int:
    return sum(len(group.value) for group in groups[start:end])


def _scan_group_run(groups: Sequence[_DigitGroup]) -> _WindowScan:
    candidates: list[tuple[int, int, bool]] = []
    for start in range(len(groups)):
        for end in range(start + 1, len(groups) + 1):
            digit_count = _window_digit_count(groups, start, end)
            if digit_count > 19:
                break
            if digit_count >= 13:
                value = "".join(group.value for group in groups[start:end])
                candidates.append((start, end, _luhn_check(value)))

    selected: list[_Window] = []
    for start, end, valid in sorted(
        (candidate for candidate in candidates if candidate[2]),
        key=lambda candidate: (
            candidate[1] - candidate[0],
            _window_digit_count(groups, candidate[0], candidate[1]),
        ),
        reverse=True,
    ):
        window = _Window(start, end)
        if any(window.start < existing.end and existing.start < window.end for existing in selected):
            continue
        selected.append(window)

    selected.sort(key=lambda window: window.start)

    masked: list[_Window] = []
    for start, end, _ in sorted(
        (candidate for candidate in candidates if candidate[2]),
        key=lambda candidate: (candidate[0], candidate[1]),
    ):
        window = _Window(start, end)
        if masked and window.start < masked[-1].end:
            masked[-1] = _Window(masked[-1].start, max(masked[-1].end, window.end))
        else:
            masked.append(window)

    failed_count = sum(
        not valid
        and not any(
            start < masked_window.end and masked_window.start < end
            for masked_window in masked
        )
        for start, end, valid in candidates
    )
    return _WindowScan(tuple(masked), failed_count, len(selected))


def _text_runs(text: str) -> list[list[_DigitGroup]]:
    groups = [
        _DigitGroup(match.group(), start=match.start(), end=match.end())
        for match in _DIGIT_GROUP_PATTERN.finditer(text)
    ]
    runs: list[list[_DigitGroup]] = []
    current: list[_DigitGroup] = []
    for group in groups:
        if current:
            previous = current[-1]
            if text[previous.end : group.start] not in {" ", "-"}:
                runs.append(current)
                current = []
        current.append(group)
    if current:
        runs.append(current)
    return runs


def _scan_runs(runs: Sequence[Sequence[_DigitGroup]]) -> _WindowScan:
    valid: list[_Window] = []
    failed_count = 0
    candidate_count = 0
    for run in runs:
        scan = _scan_group_run(run)
        valid.extend(scan.valid)
        failed_count += scan.failed_count
        candidate_count += scan.candidate_count
    return _WindowScan(tuple(valid), failed_count, candidate_count)


def scan_pan_candidates_with_diagnostics(text: str) -> tuple[str, int, list[str], int]:
    warnings = [
        "Supported PAN candidate lengths: 13-19 digits.",
        "Common spaces and hyphens are treated as separators; this is a heuristic only and not proof of an active or valid card.",
        "This detection does not establish PCI DSS compliance and should be reviewed in card-number fields with uncertain values.",
    ]
    runs = _text_runs(text)
    selected: list[tuple[int, int]] = []
    failed_count = 0
    candidate_count = 0
    for run in runs:
        scan = _scan_group_run(run)
        failed_count += scan.failed_count
        candidate_count += scan.candidate_count
        for window in scan.valid:
            first = run[window.start]
            last = run[window.end - 1]
            selected.append((first.start or 0, last.end or 0))

    pieces: list[str] = []
    last_end = 0
    for start, end in sorted(selected):
        pieces.append(text[last_end:start])
        pieces.append("[PAN_REDACTED]")
        last_end = end
    pieces.append(text[last_end:])
    sanitised_text = "".join(pieces)

    if not selected:
        warnings.append("No PAN candidates were detected in this input; this heuristic does not guarantee a value is absent.")
    if failed_count:
        warnings.append("One or more 13-19 digit windows failed Luhn validation and require manual review.")
    return sanitised_text, candidate_count, warnings, failed_count


def scan_pan_candidates(text: str) -> tuple[str, int, list[str], bool]:
    sanitised_text, candidate_count, warnings, failed_count = scan_pan_candidates_with_diagnostics(text)
    return sanitised_text, candidate_count, warnings, bool(failed_count)


def sanitize_pan_candidates(text: str) -> tuple[str, int, list[str]]:
    sanitised_text, candidate_count, warnings, _ = scan_pan_candidates_with_diagnostics(text)
    return sanitised_text, candidate_count, warnings


def _same_line(left: dict[str, int | str], right: dict[str, int | str]) -> bool:
    return abs(int(left["y"]) - int(right["y"])) <= max(
        4, min(int(left["height"]), int(right["height"])) // 2
    )


def _ocr_runs(words: Sequence[dict[str, int | str]]) -> list[list[_DigitGroup]]:
    runs: list[list[_DigitGroup]] = []
    current: list[_DigitGroup] = []
    previous_index: int | None = None
    for index, word in enumerate(words):
        value = str(word["text"])
        is_number_word = bool(_GROUP_RUN_PATTERN.fullmatch(value))
        same_line = previous_index is not None and _same_line(words[previous_index], word)
        if current and (not is_number_word or not same_line):
            runs.append(current)
            current = []
        if is_number_word:
            current.extend(
                _DigitGroup(group, reference=index)
                for group in _DIGIT_GROUP_PATTERN.findall(value)
            )
            previous_index = index
        else:
            previous_index = None
    if current:
        runs.append(current)
    return runs


def pan_word_indexes_with_diagnostics(words: Sequence[dict[str, int | str]]) -> tuple[set[int], int]:
    indexes: set[int] = set()
    failed_count = 0
    for run in _ocr_runs(words):
        scan = _scan_group_run(run)
        failed_count += scan.failed_count
        for window in scan.valid:
            indexes.update(
                group.reference
                for group in run[window.start : window.end]
                if group.reference is not None
            )
    return indexes, failed_count


def pan_word_indexes(words: Sequence[dict[str, int | str]]) -> set[int]:
    indexes, _ = pan_word_indexes_with_diagnostics(words)
    return indexes
