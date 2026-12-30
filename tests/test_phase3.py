"""All phase 3 writes are tested on mock receivers only."""

from contextlib import contextmanager, redirect_stdout
from io import StringIO
from pathlib import Path
from secrets import token_urlsafe
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient

from nerhome.api import create_app
from nerhome.cli import main
from nerhome.config import ConfigurationError, Settings
from nerhome.control import (
    ControlDisabled, ControlResult, ControlUnconfirmed, VolumeTestResult,
    media_command, set_muted, set_volume, test_volume as reversible_test,
)
from nerhome.controller import DeviceUnavailable, MEDIA_NAMESPACE


class ConfigTests(unittest.TestCase):
    def test_default_and_explicit_control(self):
        file = Path("nonexistent-test-env")
        self.assertFalse(Settings.from_env({}, file).allow_device_control)
        self.assertTrue(Settings.from_env({"NERHOME_ALLOW_DEVICE_CONTROL": "true"}, file).allow_device_control)
        with self.assertRaises(ConfigurationError):
            Settings.from_env({"NERHOME_ALLOW_DEVICE_CONTROL": "maybe"}, file)


class ControlTests(unittest.TestCase):
    def setUp(self):
        self.level = .5
        self.muted = False
        self.state = "PLAYING"
        self.cast = Mock()
        self.cast.status = SimpleNamespace(namespaces=[MEDIA_NAMESPACE])
        self.cast.media_controller.status.media_session_id = 7

        def receiver_reply(*, callback_function):
            callback_function(True, {"status": {"volume": {"level": self.level, "muted": self.muted}}})

        self.cast.socket_client.receiver_controller.update_status.side_effect = receiver_reply
        self.cast.set_volume.side_effect = lambda level, **kwargs: setattr(self, "level", level)
        self.cast.set_volume_muted.side_effect = lambda muted, **kwargs: setattr(self, "muted", muted)

        def media_reply(*, callback_function):
            entries = [] if self.state == "STOPPED" else [{"mediaSessionId": 7, "playerState": self.state}]
            callback_function(True, {"status": entries})

        self.cast.media_controller.update_status.side_effect = media_reply
        self.cast.media_controller.pause.side_effect = lambda **kwargs: setattr(self, "state", "PAUSED")
        self.cast.media_controller.play.side_effect = lambda **kwargs: setattr(self, "state", "PLAYING")
        self.cast.media_controller.stop.side_effect = lambda **kwargs: setattr(self, "state", "STOPPED")

        @contextmanager
        def session(settings):
            yield self.cast

        self.session = patch("nerhome.control.receiver_session", side_effect=session).start()
        self.addCleanup(patch.stopall)
        self.enabled = Settings(allow_device_control=True)

    def test_all_mutations_disabled_before_connection(self):
        for operation, args in ((set_volume, (30,)), (set_muted, (True,)),
                                (media_command, ("stop",)), (reversible_test, (30,))):
            with self.subTest(operation=operation.__name__), self.assertRaises(ControlDisabled):
                operation(Settings(), *args)
        self.session.assert_not_called()

    def test_invalid_volume_before_connection(self):
        for value in (-1, 101, True, 30.5, "30"):
            with self.assertRaises(ValueError):
                set_volume(self.enabled, value)
        self.session.assert_not_called()

    def test_volume_verified(self):
        result = set_volume(self.enabled, 30)
        self.assertEqual(result, ControlResult("set-volume", True, True, 30, False))
        self.cast.set_volume.assert_called_once_with(.3, timeout=8)

    def test_mute_and_unmute_verified(self):
        self.assertTrue(set_muted(self.enabled, True).muted)
        self.assertFalse(set_muted(self.enabled, False).muted)

    def test_reversible_volume(self):
        self.assertEqual(reversible_test(self.enabled, 30), VolumeTestResult(50, 30, 50, True))
        self.assertEqual(self.level, .5)
        self.assertEqual(self.cast.set_volume.call_count, 2)
        self.cast.set_volume.assert_called_with(.5, timeout=8)

    def test_reversible_does_not_increase(self):
        with self.assertRaises(DeviceUnavailable):
            reversible_test(self.enabled, 60)
        self.cast.set_volume.assert_not_called()

    def test_restore_after_initial_failure(self):
        def fail_once(level, **kwargs):
            self.level = level
            if level == .3:
                raise TimeoutError("private diagnostic")
        self.cast.set_volume.side_effect = fail_once
        with self.assertRaises(ControlUnconfirmed):
            reversible_test(self.enabled, 30)
        self.assertEqual(self.level, .5)

    def test_restore_failure_warns(self):
        def fail_restore(level, **kwargs):
            if level == .5:
                raise TimeoutError("private diagnostic")
            self.level = level
        self.cast.set_volume.side_effect = fail_restore
        with self.assertRaisesRegex(ControlUnconfirmed, "restoration could not be confirmed"):
            reversible_test(self.enabled, 30)

    def test_test_does_not_claim_success_on_unconfirmed_readback(self):
        self.cast.set_volume.side_effect = None
        with self.assertRaises(ControlUnconfirmed):
            set_volume(self.enabled, 30)

    def test_existing_media_pause_resume_stop(self):
        self.assertTrue(media_command(self.enabled, "pause").verified)
        self.assertTrue(media_command(self.enabled, "resume").verified)
        self.assertTrue(media_command(self.enabled, "stop").verified)
        self.cast.play_media.assert_not_called()
        self.cast.media_controller.play_media.assert_not_called()

    def test_no_media_no_commands(self):
        self.cast.status.namespaces = []
        with self.assertRaises(DeviceUnavailable):
            media_command(self.enabled, "pause")
        self.cast.media_controller.pause.assert_not_called()

    def test_resume_requires_paused_session(self):
        with self.assertRaises(DeviceUnavailable):
            media_command(self.enabled, "resume")
        self.cast.media_controller.play.assert_not_called()

    def test_media_ack_without_state_confirmation(self):
        self.cast.media_controller.pause.side_effect = None
        r = media_command(self.enabled, "pause")
        self.assertTrue(r.command_acknowledged)
        self.assertFalse(r.verified)

    def test_changed_media_session_rejected(self):
        self.cast.media_controller.status.media_session_id = 8
        with self.assertRaises(DeviceUnavailable):
            media_command(self.enabled, "stop")
        self.cast.media_controller.stop.assert_not_called()


class ApiControlTests(unittest.TestCase):
    def setUp(self):
        self.token = token_urlsafe(32)
        self.headers = {"Authorization": "Bearer " + self.token}
        self.enabled = TestClient(create_app(Settings(api_token=self.token, allow_device_control=True)))
        self.disabled = TestClient(create_app(Settings(api_token=self.token)))
        self.addCleanup(self.enabled.close)
        self.addCleanup(self.disabled.close)

    @patch("nerhome.api.set_volume")
    def test_disabled_and_unauthenticated_never_dispatch(self, write):
        self.assertEqual(self.disabled.post("/v1/volume", headers=self.headers,
                                           json={"percent": 30}).status_code, 403)
        self.assertEqual(self.enabled.post("/v1/volume", json={"percent": 30}).status_code, 401)
        write.assert_not_called()

    @patch("nerhome.api.set_volume", return_value=ControlResult("set-volume", True, True, 30, False))
    def test_enabled_endpoint(self, write):
        result = self.enabled.post("/v1/volume", headers=self.headers, json={"percent": 30})
        self.assertEqual(result.status_code, 200)
        self.assertTrue(result.json()["verified"])
        write.assert_called_once()

    @patch("nerhome.api.set_volume")
    def test_strict_input_and_redacted_validation(self, write):
        for value in (-1, 101, True, "30", 30.5):
            result = self.enabled.post("/v1/volume", headers=self.headers, json={"percent": value})
            self.assertEqual(result.status_code, 422)
            self.assertEqual(result.json(), {"detail": "Invalid request body."})
        write.assert_not_called()


class CliControlTests(unittest.TestCase):
    @patch("nerhome.cli.Settings.from_env", return_value=Settings(allow_device_control=True))
    @patch("nerhome.cli.test_volume", return_value=VolumeTestResult(50, 30, 50, True))
    def test_cli_reversible(self, run, settings):
        with redirect_stdout(StringIO()) as output:
            self.assertEqual(main(["test-volume", "30"]), 0)
        self.assertIn('"restored": true', output.getvalue())
        run.assert_called_once_with(Settings(allow_device_control=True), 30)


if __name__ == "__main__":
    unittest.main()
