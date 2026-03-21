"""
ChromaDB implementation of BaseVectorStore.
Uses embedded persistent ChromaDB (zero infrastructure).
Vectors stored at: vector_store/chroma_data/
"""

import logging
from pathlib import Path
from typing import List, Dict, Any, Optional

import chromadb
from chromadb.config import Settings

from .base import BaseVectorStore
from .indexer import build_table_document, build_column_documents, build_metric_documents

logger = logging.getLogger(__name__)

# Store chroma data alongside this package
CHROMA_DATA_DIR = Path(__file__).parent / "chroma_data"

COLLECTION_TABLES  = "dbmanifest_tables"
COLLECTION_COLUMNS = "dbmanifest_columns"
COLLECTION_METRICS = "dbmanifest_metrics"


class ChromaVectorStore(BaseVectorStore):

    def __init__(self, persist_dir: Optional[str] = None):
        path = persist_dir or str(CHROMA_DATA_DIR)
        self._client = chromadb.PersistentClient(
            path=path,
            settings=Settings(anonymized_telemetry=False),
        )
        _meta = {"hnsw:space": "cosine"}
        self._tables  = self._client.get_or_create_collection(COLLECTION_TABLES,  metadata=_meta)
        self._columns = self._client.get_or_create_collection(COLLECTION_COLUMNS, metadata=_meta)
        self._metrics = self._client.get_or_create_collection(COLLECTION_METRICS, metadata=_meta)
        logger.debug(f"ChromaVectorStore ready at {path}")

    # ── Indexing ──────────────────────────────────────────────

    def index_manifest(self, manifest: dict) -> dict:
        db_name = manifest.get("db_name", "unknown")
        tables  = manifest.get("tables", [])

        t_docs, c_docs, m_docs = [], [], []

        for table in tables:
            t_docs.append(build_table_document(table, db_name))
            c_docs.extend(build_column_documents(table, db_name))
            m_docs.extend(build_metric_documents(table, db_name))

        self._upsert(self._tables,  t_docs)
        self._upsert(self._columns, c_docs)
        self._upsert(self._metrics, m_docs)

        summary = {
            "db_name":        db_name,
            "tables_indexed": len(t_docs),
            "columns_indexed": len(c_docs),
            "metrics_indexed": len(m_docs),
        }
        logger.info(
            f"Indexed {summary['tables_indexed']} tables, "
            f"{summary['columns_indexed']} columns, "
            f"{summary['metrics_indexed']} metrics  (db: {db_name})"
        )
        return summary

    def _upsert(self, collection, docs: list):
        if not docs:
            return
        collection.upsert(
            ids       = [d["id"]       for d in docs],
            documents = [d["text"]     for d in docs],
            metadatas = [d["metadata"] for d in docs],
        )

    # ── Search ────────────────────────────────────────────────

    def search_tables(self, query: str, top_k: int = 5) -> List[Dict[str, Any]]:
        return self._search(self._tables, query, top_k)

    def search_columns(self, query: str, top_k: int = 10) -> List[Dict[str, Any]]:
        return self._search(self._columns, query, top_k)

    def search_metrics(self, query: str, top_k: int = 5) -> List[Dict[str, Any]]:
        return self._search(self._metrics, query, top_k)

    def _search(self, collection, query: str, top_k: int) -> List[Dict[str, Any]]:
        n = min(top_k, collection.count())
        if n == 0:
            return []
        results = collection.query(query_texts=[query], n_results=n)
        out = []
        for i, doc_id in enumerate(results["ids"][0]):
            out.append({
                "id":       doc_id,
                "score":    round(1 - results["distances"][0][i], 4),  # cosine → similarity
                "text":     results["documents"][0][i],
                "metadata": results["metadatas"][0][i],
            })
        return out

    # ── Retrieval ─────────────────────────────────────────────

    def get_table_context(self, table_name: str) -> Optional[Dict[str, Any]]:
        """Return table doc + all its column docs for a given table name."""
        # Find the table
        results = self._tables.get(where={"table_name": table_name})
        if not results["ids"]:
            return None
        table_doc = {
            "text":     results["documents"][0],
            "metadata": results["metadatas"][0],
        }
        # Get all columns for this table
        col_results = self._columns.get(where={"table_name": table_name})
        columns = [
            {"text": t, "metadata": m}
            for t, m in zip(col_results["documents"], col_results["metadatas"])
        ]
        # Get metrics
        met_results = self._metrics.get(where={"table_name": table_name})
        metrics = [
            {"text": t, "metadata": m}
            for t, m in zip(met_results["documents"], met_results["metadatas"])
        ]
        return {
            "table":   table_doc,
            "columns": columns,
            "metrics": metrics,
        }

    def list_tables(self) -> List[str]:
        results = self._tables.get()
        return [m["table_name"] for m in results["metadatas"]]

    def clear(self) -> None:
        for name in [COLLECTION_TABLES, COLLECTION_COLUMNS, COLLECTION_METRICS]:
            self._client.delete_collection(name)
        _meta = {"hnsw:space": "cosine"}
        self._tables  = self._client.get_or_create_collection(COLLECTION_TABLES,  metadata=_meta)
        self._columns = self._client.get_or_create_collection(COLLECTION_COLUMNS, metadata=_meta)
        self._metrics = self._client.get_or_create_collection(COLLECTION_METRICS, metadata=_meta)
        logger.info("Vector store cleared.")
