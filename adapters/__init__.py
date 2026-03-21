"""
Adapter registry.
Maps db_type strings to their adapter classes.
To add a new DB: implement BaseAdapter, import here, add to ADAPTER_REGISTRY.
"""

from .postgresql import PostgreSQLAdapter

ADAPTER_REGISTRY = {
    "postgresql": PostgreSQLAdapter,
    "postgres":   PostgreSQLAdapter,  # alias
}


def get_adapter(db_type: str, connection):
    """Return an instantiated adapter for the given db_type."""
    key = db_type.lower()
    if key not in ADAPTER_REGISTRY:
        raise ValueError(
            f"Unknown db_type: '{db_type}'. "
            f"Available: {sorted(ADAPTER_REGISTRY.keys())}"
        )
    return ADAPTER_REGISTRY[key](connection)
