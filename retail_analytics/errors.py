"""Exception types. Messages are written for end users: files are named by file name only and rows by
count or line number, never by local paths. A valid filter combination that matches no records is not an
error but an empty result (``FilteredData.is_empty``)."""

from __future__ import annotations

from dataclasses import dataclass


class RetailAnalyticsError(Exception):
    """Base class for expected, user-explainable errors."""


class DataLoadError(RetailAnalyticsError):
    """The approved dataset could not be used."""


class DatasetNotFoundError(DataLoadError):
    """The dataset or its manifest is missing or is not a regular file."""


class DatasetIntegrityError(DataLoadError):
    """The dataset or its manifest does not match the approved synthetic dataset identity."""


class DatasetParseError(DataLoadError):
    """The dataset is not readable UTF-8 CSV."""


@dataclass(frozen=True)
class ValidationIssue:
    """One failed data-contract check (``code`` names the kind of problem)."""

    code: str
    column: str
    message: str
    count: int = 0
    example_lines: tuple[int, ...] = ()   # 1-based CSV line numbers (header = line 1)

    def __str__(self) -> str:
        where = f" (e.g. CSV lines {', '.join(map(str, self.example_lines))})" if self.example_lines else ""
        return f"[{self.code}] {self.column}: {self.message}{where}"


class SchemaValidationError(DataLoadError):
    """The dataset violates the data contract; ``issues`` lists every failed check."""

    def __init__(self, issues):
        self.issues = tuple(issues)
        lines = "\n".join(f"- {issue}" for issue in self.issues)
        super().__init__(f"The dataset failed {len(self.issues)} validation check(s):\n{lines}")

    @property
    def codes(self) -> frozenset[str]:
        return frozenset(issue.code for issue in self.issues)


class FilterValidationError(RetailAnalyticsError, ValueError):
    """A filter specification is invalid (type, unknown value, reversed or out-of-coverage dates,
    or a child selection outside its parent selection)."""

    def __init__(self, message: str, *, code: str, dimension: str | None = None, values: tuple[str, ...] = ()):
        self.code = code
        self.dimension = dimension
        self.values = values
        super().__init__(message)


class AnalysisConfigError(RetailAnalyticsError, ValueError):
    """An analytical function received an invalid configuration (for example ``n <= 0``)."""


class AnalysisInputError(RetailAnalyticsError, ValueError):
    """Analytical input values violate the data contract."""
