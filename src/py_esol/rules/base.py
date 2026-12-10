"""Abstract base class for ESOL validation rules."""

from abc import ABC, abstractmethod
from typing import List

from py_esol.core.context import ValidationContext
from py_esol.core.error import ValidationError


class RuleInterface(ABC):
    """Contract implemented by every validation rule."""

    @abstractmethod
    def validate(self, context: ValidationContext) -> List[ValidationError]:
        """Execute validation against *context* and return findings."""
        pass

    @abstractmethod
    def get_level(self) -> int:
        """Return the Technical Annex 1 check level (1-4) for this rule."""
        pass
