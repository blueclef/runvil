"""M01 Ingestion unit & boundary tests."""
from __future__ import annotations

import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from pydantic import ValidationError

from backend.app.modules.ingestion import (
    detect_duplicate,
    ingest_fixture,
    ingest_text,
    ingest_url,
    validate_safe_url,
)


class TestM01Ingestion(unittest.TestCase):
    def test_manual_text_and_hash_reproducibility(self) -> None:
        a1 = ingest_text("Sample news text.", title="Test")
        a2 = ingest_text("Sample news text.", title="Test 2")
        self.assertEqual(a1.content_hash, a2.content_hash)
        self.assertEqual(a1.provenance["acquisition_mode"], "MANUAL_TEXT")

    def test_empty_text_rejected(self) -> None:
        with self.assertRaises(ValidationError):
            ingest_text("")

    def test_ssrf_blocks_private_and_non_http(self) -> None:
        blocked = [
            "http://127.0.0.1:8000/admin",
            "http://localhost:11434/api/tags",
            "http://169.254.169.254/latest/meta-data/",
            "http://10.0.0.1/internal",
            "file:///etc/passwd",
            "ftp://example.com/file",
        ]
        for u in blocked:
            with self.assertRaises(ValueError) as ctx:
                validate_safe_url(u)
            self.assertIn("SSRF_BLOCKED", str(ctx.exception))

    def test_url_ingest_with_injected_fetcher_and_failure_preservation(self) -> None:
        def ok_fetcher(url: str):
            return "Live fetched body.", "https://example.com/final", {"status_code": 200}

        art, status = ingest_url("https://example.com/start", fetcher=ok_fetcher)
        self.assertIsNotNone(art)
        assert art is not None
        self.assertEqual(art.final_url, "https://example.com/final")
        self.assertEqual(art.provenance["acquisition_mode"], "LIVE_HTTP")
        self.assertEqual(status["retrieval_status"], "OK")

        def timeout_fetcher(url: str):
            raise TimeoutError("connection timed out")

        art_fail, fail_status = ingest_url("https://example.com/slow", fetcher=timeout_fetcher)
        self.assertIsNone(art_fail)
        self.assertEqual(fail_status["retrieval_status"], "FETCH_FAILED")
        self.assertIn("TimeoutError", fail_status["error"])

    def test_duplicate_detection_across_urls(self) -> None:
        a1 = ingest_text("Identical article body.", requested_url="https://a.example.com/1")
        a2 = ingest_text("Identical article body.", requested_url="https://b.example.com/2")
        existing = {a1.content_hash: a1.id}
        self.assertEqual(detect_duplicate(a2, existing), a1.id)

    def test_fixture_ingestion_distinguishable_from_live(self) -> None:
        fx = ROOT / "fixtures" / "articles" / "ai_restraint_fixture.json"
        art = ingest_fixture(fx)
        self.assertEqual(art.id, "FIX-AI-RESTRAINT-001")
        self.assertEqual(art.provenance["acquisition_mode"], "FIXTURE")


if __name__ == "__main__":
    unittest.main(verbosity=2)
