from pathlib import Path
import tempfile
import unittest
from unittest.mock import call, patch

from manage import CloudError, LITE_START_ORDER, SERVICES, Stack, limit_bytes


class ManagementTests(unittest.TestCase):
    def test_existing_local_project_cannot_be_selected(self):
        for name in ("ecommerce-platform", "shop-cloud-../main", "shop-demo-", "default"):
            with self.subTest(name=name), self.assertRaises(CloudError):
                Stack(name)

    @patch("manage.invoke")
    def test_cloud_start_without_explicit_approval_never_calls_docker(self, invoke):
        with self.assertRaisesRegex(CloudError, "explicit confirmation"):
            Stack("shop-cloud-fixture").start("")
        invoke.assert_not_called()

    @patch("manage.invoke")
    def test_low_ram_blocks_startup(self, invoke):
        invoke.return_value = str(4096 * 2**20)
        with patch("manage.host_memory_mib", return_value=(8192, 500)):
            with self.assertRaisesRegex(CloudError, "memory gate"):
                Stack("shop-demo-fixture").runtime_guard()

    def test_memory_limits_are_portable(self):
        self.assertEqual(limit_bytes("128m"), limit_bytes(134217728))
        with self.assertRaises(CloudError):
            limit_bytes("unlimited")

    def test_lightweight_requires_its_own_demo_project(self):
        with self.assertRaises(CloudError):
            Stack("shop-cloud-fixture", lightweight=True)
        with self.assertRaises(CloudError):
            Stack("shop-demo-lite-fixture")
        self.assertIn("docker-compose.demo-lite.yml", Stack("shop-demo-lite-fixture", lightweight=True).compose)

    @patch("manage.invoke", return_value=str(3566 * 2**20))
    def test_lightweight_gate_does_not_change_full_stack_gate(self, _invoke):
        lite = Stack("shop-demo-lite-fixture", lightweight=True)
        with patch("manage.host_memory_mib", return_value=(7480, 2068)):
            lite.runtime_guard()
            with self.assertRaisesRegex(CloudError, "memory gate"):
                Stack("shop-demo-fixture").runtime_guard()
        with patch("manage.host_memory_mib", return_value=(7480, 1999)):
            with self.assertRaisesRegex(CloudError, "memory gate"):
                lite.runtime_guard()

    @patch("manage.invoke")
    def test_lightweight_starts_one_service_at_a_time_with_ingress_last(self, invoke):
        lite = Stack("shop-demo-lite-fixture", lightweight=True)
        with tempfile.TemporaryDirectory() as folder, patch.object(lite, "runtime_guard") as guard:
            lite.path = Path(folder)
            (lite.path / "bootstrapped").touch()
            lite.start("")
        self.assertEqual(set(LITE_START_ORDER), SERVICES)
        self.assertEqual(len(LITE_START_ORDER), len(SERVICES))
        self.assertEqual(LITE_START_ORDER[-2:], ("frontend", "caddy"))
        self.assertEqual(guard.call_count, len(SERVICES))
        self.assertEqual([entry.args[0][-1] for entry in invoke.call_args_list], list(LITE_START_ORDER))
        self.assertTrue(all("--no-deps" in entry.args[0] for entry in invoke.call_args_list))

    @patch("manage.invoke")
    def test_lightweight_does_not_start_services_after_memory_drops(self, invoke):
        lite = Stack("shop-demo-lite-fixture", lightweight=True)
        with tempfile.TemporaryDirectory() as folder, patch.object(
            lite, "runtime_guard", side_effect=[None, CloudError("memory gate")]
        ):
            lite.path = Path(folder)
            (lite.path / "bootstrapped").touch()
            with self.assertRaisesRegex(CloudError, "memory gate"):
                lite.start("")
        self.assertEqual(invoke.call_args_list, [
            call(lite.compose + ["up", "-d", "--no-build", "--no-deps", "--wait", "--wait-timeout", "300",
                                 LITE_START_ORDER[0]], f"Start lightweight {LITE_START_ORDER[0]}", timeout=330),
        ])
