import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import call, patch

import deploy_ec2 as deployment


class DeploymentTests(unittest.TestCase):
    def test_only_affected_images_are_selected(self):
        paths = ["frontend/src/app/page.tsx", "services/cart-service/app/main.py",
                 ".github/workflows/ci.yml", "services/order-service/tests/test_order.py", "CICD.md"]
        self.assertEqual(deployment.services_for_paths(paths), ["cart-service", "frontend"])
        self.assertEqual(deployment.services_for_paths(["infrastructure/resilience/http.py"]), deployment.APPS[:-1])

    def test_migrations_and_infrastructure_changes_require_manual_rollout(self):
        for path in ("services/order-service/alembic/versions/test.py", "docker-compose.cloud.yml",
                     "infrastructure/cloud/deploy_ec2.py"):
            with self.subTest(path=path), self.assertRaises(deployment.DeploymentError):
                deployment.services_for_paths([path])

    def test_cloud_backup_cannot_write_to_an_offsite_or_other_project_repository(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(deployment, "STATE", Path(folder)):
            config = Path(folder) / "backup.json"
            expected = {"project": deployment.PROJECT, "directory": str(Path(folder) / "backup")}
            config.write_text(json.dumps(expected), encoding="ascii")
            deployment.verify_backup_config(config)
            for overrides in ({"offsite": {"enabled": True}}, {"project": "other"}, {"directory": folder}):
                with self.subTest(overrides=overrides), self.assertRaises(deployment.DeploymentError):
                    config.write_text(json.dumps(expected | overrides), encoding="ascii")
                    deployment.verify_backup_config(config)

    def test_failed_health_restores_previous_git_and_image_after_verified_backup(self):
        previous, candidate = "a" * 40, "b" * 40
        origin = f"https://github.com/{deployment.REPO}.git"
        def fake_git(*args, **kwargs):
            return {"remote": origin, "status": "", "rev-parse": previous if args[-1] == "HEAD" else candidate,
                    "diff": "frontend/src/app/page.tsx\0"}.get(args[0])

        def fake_run(args, label, **kwargs):
            return folder if label == "Locate Docker storage" else None

        tag = f"{deployment.PROJECT}-frontend"
        with tempfile.TemporaryDirectory() as folder:
            state = Path(folder)
            (state / "bootstrapped").touch()
            with (patch.multiple(deployment, ROOT=Path.cwd().resolve(), STATE=state),
                  patch.object(deployment, "git", side_effect=fake_git) as git,
                  patch.object(deployment, "run", side_effect=fake_run) as run,
                  patch.object(deployment, "provider_mode", return_value=[]),
                  patch.object(deployment, "verify_backup_config"),
                  patch.object(deployment, "verified_backup_since", return_value="abcd1234"),
                  patch.object(deployment, "verify_provider_settings"),
                  patch.object(deployment, "inspect_container", return_value={"Config": {"Image": tag}, "Image": "sha256:old"}),
                  patch.object(deployment.shutil, "disk_usage", return_value=type("Disk", (), {"free": 10 * 1024**3})()),
                  patch.object(deployment.time, "time", return_value=1),
                  patch.object(deployment, "health", side_effect=[None, deployment.DeploymentError("unhealthy"), None]),
                  patch.object(deployment, "start_service") as start,
                  self.assertRaisesRegex(deployment.DeploymentError, "unhealthy")):
                deployment.deploy(candidate)
            labels = [event.args[1] for event in run.call_args_list]
            self.assertLess(labels.index("Create verified consistent database backup"),
                            labels.index("Build changed application images"))
            git.assert_has_calls([call("switch", "--detach", candidate), call("switch", "--detach", previous)], any_order=True)
            saved = f"shop-rollback/frontend:{previous[:12]}-1"
            run.assert_any_call(["docker", "image", "tag", saved, tag], "Restore previous image tag for frontend")
            self.assertEqual(start.call_count, 2)
            self.assertEqual(json.loads((state / "deployment-receipt.json").read_text())["stage"], "rolled-back")

    def test_backup_must_cover_every_database_and_be_new_and_verified(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(deployment, "STATE", Path(folder)):
            control = Path(folder) / "backup" / "control"
            control.mkdir(parents=True)
            record = {"started": 10, "kind": "db", "consistent": True, "success": True, "verified": True,
                      "coverage": [name.removeprefix("postgres-") for name in deployment.DATABASES], "snapshot": "abcd1234"}
            state = control / "state.json"
            state.write_text(json.dumps({"history": [record]}), encoding="ascii")
            self.assertEqual(deployment.verified_backup_since(10), "abcd1234")
            for overrides in ({"started": 9}, {"verified": False}, {"coverage": record["coverage"][:-1]}):
                with self.subTest(overrides=overrides), self.assertRaises(deployment.DeploymentError):
                    state.write_text(json.dumps({"history": [record | overrides]}), encoding="ascii")
                    deployment.verified_backup_since(10)

    def test_incomplete_receipt_blocks_another_deployment(self):
        with tempfile.TemporaryDirectory() as folder:
            state = Path(folder)
            (state / "bootstrapped").touch()
            (state / "deployment-receipt.json").write_text('{"stage":"cutover"}', encoding="ascii")
            with (patch.multiple(deployment, ROOT=Path.cwd().resolve(), STATE=state),
                  patch.object(deployment, "git") as git,
                  self.assertRaisesRegex(deployment.DeploymentError, "did not finish")):
                deployment.deploy("a" * 40)
            git.assert_not_called()
