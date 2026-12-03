"""Test harness bootstrap.

Register bare ``app`` and ``app.routes`` packages pointing at the real source
tree without executing ``app/__init__.py`` which builds the FastAPI app and
needs a live Vault / Postgres / GCS environment.
"""

import importlib.util
import os
import sys
import types


REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO not in sys.path:
    sys.path.insert(0, REPO)


def _register_bare_package(name, path):
    if name in sys.modules:
        return
    mod = types.ModuleType(name)
    mod.__path__ = [path]
    mod.__package__ = name
    sys.modules[name] = mod


def _load(modname, relpath):
    if modname in sys.modules:
        return sys.modules[modname]
    spec = importlib.util.spec_from_file_location(
        modname, os.path.join(REPO, relpath)
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules[modname] = mod
    spec.loader.exec_module(mod)
    return mod


_register_bare_package("app", os.path.join(REPO, "app"))
_register_bare_package("app.routes", os.path.join(REPO, "app", "routes"))

for _name, _cls in (
    ("blobstore", "BlobStore"),
    ("bus", "JobBus"),
    ("cache", "Coordinator"),
):
    _m = types.ModuleType("app." + _name)
    setattr(_m, _cls, type(_cls, (), {}))
    sys.modules["app." + _name] = _m

_load("app.auth", "app/auth.py")
_load("app.crypto", "app/crypto.py")
_load("app.transfer", "app/transfer.py")
_load("app.models", "app/models.py")
_load("app.db", "app/db.py")
_load("app.deps", "app/deps.py")
_load("app.worker", "app/worker.py")
_load("app.routes.documents", "app/routes/documents.py")
