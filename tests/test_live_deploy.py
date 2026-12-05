"""Static contracts for the permanent local live site (no Docker required).

The live environment itself is verified by ``scripts/deploy-live.sh`` on the
host. These tests keep the committed definition honest: loopback-only binding,
pinned images, restart policies, placeholder secrets, and a deploy script that
builds, migrates, restarts and checks HTTP 200.
"""

import os
import re
import subprocess
import unittest
from pathlib import Path

try:  # PyYAML is present in the project venv; keep the suite usable without it.
    import yaml
except ImportError:  # pragma: no cover - optional dependency
    yaml = None

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "deploy-live.sh"
COMPOSE = ROOT / "scripts" / "live" / "compose.yaml"
WATCHER = ROOT / "scripts" / "live" / "auto-deploy.sh"
DEVELOPMENT = ROOT / "DEVELOPMENT.md"


def _service_block(text: str, name: str) -> str:
    match = re.search(
        rf"(?ms)^  {re.escape(name)}:\n(.*?)(?=^  \w[\w-]*:\n|\Z)", text
    )
    if match is None:
        raise AssertionError(f"missing service {name}")
    return match.group(1)


class LiveDeployScriptTest(unittest.TestCase):
    def test_script_is_executable_and_parses(self):
        self.assertTrue(SCRIPT.is_file(), SCRIPT)
        self.assertTrue(os.access(SCRIPT, os.X_OK), "deploy-live.sh must be executable")
        result = subprocess.run(
            ["bash", "-n", str(SCRIPT)], capture_output=True, text=True
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_deploy_contract(self):
        text = SCRIPT.read_text(encoding="utf-8")
        required = [
            "scripts/live/compose.yaml",
            "--env-file",
            "corepack yarn build",
            "assets.json",
            "bench --site",
            "migrate",
            "clear-cache",
            "compose restart frontend backend websocket",
            "copilot.bundle.js",
            "copilot.bundle.css",
            '[[ "${code:-}" == "200" ]]',
            'export NEXMATE_APP_DIR="$APP_DIR"',
            '"$ASSETS_DIR/legacy"',
            '"$ASSETS_DIR/copilot.bundle.js"',
        ]
        for needle in required:
            with self.subTest(needle=needle):
                self.assertIn(needle, text)
        self.assertNotIn("0.0.0.0", text)
        # The script may name the keys to validate them, but must never print values.
        self.assertIn('grep -Eq "^${key}=.+"', text)
        self.assertNotIn('cat "$ENV_FILE"', text)
        self.assertNotIn('echo "$SITE_ADMIN_PASSWORD"', text)
        self.assertNotIn('echo "$DB_ROOT_PASSWORD"', text)

    def test_runbook_is_documented(self):
        text = DEVELOPMENT.read_text(encoding="utf-8")
        self.assertIn("http://localhost:8099", text)
        self.assertIn("scripts/deploy-live.sh", text)
        self.assertIn("127.0.0.1:8099", text)


class LiveComposeTest(unittest.TestCase):
    def setUp(self):
        self.text = COMPOSE.read_text(encoding="utf-8")

    def test_images_are_pinned(self):
        self.assertIn("frappe/erpnext:v16.33.0", self.text)
        self.assertIn("mariadb:11.8", self.text)
        self.assertIn("redis:6.2-alpine", self.text)
        self.assertNotIn(":latest", self.text)

    def test_loopback_only_and_no_windows_mounts(self):
        self.assertIn('"127.0.0.1:8099:8080"', self.text)
        self.assertNotIn('"8099:8080"', self.text)
        self.assertNotIn("0.0.0.0", self.text)
        self.assertNotIn("/mnt/", self.text)
        self.assertNotIn("privileged:", self.text)
        self.assertNotIn("network_mode: host", self.text)

    def test_site_and_url(self):
        self.assertIn("FRAPPE_SITE_NAME_HEADER: nexmate-live.localhost", self.text)
        self.assertIn("host_name http://localhost:8099", self.text)

    def test_app_mount_follows_the_deploy_checkout(self):
        self.assertIn(
            "${NEXMATE_APP_DIR:-/home/nexmate/NexMate/frappe_app}", self.text
        )

    def test_long_running_services_restart(self):
        for name in (
            "backend",
            "frontend",
            "websocket",
            "db",
            "redis-cache",
            "redis-queue",
        ):
            with self.subTest(service=name):
                self.assertIn("restart: unless-stopped", _service_block(self.text, name))

    def test_only_placeholder_passwords(self):
        self.assertIn("${DB_ROOT_PASSWORD}", self.text)
        assignments = re.findall(r"(?m)^\s+\w*PASSWORD:\s*(\S+)$", self.text)
        self.assertTrue(assignments)
        self.assertEqual(set(assignments), {"${DB_ROOT_PASSWORD}"})
        # The one-shot site creator sources the secret file instead of
        # carrying passwords in its command line or environment.
        self.assertIn("live_env:", self.text)
        self.assertIn("file: ${NEXMATE_LIVE_ENV_FILE:-/home/nexmate/nexmate-live/.env}", self.text)
        self.assertIn(". /run/secrets/live_env;", self.text)
        self.assertIn("--admin-password=$$SITE_ADMIN_PASSWORD", self.text)
        self.assertNotIn("SITE_ADMIN_PASSWORD:", _service_block(self.text, "create-site"))


class LiveAutoDeployTest(unittest.TestCase):
    def test_watcher_is_executable_and_parses(self):
        self.assertTrue(WATCHER.is_file(), WATCHER)
        self.assertTrue(os.access(WATCHER, os.X_OK), "auto-deploy.sh must be executable")
        result = subprocess.run(
            ["bash", "-n", str(WATCHER)], capture_output=True, text=True
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_watcher_fast_forwards_from_github_main(self):
        text = WATCHER.read_text(encoding="utf-8")
        for needle in (
            "git fetch",
            'origin/$BRANCH',
            "git reset --hard",
            "./scripts/deploy-live.sh",
            "sleep 60",
        ):
            with self.subTest(needle=needle):
                self.assertIn(needle, text)
        self.assertNotIn("git push", text)


class LiveComposeParseTest(unittest.TestCase):
    @unittest.skipUnless(yaml is not None, "PyYAML unavailable")
    def test_compose_parses_with_expected_services(self):
        data = yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))
        self.assertEqual(
            set(data["services"]),
            {
                "configurator",
                "create-site",
                "backend",
                "websocket",
                "frontend",
                "db",
                "redis-cache",
                "redis-queue",
            },
        )
        self.assertEqual(
            data["services"]["frontend"]["ports"], ["127.0.0.1:8099:8080"]
        )
        self.assertEqual(
            data["secrets"]["live_env"]["file"],
            "${NEXMATE_LIVE_ENV_FILE:-/home/nexmate/nexmate-live/.env}",
        )
        self.assertEqual(data["services"]["create-site"]["secrets"], ["live_env"])
        self.assertNotIn("environment", data["services"]["create-site"])


if __name__ == "__main__":
    unittest.main()
