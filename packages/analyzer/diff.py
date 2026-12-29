"""Bounded unified-diff parser. New-line coordinates refer to the head blob."""
from dataclasses import dataclass
import re


HUNK_HEADER = re.compile(r"^@@ -([0-9]{1,8})(?:,([0-9]{1,8}))? \+([0-9]{1,8})(?:,([0-9]{1,8}))? @@(?:.*)$")
MAX_PATCH_CHARS = 250_000
MAX_CHANGED_LINES = 5_000


class DiffError(ValueError):
    pass


@dataclass(frozen=True)
class Line:
    number: int
    text: str


@dataclass(frozen=True)
class ParsedPatch:
    added: tuple[Line, ...]
    # Context and additions can both be compared against the downloaded head blob.
    new_lines: tuple[Line, ...]
    deleted_count: int
    hunks: int


def parse_patch(patch: str) -> ParsedPatch:
    if not patch or len(patch) > MAX_PATCH_CHARS:
        raise DiffError("missing_or_oversized_patch")
    lines = patch.split("\n")
    if lines[-1] == "":
        lines.pop()
    added, new_lines = [], []
    deleted = hunks = 0
    old_remaining = new_remaining = 0
    old_position = new_position = 0
    last_old_end = last_new_end = 0
    have_previous_line = False

    for raw in lines:
        # GitHub patches can contain CRLF source lines.
        raw = raw.removesuffix("\r")
        match = HUNK_HEADER.fullmatch(raw)
        if match:
            if old_remaining or new_remaining:
                raise DiffError("truncated_hunk")
            old_start, old_count, new_start, new_count = match.groups()
            old_position = int(old_start)
            new_position = int(new_start)
            old_remaining = int(old_count) if old_count is not None else 1
            new_remaining = int(new_count) if new_count is not None else 1
            if ((old_remaining and old_position < 1)
                or (new_remaining and new_position < 1)
                or (hunks and (old_position < last_old_end or new_position < last_new_end))):
                raise DiffError("invalid_hunk_coordinates")
            last_old_end = old_position + old_remaining
            last_new_end = new_position + new_remaining
            if old_remaining + new_remaining > 4 * MAX_CHANGED_LINES:
                raise DiffError("hunk_too_large")
            hunks += 1
            have_previous_line = False
            continue

        if raw == r"\ No newline at end of file":
            if not have_previous_line:
                raise DiffError("invalid_no_newline_marker")
            have_previous_line = False
            continue

        if not hunks or not raw:
            raise DiffError("invalid_patch_line")
        sign, content = raw[0], raw[1:]
        if sign == " ":
            if not old_remaining or not new_remaining:
                raise DiffError("hunk_count_mismatch")
            new_lines.append(Line(new_position, content))
            old_position += 1
            new_position += 1
            old_remaining -= 1
            new_remaining -= 1
        elif sign == "+":
            if not new_remaining:
                raise DiffError("hunk_count_mismatch")
            item = Line(new_position, content)
            added.append(item)
            new_lines.append(item)
            new_position += 1
            new_remaining -= 1
        elif sign == "-":
            if not old_remaining:
                raise DiffError("hunk_count_mismatch")
            deleted += 1
            old_position += 1
            old_remaining -= 1
        else:
            raise DiffError("invalid_patch_line")
        have_previous_line = True
        if len(added) + deleted > MAX_CHANGED_LINES or len(new_lines) > 4 * MAX_CHANGED_LINES:
            raise DiffError("patch_too_large")

    if not hunks or old_remaining or new_remaining:
        raise DiffError("truncated_patch")
    return ParsedPatch(tuple(added), tuple(new_lines), deleted, hunks)


def verify_patch(patch: ParsedPatch, source: str, additions: int, deletions: int) -> set[int]:
    """Do not return coordinates for a partial patch or a mismatched blob."""
    if len(patch.added) != additions or patch.deleted_count != deletions:
        raise DiffError("diff_count_mismatch")
    lines = source.split("\n")
    for item in patch.new_lines:
        if not 1 <= item.number <= len(lines) or lines[item.number - 1] != item.text:
            raise DiffError("source_diff_mismatch")
    return {item.number for item in patch.added}
