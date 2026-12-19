"""Lixplore: search, deduplicate, annotate and export academic literature."""


def __getattr__(name):
    # Looked up on first use only: importlib.metadata is slow to import
    if name == "__version__":
        from importlib.metadata import PackageNotFoundError, version
        try:
            value = version("lixplore-cli")
        except PackageNotFoundError:
            value = "unknown"
        globals()["__version__"] = value
        return value
    raise AttributeError(f"module 'lixplore' has no attribute {name!r}")
