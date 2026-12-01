"""The errors a step raises, which tell the orchestrator what to do next (docs/04 §6.1)."""


class StepError(Exception):
    """Base of every error a step raises on purpose."""


class RetryableError(StepError):
    """A failure that may pass if the step runs again later: timeout, network, 5xx, 429.

    Attributes:
        retry_after_s: Seconds the provider asked to wait, or `None` if it did not say.
    """

    def __init__(self, message: str, retry_after_s: float | None = None) -> None:
        """Keep the message and the provider's waiting time.

        Args:
            message: What failed, for the logs.
            retry_after_s: Seconds the provider asked to wait, or `None`.
        """
        super().__init__(message)
        self.retry_after_s = retry_after_s


class PermanentError(StepError):
    """A failure that running again would repeat: bad input, invalid JSON after the repair."""


class NeedsConfirmation(StepError):
    """The step finished, but the operator has to confirm before the job goes on."""


class BudgetExceeded(StepError):
    """Running the step would pass the job's cost cap."""
