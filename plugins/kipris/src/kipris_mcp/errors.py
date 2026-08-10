"""Exceptions that are safe to surface after secret redaction."""


class KiprisError(Exception):
    """Base KIPRIS MCP error."""


class ConfigurationError(KiprisError):
    """Invalid or missing local configuration."""


class ValidationError(KiprisError):
    """Invalid tool input or unsafe remote data."""


class ApiError(KiprisError):
    """KIPRIS API returned an error or unusable response."""


class DownloadError(KiprisError):
    """A KIPRIS document or drawing could not be downloaded safely."""
