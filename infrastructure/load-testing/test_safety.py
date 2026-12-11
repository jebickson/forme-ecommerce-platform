"""Safety and capacity rules execute without Docker or network access."""
import os
from unittest import TestCase
from unittest.mock import patch

from runner import Lab, docker_env, size_mib
from safety import acceptable, endpoint


class SafetyTests(TestCase):
    def test_rejects_main_and_invalid_project_names(self):
        for name in ("ecommerce-platform", "shop-load-../main", "shop-load-", "shop-load-abc.env"):
            with self.subTest(name=name), self.assertRaises(RuntimeError):
                Lab(name)

    def test_targets_are_fixed_and_relative(self):
        self.assertEqual(endpoint("cart", "/cart"), "http://cart-service:8003/cart")
        for path in ("https://example.com/", "//example.com", "/\\example.com"):
            with self.assertRaises(ValueError):
                endpoint("cart", path)
        with self.assertRaises(KeyError):
            endpoint("attacker", "/cart")

    @patch.dict(os.environ, {"DOCKER_HOST": "tcp://elsewhere:2375", "RAZORPAY_KEY_ID": "external",
                             "POSTGRES_PASSWORD": "not-a-fixture", "COMPOSE_PROJECT_NAME": "main"})
    def test_docker_exec_never_inherits_production_overrides(self):
        for name in ("DOCKER_HOST", "RAZORPAY_KEY_ID", "POSTGRES_PASSWORD", "COMPOSE_PROJECT_NAME"):
            self.assertNotIn(name, docker_env())

    @patch("runner.host_headroom", return_value=500)
    @patch("runner.command")
    def test_low_memory_blocks_start_before_any_docker_operation(self, command, _headroom):
        with self.assertRaisesRegex(RuntimeError, "headroom"):
            Lab("shop-load-fixture").start()
        command.assert_not_called()

    def test_memory_units(self):
        self.assertEqual(size_mib("1.5GiB"), 1536)
        self.assertAlmostEqual(size_mib("800kB"), .763, places=3)

    def test_capacity_acceptance_requires_measured_plateau_and_invariants(self):
        result = {"full_plateau": True, "exit_code": 0, "requests": 180, "failure_rate": .005,
                  "peak_users": 10, "planned_users": 10, "invariants_passed": True,
                  "checks": {name: 1 for name in ("order_idempotency_passed", "paid_order_passed",
                            "order_isolation_passed", "ticket_isolation_passed")},
                  "groups": {"catalog": {"count": 60, "p95_ms": 180}, "auth": {"count": 30, "p95_ms": 430}}}
        self.assertTrue(acceptable(result))
        for changes in ({"peak_users": 9}, {"invariants_passed": False}, {"failure_rate": .01},
                        {"checks": {}}, {"full_plateau": False}, {"stop_reason": "Insufficient memory"}):
            self.assertFalse(acceptable({**result, **changes}))
