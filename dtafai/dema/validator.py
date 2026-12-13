"""DEMA header, value, relationship grammar, and cross-record validation."""
from __future__ import annotations

import math
import re
from collections import Counter
from typing import Any

from .schema import DEMADataset, Issue


def normalize_header(value: Any) -> str:
    return re.sub(r"[\s_\-]+", "", str(value or "").strip().casefold())


HEADERS = {
    "instanceid": "instance_id", "dataelementid": "data_element_id",
    "dataelement": "data_element", "datavesselname": "data_vessel",
    "datavessel": "data_vessel", "functionalarea": "functional_area",
    "subfunctionalarea": "subfunctional_area", "functionalactivity": "functional_activity",
    "linkedtoinstanceid": "links", "linktoinstanceid": "links",
    "dataformat": "data_format", "placewheredataresides": "storage_location",
    "storagelocation": "storage_location", "manualhandling": "manual_handling",
    "manualtransferinvolved": "manual_handling",
    "iterativecriteria": "iterative_criteria", "newdataelement": "new_data_element",
}
REQUIRED = frozenset({"instance_id", "data_element", "functional_activity", "links"})
MAX_LINK_NESTING = 100


def text_value(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and math.isfinite(value) and value.is_integer() and abs(value) < 1e15:
        return str(int(value))
    return str(value).strip()


def normalize_handling(value: Any) -> str:
    key = text_value(value).casefold()
    if key in {"yes", "y", "true", "1", "manual"}:
        return "Manual"
    if key in {"no", "n", "false", "0", "digital", "automatic", "automated"}:
        return "Digital"
    if key in {"hybrid", "mixed"}:
        return "Hybrid"
    return "Unknown"


def parse_links(value: Any) -> tuple[tuple[str, ...], Any]:
    """Parse references without evaluating logic. Commas remain LIST, not AND.

    AND has precedence over OR; parentheses retain grouping. IDs are opaque
    strings. Numeric Excel cells beyond 15 digits cannot be recovered safely.
    """
    if isinstance(value, bool):
        raise ValueError("Boolean is not an instance reference")
    if isinstance(value, (int, float)) and (not math.isfinite(value) or abs(value) >= 1e15):
        raise ValueError("Numeric link exceeds Excel's reliable 15-digit precision; restore the IDs as text")
    text = text_value(value)
    if text.casefold() in {"", "n/a", "na", "none", "null", "-"}:
        return (), None
    tokens = re.findall(r"\(|\)|,|[^\s(),]+", text)
    depth = 0
    for token in tokens:
        if token == "(":
            depth += 1
            if depth > MAX_LINK_NESTING:
                raise ValueError(f"Link nesting exceeds {MAX_LINK_NESTING} levels; simplify the expression")
        elif token == ")":
            depth -= 1
    position = 0
    ids: list[str] = []

    def peek() -> str:
        return tokens[position].upper() if position < len(tokens) else ""

    def atom() -> Any:
        nonlocal position
        token = peek()
        if token == "(":
            position += 1
            result = expression(0)
            if peek() != ")":
                raise ValueError("Unbalanced parentheses")
            position += 1
            return result
        if not token or token in {"AND", "OR", ",", ")"}:
            raise ValueError("Expected an instance ID")
        raw = tokens[position]
        if not re.fullmatch(r"[\w][\w.:-]*", raw) or re.fullmatch(r"\d+(?:\.\d+)?[eE][+-]?\d+", raw):
            raise ValueError(f"Invalid or scientific-notation instance reference {raw!r}")
        position += 1
        ids.append(raw)
        return {"id": raw}

    precedence = {",": 1, "OR": 2, "AND": 3}

    def expression(minimum: int) -> Any:
        nonlocal position
        left = atom()
        # A flat sequence of the same associative operator avoids a deeply
        # nested JSON tree for long predecessor lists. Parenthesized subtrees
        # remain explicit; no AND/OR combination is reduced or evaluated.
        sequence_operator = None
        while peek() in precedence and precedence[peek()] >= minimum:
            op = peek()
            position += 1
            right = expression(precedence[op] + 1)
            if sequence_operator == op:
                left["operands"].append(right)
            else:
                left = {"operator": "LIST" if op == "," else op, "operands": [left, right]}
                sequence_operator = op
        return left

    logic = expression(0)
    if position != len(tokens):
        raise ValueError(f"Missing operator or unexpected token {tokens[position]!r}")
    return tuple(dict.fromkeys(ids)), logic


def validate_dataset(dataset: DEMADataset) -> None:
    counts = Counter(r.instance_id for r in dataset.records if r.instance_id)
    for record in dataset.records:
        def add(code: str, message: str, severity: str = "warning") -> None:
            dataset.issues.append(Issue(code, message, record.sheet, record.row, severity))
        if not record.instance_id:
            add("missing_instance_id", "Instance ID is empty; row retained", "error")
        elif counts[record.instance_id] > 1:
            add("duplicate_instance_id", f"Instance ID {record.instance_id!r} appears {counts[record.instance_id]} times", "error")
        if not record.functional_activity:
            add("empty_activity", "Functional Activity is empty; row retained")
        if not record.data_element:
            add("empty_data_element", "Data Element is empty; row retained")
        for reference in record.linked_instance_ids:
            if reference not in counts:
                add("dangling_reference", f"Linked ID {reference!r} does not exist; raw link={record.raw_link_expression!r}. Check for Excel numeric coercion; no correction inferred.")
            if reference == record.instance_id:
                add("self_reference", "Instance links to itself; verify iterative criteria")
        if record.manual_handling == "Unknown":
            add("unknown_handling", f"Manual Handling {record.raw_manual_handling!r} is unknown")
    if not dataset.records:
        dataset.issues.append(Issue("empty_dataset", "No data-element rows found", severity="error"))
