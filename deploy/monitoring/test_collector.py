import subprocess
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path
from unittest.mock import MagicMock, patch

from collect import collect, docker, output_lock, publish_textfile, run, watch_supervisor, wss_probe
from supervise import supervise


class CollectorTests(unittest.TestCase):
    def test_snapshot_retries_sharing_violation(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "adify.prom"
            target.write_bytes(b"old\n")
            replace = Path.replace
            attempts = 0

            def briefly_locked(source, destination):
                nonlocal attempts
                attempts += 1
                if attempts == 1:
                    raise PermissionError("sharing violation")
                return replace(source, destination)

            with patch.object(Path, "replace", briefly_locked), patch("collect.time.sleep"):
                publish_textfile(target, b"new\n")
            self.assertEqual(target.read_bytes(), b"new\n")
            self.assertEqual(attempts, 2)

    def test_second_writer_cannot_acquire_lock(self):
        with tempfile.TemporaryDirectory() as directory:
            lock = Path(directory) / ".collector.lock"
            with output_lock(lock), self.assertRaises(SystemExit), output_lock(lock):
                self.fail("a second publisher acquired the lock")
            with output_lock(lock):
                self.assertTrue(lock.exists())

    def test_docker_timeout_returns_missing_observation(self):
        with patch(
            "collect.subprocess.run", side_effect=subprocess.TimeoutExpired("docker", 6)
        ) as run:
            self.assertIsNone(docker("stats"))
        self.assertEqual(run.call_args.kwargs["timeout"], 6)

    def test_worker_exits_when_supervisor_pipe_closes(self):
        pipe = MagicMock()
        pipe.buffer.read.return_value = b""
        with patch("collect.sys.stdin", pipe), patch("collect.os._exit") as exit_process:
            watch_supervisor()
        pipe.buffer.read.assert_called_once_with(1)
        exit_process.assert_called_once_with(1)

    def test_next_sampling_cycle_runs_after_persistent_write_error(self):
        with tempfile.TemporaryDirectory() as directory:
            args = Namespace(
                output=Path(directory),
                project="fixture",
                origin="https://localhost",
                r2_enabled=False,
                once=False,
                supervised=False,
            )
            with (
                patch("collect.logging.basicConfig"),
                patch("collect.RotatingFileHandler"),
                patch("collect.Thread"),
                patch("collect.collect", return_value=["test_sample 1"]) as sample,
                patch("collect.publish_textfile", side_effect=[PermissionError(), None]),
                patch("collect.journal_sample"),
                patch("collect.time.sleep", side_effect=[None, KeyboardInterrupt]),
                self.assertRaises(KeyboardInterrupt),
            ):
                run(args, MagicMock())
            self.assertEqual(sample.call_count, 2)

    def test_wss_headers_use_a_total_read_deadline(self):
        tls = MagicMock()
        socket = tls.wrap_socket.return_value.__enter__.return_value
        socket.recv.return_value = b"HTTP/1.1 "
        with (
            patch("collect.socket.create_connection"),
            patch("collect.time.monotonic", side_effect=[0, 0, 5]),
        ):
            self.assertFalse(wss_probe("https://localhost:8443", tls))
        socket.recv.assert_called_once_with(4096)

    def test_unavailable_dependencies_do_not_discard_valid_http_metrics(self):
        def commands(*args):
            if args[0] == "ps":
                containers = ["fixture-backend-1", "fixture-postgres-1"]
                if "-a" in args:
                    containers.append("fixture-redis-1")
                return "\n".join(containers)
            if args[:2] == ("exec", "fixture-backend-1"):
                return 'adify_http_requests_total{status_class="2xx"} 7'
            return None

        with (
            tempfile.TemporaryDirectory() as directory,
            patch("collect.docker", side_effect=commands),
            patch("collect.wss_probe", return_value=False),
        ):
            samples = collect("fixture", "https://localhost", MagicMock(), Path(directory))
        self.assertIn('adify_http_requests_total{status_class="2xx"} 7', samples)
        self.assertIn('adify_dependency_up{component="postgresql"} 0', samples)
        self.assertIn('adify_dependency_up{component="redis"} 0', samples)
        self.assertIn('adify_dependency_up{component="socketio_wss"} 0', samples)
        self.assertFalse(any('component="seaweedfs"' in sample for sample in samples))

    def test_supervisor_restarts_exited_and_hung_workers(self):
        with tempfile.TemporaryDirectory() as directory:
            missing = Path(directory) / "adify.prom"
            exited, hung, replacement = (MagicMock() for _ in range(3))
            for worker in (exited, hung, replacement):
                worker.__enter__.return_value = worker
            exited.poll.return_value = 1
            hung.poll.return_value = None
            replacement.poll.return_value = 0
            with (
                patch(
                    "supervise.subprocess.Popen",
                    side_effect=[exited, hung, replacement, KeyboardInterrupt],
                ) as start,
                patch("supervise.time.monotonic", side_effect=[0, 0, 126, 130]),
                patch("supervise.time.sleep"),
                self.assertRaises(KeyboardInterrupt),
            ):
                supervise(["collector"], missing, timeout=125)
            self.assertEqual(start.call_count, 4)
            exited.kill.assert_not_called()
            hung.kill.assert_called_once()
            hung.wait.assert_called_once()


if __name__ == "__main__":
    unittest.main()
