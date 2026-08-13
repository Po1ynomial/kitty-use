import json
import os
import signal
import tempfile
import unittest
from argparse import Namespace
from unittest.mock import Mock, patch

from kitty_use.errors import CliError
from kitty_use.panel import start_daemon, start_panel_terminal, stop_daemon
from kitty_use.state import ensure_runtime_dir, load_state, open_runtime_log, runtime_dir, save_state


class RuntimePermissionsTests(unittest.TestCase):
    def test_runtime_state_and_log_are_private(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            with patch.dict(os.environ, {"XDG_RUNTIME_DIR": temporary}, clear=False):
                runtime = ensure_runtime_dir()
                runtime.chmod(0o755)
                ensure_runtime_dir()
                save_state(
                    {
                        "pid": 1234,
                        "socket": "unix:/tmp/test-kitty.sock",
                        "started_at": 42.5,
                    }
                )
                with open_runtime_log() as log_file:
                    log_file.write(b"private log")

                self.assertEqual(runtime.stat().st_mode & 0o777, 0o700)
                self.assertEqual((runtime / "state.json").stat().st_mode & 0o777, 0o600)
                self.assertEqual((runtime / "kitty.log").stat().st_mode & 0o777, 0o600)


class LegacyStateTests(unittest.TestCase):
    def test_invalid_schema_two_identity_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            with patch.dict(os.environ, {"XDG_RUNTIME_DIR": temporary}, clear=False):
                runtime_dir().mkdir(parents=True)
                (runtime_dir() / "state.json").write_text(
                    json.dumps(
                        {
                            "schema_version": 2,
                            "pid": "not-an-integer",
                            "socket": "unix:/tmp/legacy-kitty.sock",
                            "started_at": 42.5,
                        }
                    )
                )

                with self.assertRaisesRegex(CliError, "pid: expected integer"):
                    load_state()

    def test_load_state_migrates_schema_two_runtime_identity(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            with patch.dict(os.environ, {"XDG_RUNTIME_DIR": temporary}, clear=False):
                runtime_dir().mkdir(parents=True)
                (runtime_dir() / "state.json").write_text(
                    json.dumps(
                        {
                            "schema_version": 2,
                            "pid": 1234,
                            "socket": "unix:/tmp/legacy-kitty.sock",
                            "started_at": 42.5,
                            "backend": "panel",
                            "initial_columns": 80,
                        }
                    )
                )

                self.assertEqual(
                    load_state(),
                    {
                        "schema_version": 3,
                        "pid": 1234,
                        "socket": "unix:/tmp/legacy-kitty.sock",
                        "started_at": 42.5,
                    },
                )

    def test_stop_uses_migrated_schema_two_socket_and_pid(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            with patch.dict(os.environ, {"XDG_RUNTIME_DIR": temporary}, clear=False):
                runtime_dir().mkdir(parents=True)
                (runtime_dir() / "state.json").write_text(
                    json.dumps(
                        {
                            "schema_version": 2,
                            "pid": 1234,
                            "socket": "unix:/tmp/legacy-kitty.sock",
                            "started_at": 42.5,
                            "backend": "panel",
                        }
                    )
                )
                with (
                    patch("kitty_use.panel.controller_running", return_value=True),
                    patch("kitty_use.panel.kitty_to") as kitty_to,
                    patch("kitty_use.panel.os.kill") as kill,
                ):
                    stop_daemon(Namespace(), quiet=True)

                kitty_to.assert_called_once_with(
                    "unix:/tmp/legacy-kitty.sock",
                    ["close-window", "--match", "all", "--ignore-no-match"],
                    check=False,
                )
                kill.assert_called_once_with(1234, signal.SIGTERM)
                self.assertFalse(runtime_dir().exists())


class FailedStartCleanupTests(unittest.TestCase):
    def test_post_launch_failure_terminates_process_and_cleans_runtime(self) -> None:
        process = Mock(pid=4321)
        process.poll.return_value = None
        process.wait.return_value = 0
        args = Namespace(rows=12, cols=40, config=None, isolated=True, shell="/bin/sh", cwd=".")

        with tempfile.TemporaryDirectory() as temporary:
            with patch.dict(os.environ, {"XDG_RUNTIME_DIR": temporary}, clear=False):
                runtime_dir().mkdir(parents=True)
                log = runtime_dir() / "kitty.log"
                with (
                    patch("kitty_use.panel.require_tool"),
                    patch("kitty_use.panel.prepare_socket", return_value="unix:/tmp/test-kitty.sock"),
                    patch("kitty_use.panel.open_runtime_log", side_effect=lambda: log.open("wb")),
                    patch("kitty_use.panel.subprocess.Popen", return_value=process),
                    patch("kitty_use.panel.wait_for_kitty", side_effect=CliError("startup failed")),
                    patch("kitty_use.panel.kitty_to"),
                    patch("kitty_use.panel.os.killpg") as killpg,
                ):
                    with self.assertRaisesRegex(CliError, "startup failed"):
                        start_panel_terminal(args)

                killpg.assert_called_once_with(4321, signal.SIGTERM)
                process.wait.assert_called_once_with(timeout=2)
                self.assertFalse(runtime_dir().exists())

    def test_state_save_failure_cleans_started_process(self) -> None:
        args = Namespace(restart=False, visible=False, json=False)
        state = {
            "pid": 4321,
            "socket": "unix:/tmp/test-kitty.sock",
            "started_at": 42.5,
        }
        with (
            patch("kitty_use.panel.load_state", return_value={}),
            patch("kitty_use.panel.controller_running", return_value=False),
            patch("kitty_use.panel.start_panel_terminal", return_value=state),
            patch("kitty_use.panel.save_state", side_effect=OSError("disk full")),
            patch("kitty_use.panel.cleanup_failed_start") as cleanup,
        ):
            with self.assertRaisesRegex(CliError, "Cannot save Kitty runtime state: disk full"):
                start_daemon(args)

        cleanup.assert_called_once_with("unix:/tmp/test-kitty.sock", pid=4321)


if __name__ == "__main__":
    unittest.main()
