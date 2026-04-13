# tests/conftest.py
import warnings

def pytest_configure(config):
    # Suppress the third-party duckduckgo_search renaming warning
    warnings.filterwarnings(
        "ignore",
        message="This package.*duckduckgo_search.*renamed.*ddgs",
        category=RuntimeWarning,
    )
