from contextlib import nullcontext
from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import time
from unittest import TestCase
from unittest.mock import Mock, patch

from backup import BackupError, DATABASES
from capture import require_running_sources
from scheduled_cloud import DESTINATION, copy_due, expired_snapshots, tick


class ScheduledCloudTests(TestCase):
    def test_database_capture_requires_all_source_services_running(self):
        source = Mock()
        standby = ["postgres-" + name for name in DATABASES if name != "users"]
        source.compose_run.return_value = "\n".join(standby).encode()
        with self.assertRaisesRegex(BackupError, "source services are stopped: postgres-users"):
            require_running_sources(source, "db")
        source.compose_run.return_value += b"\npostgres-users"
        require_running_sources(source, "db")

    def test_retention_protects_manual_unverified_and_newest_managed_points(self):
        now = datetime(2026, 12, 10, tzinfo=timezone.utc)
        managed = ["scheduled-cloud", "credential-free", "verified"]
        records = [{"id": str(days), "time": (now - timedelta(days=days)).isoformat(), "tags": tags}
                   for days, tags in [(42, managed), (44, managed), (50, managed),
                                      (60, ["credential-free", "verified"]), (70, ["scheduled-cloud"])]]
        self.assertEqual(expired_snapshots(records, now), ["50"])

    def test_retention_keeps_recent_and_one_per_older_week(self):
        now = datetime(2026, 12, 10, tzinfo=timezone.utc)
        records = [{"id": str(days), "time": (now - timedelta(days=days)).isoformat(),
                    "tags": ["scheduled-cloud", "credential-free", "verified"]}
                   for days in [1, 2, 6, 8, 9, 28, 35]]
        self.assertEqual(expired_snapshots(records, now), ["8", "9", "35"])

    @patch("scheduled_cloud.Offsite")
    def test_worker_without_approval_never_opens_remote(self, remote):
        with tempfile.TemporaryDirectory() as root:
            source = Mock(control=Path(root))
            tick(source)
        remote.assert_not_called()

    @patch("scheduled_cloud.copy_due")
    @patch("scheduled_cloud.Offsite")
    def test_failure_is_saved_and_throttled(self, remote, copy):
        with tempfile.TemporaryDirectory() as root:
            source = Mock(control=Path(root))
            (source.control / "cloud-policy.json").write_text('{"repository": "id"}')
            source.state.return_value = {}
            remote.return_value.writer_lock.return_value = nullcontext()
            copy.side_effect = BackupError("quota unavailable")
            with self.assertRaisesRegex(BackupError, "quota"):
                tick(source)
            status = source.state.return_value["cloud"]
            self.assertFalse(status["success"])
            self.assertFalse(status["running"])
            self.assertEqual(status["failure_code"], "offsite_failed")
            tick(source)
            copy.assert_called_once()

    @patch("scheduled_cloud.Offsite")
    def test_stale_local_point_is_classified_without_a_remote_copy(self, remote):
        with tempfile.TemporaryDirectory() as root:
            source = Mock(control=Path(root))
            (source.control / "cloud-policy.json").write_text('{"repository": "id"}')
            source.state.return_value = {"history": [
                {"kind": "db", "verified": True, "started": time.time() - 7 * 3600},
                {"kind": "files", "verified": True, "started": time.time()},
            ]}
            remote.return_value.writer_lock.return_value = nullcontext()
            with self.assertRaisesRegex(BackupError, "recent verified database backup"):
                tick(source)
            self.assertEqual(source.state.return_value["cloud"]["failure_code"], "source_unavailable")
            remote.return_value.records.assert_not_called()
            remote.return_value.copy.assert_not_called()

    @patch("scheduled_cloud.stage_point")
    @patch("scheduled_cloud.snapshot", return_value="fixture-id")
    @patch("scheduled_cloud.drive_repository", return_value="different-id")
    def test_repository_change_is_refused_before_staging(self, _drive, _snapshot, stage):
        source = Mock()
        source.state.return_value = {"history": [
            {"kind": "full", "verified": True, "started": time.time(), "snapshot": "fixture"},
        ]}
        with self.assertRaisesRegex(BackupError, "identity changed"):
            copy_due(source, {}, "approved-id", Mock(destination=DESTINATION))
        stage.assert_not_called()

    @patch("scheduled_cloud.stage_point")
    @patch("scheduled_cloud.snapshot", return_value="fixture-id")
    @patch("scheduled_cloud.drive_repository", return_value="approved-id")
    def test_existing_remote_snapshot_is_verified_without_resending(self, _drive, _snapshot, stage):
        source = Mock()
        source.state.return_value = {"history": [
            {"kind": "full", "verified": True, "started": time.time(), "snapshot": "fixture"},
        ]}
        item = {"id": "snapshot", "short_id": "snap", "time": datetime.now(timezone.utc).isoformat(),
                "tags": ["credential-free", "verified", "scheduled-cloud", "source-fixture-id"]}
        remote = Mock()
        remote.records.return_value = remote.verify.return_value = [item]
        remote.folder_size.return_value = (1, 10)
        remote.capacity.return_value = 1000
        status = {}
        copy_due(source, status, "approved-id", remote)
        self.assertEqual(status["snapshot"], "snap")
        remote.verify.assert_called_once()
        stage.assert_not_called()
        remote.restic.assert_not_called()
