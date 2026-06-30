class LiteratureKbError(Exception):
    """Base exception for application-level errors."""


class ConfigurationError(LiteratureKbError):
    """Raised when required configuration is missing or invalid."""
