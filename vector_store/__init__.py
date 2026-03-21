"""
Vector store package.
Default implementation: ChromaVectorStore (embedded, zero infra).
Swap to QdrantVectorStore for production.
"""

from .chroma_store import ChromaVectorStore
from .base import BaseVectorStore

STORE_REGISTRY = {
    "chroma": ChromaVectorStore,
}


def get_vector_store(store_type: str = "chroma", **kwargs) -> BaseVectorStore:
    if store_type not in STORE_REGISTRY:
        raise ValueError(f"Unknown store_type: '{store_type}'. Available: {list(STORE_REGISTRY)}")
    return STORE_REGISTRY[store_type](**kwargs)
