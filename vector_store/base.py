"""
Abstract vector store interface.
All implementations (Chroma, Qdrant, pgvector) must implement this.
"""

from abc import ABC, abstractmethod
from typing import List, Dict, Any, Optional


class BaseVectorStore(ABC):

    @abstractmethod
    def index_manifest(self, manifest: dict) -> dict:
        """
        Index all tables, columns, and metrics from a manifest.
        Returns a summary of what was indexed.
        """

    @abstractmethod
    def search_tables(self, query: str, top_k: int = 5) -> List[Dict[str, Any]]:
        """
        Semantic search over table descriptions.
        Returns ranked list of: {table_name, score, business_purpose, typical_questions, ...}
        """

    @abstractmethod
    def search_columns(self, query: str, top_k: int = 10) -> List[Dict[str, Any]]:
        """
        Semantic search over column descriptions.
        Returns ranked list of: {table_name, col_name, score, description, ...}
        """

    @abstractmethod
    def search_metrics(self, query: str, top_k: int = 5) -> List[Dict[str, Any]]:
        """
        Semantic search over metric definitions.
        Returns ranked list of: {table_name, metric_name, formula, score, ...}
        """

    @abstractmethod
    def get_table_context(self, table_name: str) -> Optional[Dict[str, Any]]:
        """
        Retrieve full indexed context for a specific table by name.
        Used by SQL generation to fetch metadata after table discovery.
        """

    @abstractmethod
    def list_tables(self) -> List[str]:
        """Return all indexed table names."""

    @abstractmethod
    def clear(self) -> None:
        """Delete all indexed data. Use before re-indexing."""
