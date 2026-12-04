"""Pytest configuration for the regression tests.

The app package eagerly builds a FastAPI instance (fetching secrets) on
import, which cannot run in a bare test environment. Register a stub app
package and load the modules under test directly from their source files so
the tests exercise the real functions without booting the service.
"""

import importlib.util
import os
import sys
import tempfile
import types


_XFER = tempfile.mkdtemp(prefix="xfer_mount_")
os.environ.setdefault("SVC_KV_ADDR", "https://kv.invalid")
os.environ.setdefault("SVC_KV_TOKEN", "unused")
os.environ.setdefault("BLOB_BUCKET", "unused-bucket")
os.environ.setdefault("BUS_PROJECT", "unused-project")
os.environ.setdefault("BUS_PUSH_AUD", "https://push.example/_internal/jobs/push")
os.environ.setdefault("BUS_PUSH_SA", "push-sa@proj.iam.gserviceaccount.com")
os.environ.setdefault("META_DSN", "postgresql://unused/unused")
os.environ.setdefault("CACHE_URL", "redis://cache.invalid/0")
os.environ.setdefault("XFER_MOUNT", _XFER)


_REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_APP_DIR = os.path.join(_REPO, "app")


if "app" not in sys.modules or not getattr(sys.modules["app"], "__path__", None):
    pkg = types.ModuleType("app")
    pkg.__path__ = [_APP_DIR]
    pkg.__package__ = "app"
    sys.modules["app"] = pkg


def _load(name):
    full = f"app.{name}"
    if full in sys.modules:
        return sys.modules[full]
    spec = importlib.util.spec_from_file_location(
        full, os.path.join(_APP_DIR, name + ".py")
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules[full] = mod
    spec.loader.exec_module(mod)
    return mod


for _name in ("auth", "blobstore", "bus", "cache", "db", "transfer", "deps", "worker"):
    _load(_name)
