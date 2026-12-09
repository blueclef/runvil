"""M01 — Article Ingestion and Provenance module."""
from .service import (
    ADAPTER_VERSION,
    detect_duplicate,
    ingest_fixture,
    ingest_text,
    ingest_url,
    validate_safe_url,
)

__all__ = [
    "ADAPTER_VERSION",
    "detect_duplicate",
    "ingest_fixture",
    "ingest_text",
    "ingest_url",
    "validate_safe_url",
]
