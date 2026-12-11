from pathlib import Path
import tempfile
import unittest
from unittest.mock import call, patch

from manage import CloudError, LITE_START_ORDER, PROVIDER_PROXY, SERVICES, Stack, limit_bytes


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

    @patch("manage.invoke")
    def test_provider_apply_requires_explicit_approval(self, invoke):
        with self.assertRaisesRegex(CloudError, "explicit approval"):
            Stack("shop-cloud-fixture").apply_integrations("")
        invoke.assert_not_called()

    @patch("manage.sys.platform", "linux")
    @patch("manage.invoke", return_value=str(7775 * 2**20))
    @patch("manage.host_memory_mib", return_value=(7775, 2500))
    def test_ec2_profile_accepts_reported_ram_without_relaxing_the_default(self, _memory, _invoke):
        Stack("shop-cloud-fixture", ec2=True).runtime_guard()
        with self.assertRaisesRegex(CloudError, "memory gate"):
            Stack("shop-cloud-fixture").runtime_guard()

    def test_provider_overlay_rejects_unrelated_env_and_live_keys(self):
        with tempfile.TemporaryDirectory() as folder, patch("manage.STATE", Path(folder)):
            path = Path(folder) / "shop-cloud-fixture"
            path.mkdir()
            configuration = path / "integrations.env"
            configuration.write_text("POSTGRES_PASSWORD=unrelated\n")
            configuration.chmod(0o600)
            with self.assertRaisesRegex(CloudError, "only unique cloud provider"):
                Stack("shop-cloud-fixture", brevo=True)
            configuration.write_text("CLOUD_BREVO_API_KEY=fixture\n")
            stack = Stack("shop-cloud-fixture", brevo=True, razorpay_test=True)
        origin = "https://shop.example.test"
        keys = {"RAZORPAY_KEY_ID": "rzp_test_FixtureKey123", "RAZORPAY_KEY_SECRET": "fixture-provider-secret",
                "RAZORPAY_WEBHOOK_SECRET": "different-webhook-secret-fixture", "HTTPS_PROXY": PROVIDER_PROXY}
        services = {
            "notification-service": {"environment": {"EMAIL_PROVIDER": "brevo", "PUBLIC_FRONTEND_URL": origin,
                "BREVO_ENABLED": "true", "BREVO_API_KEY": "a" * 30, "BREVO_SENDER_EMAIL": "shop@example.test",
                "HTTPS_PROXY": PROVIDER_PROXY, "SMTP_HOST": "", "RESEND_ENABLED": "false", "RESEND_API_KEY": ""}},
            "payment-service": {"environment": keys, "command": ["uvicorn", "app.main:app"]},
            "caddy": {"environment": {"CLOUD_RAZORPAY_WEBHOOK_ENABLED": "true"}},
        }
        stack.validate_providers(services, origin)
        keys["RAZORPAY_KEY_ID"] = "rzp_live_FixtureKey123"
        with self.assertRaisesRegex(CloudError, "Test Mode"):
            stack.validate_providers(services, origin)
