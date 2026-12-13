"""Source records and diagnostics; no capability or maturity judgements."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(frozen=True)
class Issue:
    code: str
    message: str
    sheet: str = ""
    row: int | None = None
    severity: str = "warning"

    def __str__(self) -> str:
        return f"{self.severity.upper()} {self.sheet}:{self.row or '-'} [{self.code}] {self.message}"


@dataclass(frozen=True)
class DEMARecord:
    instance_id: str
    data_element: str
    functional_activity: str
    data_element_id: str = ""
    data_vessel: str = ""
    functional_area: str = ""
    subfunctional_area: str = ""
    linked_instance_ids: tuple[str, ...] = ()
    raw_link_expression: Any = None
    resolved_link_expression: str = ""
    link_logic: Any = None
    data_format: str = ""
    storage_location: str = ""
    manual_handling: str = "Unknown"
    raw_manual_handling: Any = None
    actors: tuple[str, ...] = ()
    iterative_criteria: str = ""
    new_data_element: str = ""
    sheet: str = ""
    row: int = 0
    raw_source_row: dict[str, Any] = field(default_factory=dict)

    @property
    def reference(self) -> str:
        return f"{self.sheet}!row {self.row} (Instance {self.instance_id or 'missing'})"


@dataclass
class DEMADataset:
    source_file: str
    sha256: str
    records: list[DEMARecord] = field(default_factory=list)
    issues: list[Issue] = field(default_factory=list)
    sheets: list[str] = field(default_factory=list)

    @property
    def valid(self) -> bool:
        return not any(i.severity == "error" for i in self.issues)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class DEMAImportError(ValueError):
    def __init__(self, message: str, dataset: DEMADataset | None = None):
        self.dataset = dataset
        super().__init__(message)
