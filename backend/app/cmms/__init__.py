"""CMMS access. The gateway always talks to a real Atlas instance; the fake exists for unit tests."""
import os

from .base import CMMSClient, CMMSError


def build_client() -> CMMSClient:
    env = os.environ.get("ENV", "dev")
    backend = os.environ.get("CMMS_BACKEND", "atlas")
    if backend == "fake":
        if env == "demo":
            raise RuntimeError("CMMS_BACKEND=fake is refused when ENV=demo: the demo must run against the live CMMS.")
        from .fake import FakeCMMS

        return FakeCMMS()
    if backend != "atlas":
        raise RuntimeError(f"Unknown CMMS_BACKEND {backend!r}")
    from .atlas import AtlasClient

    missing = [k for k in ("ATLAS_BASE_URL", "ATLAS_USER", "ATLAS_PASSWORD") if not os.environ.get(k)]
    if missing:
        raise RuntimeError(f"Atlas is not configured: set {', '.join(missing)}")
    return AtlasClient(os.environ["ATLAS_BASE_URL"], os.environ["ATLAS_USER"], os.environ["ATLAS_PASSWORD"])


__all__ = ["CMMSClient", "CMMSError", "build_client"]
