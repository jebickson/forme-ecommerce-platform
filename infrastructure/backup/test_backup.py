import hashlib
import io
import json
import unittest
from unittest.mock import Mock
from zipfile import ZipFile

from backup import Backup, BackupError
from capture import HashWriter
from recovery import restore, snapshot


class BackupTests(unittest.TestCase):
    def test_nonseekable_bundle_matches_recorded_checksum(self):
        stream = io.BytesIO()
        writer = HashWriter(stream)
        with ZipFile(writer, "w") as archive:
            archive.writestr("manifest.json", json.dumps({"version": 1}))
        contents = stream.getvalue()
        self.assertEqual(writer.size, len(contents))
        self.assertEqual(writer.digest.hexdigest(), hashlib.sha256(contents).hexdigest())
        with ZipFile(io.BytesIO(contents)) as archive:
            self.assertIsNone(archive.testzip())

    def test_restore_refuses_source_and_non_isolated_targets_before_accessing_docker(self):
        source = Mock(project="shop-dr-main")
        for target in ("shop-dr-main", "ecommerce-platform", "shop-dr-../volume"):
            with self.subTest(target=target), self.assertRaisesRegex(BackupError, "Restore targets"):
                restore(source, Mock(target=target))

    def test_snapshot_requires_unique_verified_id(self):
        source = Mock()
        source.snapshot_list.return_value = [{"id": "a" * 64}, {"id": "a" * 63 + "b"}]
        with self.assertRaisesRegex(BackupError, "uniquely verified"):
            snapshot(source, "a" * 8)
        source.snapshot_list.assert_called_once_with("--tag", "verified")

    def test_retention_does_not_forget_single_verified_backups(self):
        source = Mock()
        source.snapshot_list.side_effect = [[{"id": "db"}], [], [{"id": "full"}]]
        Backup.retention(source)
        source.restic.assert_called_once_with("prune", operation="Prune unreferenced encrypted data")
