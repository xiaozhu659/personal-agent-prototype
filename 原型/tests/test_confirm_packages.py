from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import confirm_package_launcher as packages
import confirm_package_zhang_zixuan as zhang


class FakeApp:
    def __init__(self) -> None:
        self.updated = False
        self.destroyed = False
        self.ran = False

    def update_idletasks(self) -> None:
        self.updated = True

    def destroy(self) -> None:
        self.destroyed = True

    def mainloop(self) -> None:
        self.ran = True


class ConfirmPackageTests(unittest.TestCase):
    def test_zhang_package_uses_only_her_database_and_source_type(self) -> None:
        self.assertEqual(zhang.ENTRY_SOURCE_TYPE, "画像填写手册")
        self.assertEqual(
            zhang.DATABASE_RELATIVE_PATH.as_posix(),
            "画像/人物/章梓萱/画像库-v1-待确认.sqlite3",
        )

    def test_packaged_review_forwards_zhang_configuration(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            database = root / zhang.DATABASE_RELATIVE_PATH
            database.parent.mkdir(parents=True)
            database.write_bytes(b"test placeholder")
            fake_app = FakeApp()
            with (
                patch.object(packages, "application_directory", return_value=root),
                patch.object(packages, "build_review_app", return_value=fake_app) as build,
                patch.object(sys, "argv", ["package.exe", "--smoke-test"]),
                patch.dict(packages.os.environ, {"DORM_REVIEW_DATABASE": ""}),
            ):
                code = zhang.main()
            self.assertEqual(code, 0)
            build.assert_called_once_with(
                database,
                entry_source_type="画像填写手册",
                title_prefix="章梓萱画像逐条确认",
            )
            self.assertTrue(fake_app.updated)
            self.assertTrue(fake_app.destroyed)
            self.assertFalse(fake_app.ran)

    def test_database_override_is_used_for_smoke_tests(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            database = Path(temp) / "copy.sqlite3"
            database.write_bytes(b"test placeholder")
            fake_app = FakeApp()
            with (
                patch.object(packages, "build_review_app", return_value=fake_app) as build,
                patch.object(sys, "argv", ["package.exe", "--smoke-test"]),
                patch.dict(packages.os.environ, {"DORM_REVIEW_DATABASE": str(database)}),
            ):
                code = zhang.main()
            self.assertEqual(code, 0)
            build.assert_called_once_with(
                database.resolve(),
                entry_source_type="画像填写手册",
                title_prefix="章梓萱画像逐条确认",
            )


if __name__ == "__main__":
    unittest.main()
