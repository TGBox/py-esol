"""Value object holding the complete result of a validation run."""

from typing import List

from py_esol.core.error import ValidationError


class ValidationResult:
    """Container for all findings collected during an ESOL validation run."""

    def __init__(self) -> None:
        self._findings: List[ValidationError] = []

    def add_error(self, error: ValidationError) -> None:
        """Append a single validation finding."""
        self._findings.append(error)

    def add_errors(self, errors: List[ValidationError]) -> None:
        """Extend the findings list with multiple entries."""
        self._findings.extend(errors)

    def is_valid(self) -> bool:
        """Return True if there are no error-severity findings."""
        return not any(finding.is_error() for finding in self._findings)

    def get_errors(self) -> List[ValidationError]:
        """Return all error-severity findings."""
        return [e for e in self._findings if e.is_error()]

    def get_warnings(self) -> List[ValidationError]:
        """Return all warning-severity findings."""
        return [e for e in self._findings if e.is_warning()]

    def get_by_level(self, level: int) -> List[ValidationError]:
        """Return all findings belonging to the given check *level* (1-4)."""
        return [e for e in self._findings if e.level == level]

    def get_all(self) -> List[ValidationError]:
        """Return all findings (errors and warnings)."""
        return self._findings

    def error_count(self) -> int:
        """Return the number of error-severity findings."""
        return len(self.get_errors())

    def warning_count(self) -> int:
        """Return the number of warning-severity findings."""
        return len(self.get_warnings())

    def has_level_errors(self, level: int) -> bool:
        """Return True if *level* contains at least one error-severity finding."""
        return any(
            finding.level == level and finding.is_error()
            for finding in self._findings
        )

    def without_warnings(self) -> "ValidationResult":
        """Return a new ValidationResult containing only error-severity findings."""
        filtered = ValidationResult()
        filtered._findings = [f for f in self._findings if f.is_error()]
        return filtered
