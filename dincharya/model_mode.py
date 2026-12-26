"""The normal application and CI run without a model network transport."""
import os


def network_enabled():
    return not os.environ.get("CI") and os.environ.get("DINCHARYA_MODEL_MODE") == "live"


def require_network():
    if not network_enabled():
        raise ValueError("Model networking requires an explicitly enabled non-CI run")
