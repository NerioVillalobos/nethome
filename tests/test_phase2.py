"""Phase 2 tests use mock Cast sessions and in-process HTTP only."""

from contextlib import contextmanager
from io import StringIO
from contextlib import redirect_stdout
from secrets import token_urlsafe
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient

from nerhome.api import create_app
from nerhome.cli import main
from nerhome.config import ConfigurationError, Settings
from nerhome.controller import DeviceStatus, DeviceUnavailable, get_status
from nerhome.discovery import DiscoveryReport


class ControllerTests(unittest.TestCase):
    def setUp(self):
        self.device = SimpleNamespace(model_name="Nest Mini", friendly_name="demo")
        self.browser = SimpleNamespace(devices={1: self.device}, zc=None)
        self.cast = Mock()
        self.cast.status = SimpleNamespace(
            volume_level=0.37, volume_muted=False, app_id="demo-app",
            namespaces=["urn:x-cast:com.google.cast.media"],
        )
        self.cast.media_controller.update_status.side_effect = (
            lambda *, callback_function: callback_function(
                True, {"status": [{"playerState": "PLAYING", "title": "not exported"}]}
            )
        )

        @contextmanager
        def browse(settings):
            yield self.browser

        self.addCleanup(patch.stopall)
        patch("nerhome.controller.browsing", side_effect=browse).start()
        self.connect = patch(
            "pychromecast.get_chromecast_from_cast_info", return_value=self.cast
        ).start()

    def test_status_and_cleanup(self):
        status = get_status(Settings())
        self.assertEqual(status, DeviceStatus(True, 37, False, True, "PLAYING"))
        self.cast.wait.assert_called_once_with(timeout=8)
        self.cast.disconnect.assert_called_once_with(timeout=8)
        self.cast.set_volume.assert_not_called()
        self.cast.play_media.assert_not_called()
        self.cast.media_controller.play_media.assert_not_called()

    def test_unknown_media_no_channel(self):
        self.cast.status.namespaces = []
        self.assertEqual(get_status(Settings()).playback_state, "UNKNOWN")
        self.cast.media_controller.update_status.assert_not_called()

    def test_media_failure_preserves_receiver_status(self):
        self.cast.media_controller.update_status.side_effect = RuntimeError("private")
        result = get_status(Settings())
        self.assertEqual(result.playback_state, "UNKNOWN")
        self.assertEqual(result.volume_percent, 37)

    def test_no_match_and_ambiguous_do_not_connect(self):
        for devices in ({}, {1: self.device, 2: self.device}):
            self.browser.devices = devices
            with self.assertRaises(DeviceUnavailable):
                get_status(Settings())
        self.connect.assert_not_called()

    def test_failed_wait_disconnects(self):
        self.cast.wait.side_effect = TimeoutError("private")
        with self.assertRaises(TimeoutError):
            get_status(Settings())
        self.cast.disconnect.assert_called_once_with(timeout=8)


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.token = token_urlsafe(32)
        self.settings = Settings(api_token=self.token)
        self.client = TestClient(create_app(self.settings))
        self.headers = {"Authorization": "Bearer " + self.token}
        self.addCleanup(self.client.close)

    def test_invalid_config(self):
        for token in (None, "short", "x" * 32 + " "):
            with self.assertRaises(ConfigurationError):
                create_app(Settings(api_token=token))

    @patch("nerhome.api.get_status")
    def test_auth_required_before_device_access(self, query):
        for headers in ({}, {"Authorization": "Bearer wrong"}):
            self.assertEqual(self.client.get("/v1/status", headers=headers).status_code, 401)
        query.assert_not_called()

    @patch("nerhome.api.get_status", return_value=DeviceStatus(True, 37, False, True, "PLAYING"))
    def test_status(self, query):
        r = self.client.get("/v1/status", headers=self.headers)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["volume_percent"], 37)
        self.assertEqual(r.headers["cache-control"], "no-store")
        self.assertNotIn(self.token, r.text)

    @patch("nerhome.api.discover", return_value=DiscoveryReport(3, 1))
    def test_discover(self, query):
        r = self.client.get("/v1/discover", headers=self.headers)
        self.assertEqual(r.json(), {"cast_devices_seen": 3, "nest_minis_found": 1})

    @patch("nerhome.api.get_status", side_effect=RuntimeError("private diagnostic"))
    def test_redacted_service_error(self, query):
        r = self.client.get("/v1/status", headers=self.headers)
        self.assertEqual(r.status_code, 503)
        self.assertNotIn("private diagnostic", r.text)

    @patch("nerhome.api.get_status", side_effect=DeviceUnavailable("No matching Nest Mini found."))
    def test_unavailable(self, query):
        r = self.client.get("/v1/status", headers=self.headers)
        self.assertEqual(r.status_code, 409)

    def test_mutations_disabled_and_schema_authenticated(self):
        self.assertEqual(self.client.get("/openapi.json").status_code, 401)
        schema = self.client.get("/openapi.json", headers=self.headers).json()
        self.assertTrue({"/health", "/v1/discover", "/v1/status", "/v1/volume", "/v1/mute"} <= set(schema["paths"]))
        self.assertEqual(self.client.post("/v1/volume", headers=self.headers, json={"percent": 30}).status_code, 403)
        self.assertEqual(self.client.post("/v1/status", headers=self.headers).status_code, 405)

    @patch("uvicorn.run")
    def test_serve_loopback_only(self, run):
        from nerhome.api import serve
        serve(self.settings)
        self.assertEqual(run.call_args.kwargs["host"], "127.0.0.1")
        self.assertFalse(run.call_args.kwargs["proxy_headers"])
        self.assertFalse(run.call_args.kwargs["access_log"])


class CliStatusTests(unittest.TestCase):
    @patch("nerhome.cli.Settings.from_env", return_value=Settings())
    @patch("nerhome.cli.get_status", return_value=DeviceStatus(True, 15, False, False, "UNKNOWN"))
    def test_cli_status(self, query, settings):
        with redirect_stdout(StringIO()) as output:
            self.assertEqual(main(["status"]), 0)
        self.assertIn('"volume_percent": 15', output.getvalue())
        query.assert_called_once_with(Settings())


if __name__ == "__main__":
    unittest.main()
