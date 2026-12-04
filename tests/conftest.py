"""Test setup: load the invites route module without the eager build.

app/__init__.py constructs the whole application at import time, which
reaches external backends. Tests only need the accept_invite handler, so
we load the module file directly and provide the app / app.routes
packages as thin namespaces plus a stub app.deps (the only sibling the
handler imports).
"""

import importlib.util
import os
import sys
import types


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _ensure_app_namespace() -> None:
    if "app" in sys.modules:
        return
    pkg = types.ModuleType("app")
    pkg.__path__ = [os.path.join(ROOT, "app")]
    sys.modules["app"] = pkg

    routes = types.ModuleType("app.routes")
    routes.__path__ = [os.path.join(ROOT, "app", "routes")]
    sys.modules["app.routes"] = routes

    deps = types.ModuleType("app.deps")

    class Deps:
        pass

    def current_user():
        raise RuntimeError("tests pass user directly")

    def get_deps():
        raise RuntimeError("tests pass deps directly")

    deps.Deps = Deps
    deps.current_user = current_user
    deps.get_deps = get_deps
    sys.modules["app.deps"] = deps


def _load_invites_module():
    _ensure_app_namespace()
    path = os.path.join(ROOT, "app", "routes", "invites.py")
    spec = importlib.util.spec_from_file_location("app.routes.invites", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules["app.routes.invites"] = module
    spec.loader.exec_module(module)
    return module


_load_invites_module()
