from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock, patch

from backup import BackupError
from offsite import HEADROOM, Offsite


class OffsiteTests(TestCase):
    def setUp(self):
        self.remote = object.__new__(Offsite)
        self.remote.destination = "rclone:shopdrive:jebicksonshop-encrypted"
        self.remote.source = Mock(settings={}, repo=Path("fixture"))
        self.remote.folder_size = Mock(return_value=(0, 0))
        self.remote.capacity = Mock(return_value=3 * 1024**3)
        self.remote.restic = Mock()

    def test_different_destination_cannot_be_copied(self):
        with self.assertRaisesRegex(BackupError, "destination"):
            self.remote.copy("rclone:other:wrong-folder", None)
        self.remote.folder_size.assert_not_called()
        self.remote.restic.assert_not_called()

    @patch("offsite.disk_bytes", return_value=1)
    def test_refused_confirmation_never_initializes_or_uploads(self, _size):
        with self.assertRaisesRegex(BackupError, "Confirmation"):
            self.remote.copy(self.remote.destination, "NO")
        self.remote.source.check.assert_not_called()
        self.remote.restic.assert_not_called()

    @patch("offsite.disk_bytes", return_value=1)
    def test_unverified_space_budget_refuses_transfer(self, _size):
        self.remote.capacity.return_value = HEADROOM
        with self.assertRaisesRegex(BackupError, "quota"):
            self.remote.copy(self.remote.destination, "UPLOAD ENCRYPTED " + self.remote.destination)
        self.remote.restic.assert_not_called()

    @patch("offsite.disk_bytes", return_value=1)
    def test_drive_refuses_the_unfiltered_local_repository(self, _size):
        self.remote.source.snapshot_list.return_value = []
        with self.assertRaisesRegex(BackupError, "credential-filtered"):
            self.remote.copy(self.remote.destination, "UPLOAD ENCRYPTED " + self.remote.destination)
        self.remote.source.snapshot_list.assert_called_once_with("--tag", "verified,credential-free")
        self.remote.restic.assert_not_called()

    @patch("offsite.time.sleep")
    @patch("offsite.atomic")
    def test_remote_integrity_retries_only_reads(self, _write_receipt, _delay):
        self.remote.source.control = Path("fixture-control")
        self.remote.records = Mock(return_value=[{"short_id": "12345678"}])
        self.remote.restic.side_effect = [BackupError("temporary read error"), None]
        self.remote.verify()
        self.assertEqual(self.remote.restic.call_count, 2)
        for call in self.remote.restic.call_args_list:
            self.assertEqual(call.args, ("--no-lock", "check", "--read-data"))

    @patch("offsite.time.sleep")
    def test_remote_snapshot_listing_retries_read_only(self, _delay):
        self.remote.restic.side_effect = [BackupError("temporary read error"), b'[{"short_id":"12345678"}]']
        self.assertEqual(self.remote.records(), [{"short_id": "12345678"}])
        self.assertEqual(self.remote.restic.call_count, 2)
        for call in self.remote.restic.call_args_list:
            self.assertEqual(call.args, ("--no-lock", "snapshots", "--json", "--tag", "verified"))
