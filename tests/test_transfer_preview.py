"""Regression tests for the preview path-traversal fix.

Drives TransferArea directly (the sink named by the finding, app/transfer.py).
On the pre-fix code the attack inputs returned bytes from an arbitrary file;
on the fixed code every attack input is contained and raises FileNotFoundError,
while a normal thumbnail roundtrip still works.

Run with: python -m unittest tests.test_transfer_preview
"""

import importlib.util
import os
import pathlib
import tempfile
import unittest


def _load_transfer():
    root = pathlib.Path(__file__).resolve().parent.parent
    spec = importlib.util.spec_from_file_location(
        "app_transfer_under_test", root / "app" / "transfer.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TransferPreviewTests(unittest.TestCase):
    def setUp(self):
        self.transfer_mod = _load_transfer()
        self.mount = tempfile.mkdtemp(prefix="xfer-test-")
        self.transfer = self.transfer_mod.TransferArea(self.mount)
        # Legitimate rendered artifact.
        self.transfer.write_preview("t-acme", "doc1", "thumbnail.bin", b"hello")
        # Seed another tenant's preview so a successful traversal would read it.
        other = os.path.join(self.mount, "t-globex", "doc_globex_secret")
        os.makedirs(other)
        with open(os.path.join(other, "thumbnail.bin"), "wb") as handle:
            handle.write(b"other-tenant-bytes")

    def test_valid_name_roundtrip(self):
        self.assertEqual(
            self.transfer.read_preview("t-acme", "doc1", "thumbnail.bin"),
            b"hello",
        )

    def test_absolute_path_blocked(self):
        attack = os.path.join(os.sep, "etc", "passwd")
        with self.assertRaises(FileNotFoundError):
            self.transfer.read_preview("t-acme", "doc1", attack)

    def test_relative_traversal_blocked(self):
        attack = os.path.join(
            "..", "..", "t-globex", "doc_globex_secret", "thumbnail.bin"
        )
        with self.assertRaises(FileNotFoundError):
            self.transfer.read_preview("t-acme", "doc1", attack)

    def test_write_absolute_path_blocked(self):
        attack = os.path.join(os.sep, "tmp", "written-outside")
        with self.assertRaises(FileNotFoundError):
            self.transfer.write_preview("t-acme", "doc1", attack, b"x")


if __name__ == "__main__":
    unittest.main()
