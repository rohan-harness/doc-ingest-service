"""Test harness bootstrap for the crypto regression tests.

The app package's init module eagerly calls build_app which reaches
Vault/GCS/DB and so cannot run offline. Seed the app package as a bare
namespace package pointing at the real source tree so submodules import
without executing the package init. The module under test is the real
customer code.
"""

import os
import sys
import types

_TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
_REPO_ROOT = os.path.dirname(_TESTS_DIR)
_APP_DIR = os.path.join(_REPO_ROOT, "app")

if "app" not in sys.modules:
    pkg = types.ModuleType("app")
    pkg.__path__ = [_APP_DIR]
    sys.modules["app"] = pkg

if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)
