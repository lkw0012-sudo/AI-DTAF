"""Read external DEMA files locally; retain raw rows and never execute formulas."""
from __future__ import annotations

import csv
import hashlib
import re
from pathlib import Path
from typing import Any, Callable
from zipfile import BadZipFile

from .schema import DEMADataset, DEMARecord, DEMAImportError, Issue
from .validator import HEADERS, REQUIRED, normalize_header, normalize_handling, parse_links, text_value, validate_dataset


def _read_sheet(dataset: DEMADataset, name: str, rows: list[list[Any]],
                resolve: Callable[[str, int | None, int], Any] | None = None) -> None:
    dataset.sheets.append(name)
    nonempty = [(i, r) for i, r in enumerate(rows) if any(v is not None and v != "" for v in r)]
    if not nonempty:
        dataset.issues.append(Issue("empty_sheet", "Worksheet is completely empty", name))
        return
    header_idx, headers = next(((i, r) for i, r in nonempty[:20] if "instanceid" in [normalize_header(v) for v in r]), nonempty[0])
    fields: dict[int, str] = {}
    seen: set[str] = set()
    for col, value in enumerate(headers):
        key = normalize_header(value)
        if not key:
            continue  # Excel often contains formatting-only trailing columns
        field = HEADERS.get(key, key)
        if re.fullmatch(r"actors?\d*", key):
            field = re.sub(r"^actors", "actor", key)
        if field in seen:
            dataset.issues.append(Issue("duplicate_header", f"Duplicate header {value!r} in column {col + 1}", name, header_idx + 1, "error"))
        seen.add(field)
        fields[col] = field
    missing = REQUIRED - seen
    instance_column = next((col + 1 for col, field in fields.items() if field == "instance_id"), None)
    if missing:
        dataset.issues.append(Issue("missing_columns", f"Missing required columns: {', '.join(sorted(missing))}", name, header_idx + 1, "error"))
    if header_idx:
        dataset.issues.append(Issue("preamble", f"{header_idx} preamble rows precede the detected header", name, 1))
    for idx, values in enumerate(rows[header_idx + 1:], start=header_idx + 2):
        if not any(v is not None and v != "" for v in values):
            continue
        raw = {f"{col + 1}:{text_value(headers[col]) if col < len(headers) else ''}": value for col, value in enumerate(values) if value is not None or col in fields}
        cells = {field: values[col] if col < len(values) else None for col, field in fields.items()}
        if any(v is not None and v != "" and col not in fields for col, v in enumerate(values)):
            dataset.issues.append(Issue("unlabelled_value", "Data exists in a column without a header; preserved in raw_source_row", name, idx))
        link = cells.get("links")
        resolved = link
        refs, logic = (), None
        try:
            if isinstance(link, str) and link.startswith("="):
                if resolve is None:
                    raise ValueError("Formula links require a workbook; export resolved links as text in CSV")
                resolved = resolve(link, instance_column, header_idx + 1)
                dataset.issues.append(Issue("formula_reference", f"Resolved direct cell reference {link!r} to {resolved!r}; original retained", name, idx, "info"))
            refs, logic = parse_links(resolved)
        except ValueError as exc:
            dataset.issues.append(Issue("malformed_link", str(exc) + f"; raw={link!r}; row retained", name, idx))
        instance = cells.get("instance_id")
        if isinstance(instance, (int, float)) and abs(instance) >= 1e15:
            dataset.issues.append(Issue("unsafe_instance_id", "Numeric Instance ID exceeds Excel precision; restore it as text", name, idx, "error"))
        for field, value in cells.items():
            if field != "links" and isinstance(value, str) and value.startswith("="):
                dataset.issues.append(Issue("unsupported_formula", f"Formula in {field} is not evaluated; export its value", name, idx, "error"))
        strings = {field: text_value(cells.get(field)) for field in (
            "data_element_id", "data_element", "data_vessel", "functional_area", "subfunctional_area",
            "functional_activity", "data_format", "storage_location", "iterative_criteria", "new_data_element")}
        actors = tuple(dict.fromkeys(text_value(v) for k, v in cells.items() if re.fullmatch(r"actor\d*", k) and text_value(v)))
        dataset.records.append(DEMARecord(
            instance_id=text_value(instance), **strings, linked_instance_ids=refs,
            raw_link_expression=link, resolved_link_expression=text_value(resolved), link_logic=logic,
            manual_handling=normalize_handling(cells.get("manual_handling")), raw_manual_handling=cells.get("manual_handling"),
            actors=actors, sheet=name, row=idx, raw_source_row=raw,
        ))


def import_dema(path: str | Path, *, sheet: str | None = None, strict: bool = False) -> DEMADataset:
    """Import tabular XLSX/UTF-8 CSV. Structural errors fail; row warnings remain visible.

    All worksheets are inspected unless a sheet is explicitly selected. Linked IDs
    form one dataset-wide namespace. No sheets/invalid rows are silently omitted.
    """
    path = Path(path).expanduser().resolve()
    try:
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError as exc:
        raise DEMAImportError(f"Cannot read DEMA file {path}: {exc}") from exc
    dataset = DEMADataset(str(path), digest)
    try:
        if path.suffix.lower() == ".csv":
            if sheet:
                raise DEMAImportError("--dema-sheet applies only to XLSX")
            with path.open(encoding="utf-8-sig", newline="") as handle:
                _read_sheet(dataset, path.name, list(csv.reader(handle)))
        elif path.suffix.lower() == ".xlsx":
            try:
                from openpyxl import load_workbook
                from openpyxl.utils.cell import column_index_from_string
            except ImportError as exc:
                raise DEMAImportError("XLSX import needs openpyxl. Run: python -m pip install -e .") from exc
            try:
                workbook = load_workbook(path, data_only=False, read_only=False, keep_links=False)
            except (KeyError, ValueError, TypeError, SyntaxError) as exc:
                # Invalid XLSX container metadata/XML is an input error, not a
                # programming error elsewhere in analysis or assessment.
                raise DEMAImportError(f"Cannot parse DEMA workbook {path}: {exc}", dataset) from exc
            try:
                if sheet and sheet not in workbook.sheetnames:
                    raise DEMAImportError(f"Worksheet {sheet!r} not found; available: {', '.join(workbook.sheetnames)}")
                for ws in ([workbook[sheet]] if sheet else workbook.worksheets):
                    if ws.merged_cells.ranges:
                        dataset.issues.append(Issue("merged_cells", "Merged cells are unsupported in a data-element table; unmerge and repeat the values", ws.title, severity="error"))
                    def resolve(formula: str, instance_column: int | None, header_row: int) -> Any:
                        # Only a direct, same-sheet reference to the Instance ID column.
                        match = re.fullmatch(r"=\$?([A-Za-z]+)\$?(\d+)", formula.strip())
                        if not match:
                            raise ValueError("Unsupported link formula; only direct same-sheet Instance ID cell references are resolved")
                        col, row = column_index_from_string(match[1]), int(match[2])
                        if col != instance_column or row <= header_row or row > ws.max_row:
                            raise ValueError("Formula does not reference a data-row Instance ID cell")
                        value = ws.cell(row, col).value
                        if value is None or (isinstance(value, str) and value.startswith("=")):
                            raise ValueError("Formula references an empty or calculated Instance ID")
                        return value
                    _read_sheet(dataset, ws.title, [list(r) for r in ws.iter_rows(values_only=True)], resolve)
            finally:
                workbook.close()
        else:
            raise DEMAImportError(f"Unsupported DEMA format {path.suffix!r}; use .xlsx or UTF-8 .csv")
    except (OSError, BadZipFile, UnicodeError, csv.Error) as exc:
        raise DEMAImportError(f"Cannot parse DEMA file {path}: {exc}", dataset) from exc
    validate_dataset(dataset)
    if not dataset.valid or (strict and any(i.severity == "warning" for i in dataset.issues)):
        raise DEMAImportError("DEMA validation failed:\n" + "\n".join(str(i) for i in dataset.issues if i.severity != "info"), dataset)
    return dataset
