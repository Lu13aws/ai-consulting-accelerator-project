"""RACI rules in code: models keep breaking them, however the prompt is worded.

Per activity someone does the work (R) and exactly one role answers for it (A).
"""

import re

_TABLE = re.compile(r"(?:^\|.*\|[ \t]*(?:\n|$))+", re.MULTILINE)
_ROLES = re.compile(r"[RACI](\s*/\s*[RACI])*|[-–—]?")


def _split(line: str) -> list[str]:
    return line.strip().strip("|").split("|")


def _roles(cell: str) -> list[str]:
    return [r for r in re.split(r"\s*/\s*", cell.strip(" *")) if r in tuple("RACI")]


def _find(artifact: str) -> tuple[re.Match, list[list[str]]] | None:
    """The RACI table and its rows as raw cells: [0] header, [1] separator, then the roles."""
    for match in _TABLE.finditer(artifact):
        rows = [_split(line) for line in match[0].splitlines()]
        cells = [c.strip(" *") for row in rows[2:] for c in row[1:]]
        if any(cells) and all(_ROLES.fullmatch(c) for c in cells):
            return match, rows
    return None


def raci_problems(artifact: str) -> list[str] | None:
    """One line per activity that breaks the rules; None if there is no RACI table."""
    found = _find(artifact)
    if not found:
        return None
    header, _, *rows = found[1]
    problems = []
    for i, activity in enumerate(header[1:], start=1):
        roles = [role for row in rows if i < len(row) for role in _roles(row[i])]
        if "R" not in roles or roles.count("A") != 1:
            problems.append(f"{activity.strip(' *')}: {roles.count('R')} R, {roles.count('A')} A")
    return problems


def repair_raci(artifact: str) -> str:
    """Keep the first A per activity (tables list the decision-maker first) and turn further ones
    into R or C. If nobody has an R, the A gets it. A missing A stays: only people can name it."""
    found = _find(artifact)
    if not found or not raci_problems(artifact):
        return artifact
    match, rows = found
    for i in range(1, len(rows[0])):
        column = [row for row in rows[2:] if i < len(row)]
        accountable = [row for row in column if "A" in _roles(row[i])]
        for row in accountable[1:]:
            row[i] = " R " if "R" in _roles(row[i]) else " C "
        if accountable and not any("R" in _roles(row[i]) for row in column):
            accountable[0][i] = " A/R "
    table = "\n".join(f"|{'|'.join(row)}|" for row in rows)
    end = "\n" if match[0].endswith("\n") else ""
    return artifact[: match.start()] + table + end + artifact[match.end() :]
