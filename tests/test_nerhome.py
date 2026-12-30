"""Offline tests: no real Cast or network discovery."""

from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from ipaddress import IPv4Address
import json
import logging
from pathlib import Path
from tempfile import TemporaryDirectory
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from nerhome.cli import main
from nerhome.config import ConfigurationError, Settings
from nerhome.discovery import DiscoveryReport, discover, summarize


class ConfigurationTests(unittest.TestCase):
    def test_defaults(self):
        settings = Settings.from_env({}, Path("nonexistent-test-env"))
        self.assertEqual(settings, Settings())

    def test_dotenv_and_environment_precedence(self):
        with TemporaryDirectory() as directory:
            env_file = Path(directory) / ".env"
            env_file.write_text(
                "NERHOME_DEVICE_NAME=demo-speaker\nNERHOME_DISCOVERY_TIMEOUT=3\n",
                encoding="utf-8",
            )
            settings = Settings.from_env({"NERHOME_DISCOVERY_TIMEOUT": "9"}, env_file)
        self.assertEqual(settings.device_name, "demo-speaker")
        self.assertEqual(settings.discovery_timeout, 9)
        self.assertNotIn("demo-speaker", repr(settings))

    def test_private_host(self):
        host = str(IPv4Address(bytes([10, 0, 0, 42])))
        settings = Settings.from_env({"NERHOME_DEVICE_HOST": host}, Path("missing"))
        self.assertEqual(settings.device_host, host)
        self.assertNotIn(host, repr(settings))

    def test_public_host_and_hostname_rejected_without_echo(self):
        for host in (str(IPv4Address(bytes([8, 8, 8, 8]))), "example.invalid"):
            with self.subTest(host=host):
                with self.assertRaises(ConfigurationError) as error:
                    Settings.from_env({"NERHOME_DEVICE_HOST": host}, Path("missing"))
                self.assertNotIn(host, str(error.exception))

    def test_timeout_validation(self):
        for value in ("", "bad", "0", "31"):
            with self.subTest(value=value), self.assertRaises(ConfigurationError):
                Settings.from_env({"NERHOME_DISCOVERY_TIMEOUT": value}, Path("missing"))


class DiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.devices = [
            SimpleNamespace(model_name="Nest Mini", friendly_name="demo-speaker"),
            SimpleNamespace(model_name="Google Nest Mini", friendly_name="other"),
            SimpleNamespace(model_name="Google Home Mini", friendly_name="legacy"),
            SimpleNamespace(model_name=None, friendly_name=None),
        ]
        self.module = ModuleType("pychromecast.discovery")
        self.module.CastBrowser = Mock()
        self.module.SimpleCastListener = Mock()
        self.module.create_zeroconf = Mock()
        self.browser = self.module.CastBrowser.return_value
        self.browser.devices = dict(enumerate(self.devices))
        self.package = ModuleType("pychromecast")

    def test_summary_filters_and_redacts(self):
        self.assertEqual(summarize(self.devices, None), DiscoveryReport(4, 2))
        report = summarize(self.devices, "DEMO-SPEAKER")
        self.assertEqual(report, DiscoveryReport(4, 1))
        self.assertNotIn("demo-speaker", repr(report))
        self.assertEqual(summarize([], None), DiscoveryReport(0, 0))

    def test_discovery_uses_only_browser_lifecycle(self):
        with patch.dict("sys.modules", {
            "pychromecast": self.package, "pychromecast.discovery": self.module,
        }), patch("nerhome.discovery.sleep") as wait:
            self.assertEqual(discover(Settings()), DiscoveryReport(4, 2))
        wait.assert_called_once_with(5)
        self.module.create_zeroconf.assert_called_once_with()
        self.module.CastBrowser.assert_called_once_with(
            self.module.SimpleCastListener.return_value,
            self.module.create_zeroconf.return_value,
            known_hosts=None,
        )
        self.assertEqual([call[0] for call in self.browser.method_calls],
                         ["start_discovery", "stop_discovery"])

    def test_known_host_disables_mdns(self):
        host = str(IPv4Address(bytes([10, 0, 0, 42])))
        with patch.dict("sys.modules", {
            "pychromecast": self.package, "pychromecast.discovery": self.module,
        }), patch("nerhome.discovery.sleep"):
            discover(Settings(device_host=host))
        self.module.create_zeroconf.assert_not_called()
        self.module.CastBrowser.assert_called_once_with(
            self.module.SimpleCastListener.return_value, None, known_hosts=[host],
        )

    def test_cleanup_on_startup_failure(self):
        self.browser.start_discovery.side_effect = OSError("unavailable")
        self.browser.stop_discovery.side_effect = RuntimeError("not started")
        with patch.dict("sys.modules", {
            "pychromecast": self.package, "pychromecast.discovery": self.module,
        }):
            with self.assertRaises(OSError):
                discover(Settings())
        self.browser.stop_discovery.assert_called_once_with()
        self.module.create_zeroconf.return_value.close.assert_called_once_with()

    def test_cleanup_on_interrupt(self):
        with patch.dict("sys.modules", {
            "pychromecast": self.package, "pychromecast.discovery": self.module,
        }), patch("nerhome.discovery.sleep", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                discover(Settings())
        self.browser.stop_discovery.assert_called_once_with()


class CliTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(logging.disable, logging.root.manager.disable)

    @patch("nerhome.cli.Settings.from_env", return_value=Settings())
    @patch("nerhome.cli.discover", return_value=DiscoveryReport(2, 1))
    def test_safe_json_output(self, run, settings):
        with redirect_stdout(StringIO()) as stdout:
            self.assertEqual(main(["discover"]), 0)
        self.assertEqual(json.loads(stdout.getvalue()), {
            "cast_devices_seen": 2, "nest_minis_found": 1,
        })
        run.assert_called_once_with(Settings())

    @patch("nerhome.cli.Settings.from_env", return_value=Settings())
    @patch("nerhome.cli.discover", side_effect=RuntimeError("private diagnostics"))
    def test_error_redaction(self, run, settings):
        with redirect_stderr(StringIO()) as stderr:
            self.assertEqual(main(["discover"]), 1)
        self.assertNotIn("private diagnostics", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
