import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from scripts import build_kodi_repository


class TestArchiveAddon(unittest.TestCase):
    def test_archive_addon_excludes_sync_conflict_files(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            source = root / "repository.sendspin"
            source.mkdir()
            (source / "addon.xml").write_text("<addon />", encoding="utf-8")
            (source / "addon.xml.sync-conflict-20260101-abc").write_text("conflict", encoding="utf-8")
            site = root / "site"

            with (
                patch.object(build_kodi_repository, "ROOT", root),
                patch.object(build_kodi_repository, "SITE", site),
            ):
                build_kodi_repository.archive_addon("repository.sendspin", "1.0")

            archive_path = site / "repo" / "zips" / "repository.sendspin" / "repository.sendspin-1.0.zip"
            with zipfile.ZipFile(archive_path) as archive:
                self.assertEqual(archive.namelist(), ["repository.sendspin/addon.xml"])


if __name__ == "__main__":
    unittest.main()
