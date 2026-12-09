"""
Provider-Neutral External Interfaces (Section 18)
=================================================
Core application never depends on a single vendor API format.
Offline/dummy adapters allow full deterministic testing without external API keys.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Dict, List


class LLMProvider(ABC):
    @abstractmethod
    def generate(self, request: Dict[str, Any]) -> Dict[str, Any]:
        raise NotImplementedError


class SearchProvider(ABC):
    @abstractmethod
    def search(self, query: str) -> List[Dict[str, Any]]:
        raise NotImplementedError


class ArticleFetcher(ABC):
    @abstractmethod
    def fetch(self, url: str) -> Dict[str, Any]:
        raise NotImplementedError


class DummySearchProvider(SearchProvider):
    """Deterministic fixture-backed search provider for offline development and tests."""

    def __init__(self, items: List[Dict[str, Any]] | None = None):
        self._items = list(items or [])

    def search(self, query: str) -> List[Dict[str, Any]]:
        if self._items:
            return list(self._items)
        return [
            {
                "url": "https://fixture.example.org/independent-report",
                "domain": "fixture.example.org",
                "excerpt": f"Fixture reference excerpt relevant to: {query[:80]}",
                "wire_origin": "independent_fixture",
            }
        ]
