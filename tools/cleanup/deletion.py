"""Simulated deletion. No Azure API is ever called."""

import logging
from dataclasses import dataclass

from tools.cleanup.resources import Classified

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class DeletionResult:
    """Outcome of one simulated deletion."""

    ref: str
    succeeded: bool
    message: str


class SimulatedDeleter:
    """Pretends to delete resources; a locked resource fails, like an Azure resource lock."""

    def delete(self, resource: Classified) -> DeletionResult:
        """Simulate deleting ``resource``."""
        if resource.locked:
            logger.warning("Simulated deletion refused (locked): %s", resource.ref)
            return DeletionResult(resource.ref, False, "refused: resource is locked")
        logger.info("Simulated deletion: %s", resource.ref)
        return DeletionResult(resource.ref, True, "deleted (simulated)")
