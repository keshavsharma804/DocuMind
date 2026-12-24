import os

# Offline tests never require credentials or services from an existing application.
if os.getenv("RUN_INTEGRATION_TESTS") != "1":
    os.environ.setdefault("POSTGRES_USER", "documind_test")
    os.environ.setdefault("POSTGRES_PASSWORD", "offline-test-only")
os.environ.setdefault("ENVIRONMENT", "test")
