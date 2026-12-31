"""Run with python3 -m unittest discover -s tests -v. No display, root or network needed."""

import hashlib
import io
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import SkyOS as sky


class PackageTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.log = self.root / "packages.log"
        patcher = patch.object(sky, "_pending_apt", None)
        patcher.start()
        self.addCleanup(patcher.stop)

    def simulate(self, answers, names=("firefox-esr",), indexed=True, confirm=None):
        def run(cmd, **kwargs):
            self.assertNotIn("shell", kwargs)
            self.assertIs(kwargs["stdin"], subprocess.DEVNULL)
            code, msg = next(results)
            kwargs["stdout"].write(msg.encode("utf-8"))
            kwargs["stdout"].flush()
            return Mock(wait=Mock(return_value=code))

        results = iter(answers)
        with patch.object(sky.subprocess, "Popen", side_effect=run) as launch, \
                patch.object(Path, "is_file", return_value=True), \
                patch.object(Path, "glob", return_value=["index"] if indexed else []):
            self.launch = launch
            sky.run_apt(list(names), log=self.log, confirm_live=confirm)
        return [call.args[0] for call in launch.call_args_list]

    def test_stale_index_retry_checks_full_output(self):
        commands = self.simulate([(100, "E: Failed to fetch source · 404\nE: Some archives failed"),
                                  (0, "OK"), (0, "OK")])
        self.assertEqual(len(commands), 3)
        self.assertEqual(commands[1][-1], "update")
        self.assertEqual(commands[0], commands[2])
        self.assertIn("--no-remove", commands[0])
        self.assertIn("404", self.log.read_text(encoding="utf-8"))

    def test_unavailable_group_does_not_block_browser(self):
        missing = (100, "E: Unable to locate package python3-opencv")
        ok = subprocess.CompletedProcess([], 0, b"", b"")
        bad = subprocess.CompletedProcess([], 100, b"", b"missing")
        with patch.object(sky.subprocess, "run", side_effect=[ok, bad]):
            commands = self.simulate([missing, (0, "OK"), missing, (0, "OK")],
                                     ("firefox-esr", "python3-opencv"))
        self.assertEqual(commands[-1][-1], "firefox-esr")
        self.assertNotIn("python3-opencv", commands[-1])

    def test_no_retry_after_refusal_busy_or_full_disk(self):
        for code, output, reason in [(126, "", "отменена"), (127, "", "Polkit"),
                                     (100, "E: Could not get lock", "занят"),
                                     (100, "No space left on device", "места")]:
            with self.subTest(code=code, output=output), self.assertRaisesRegex(ValueError, reason):
                self.simulate([(code, output)])
            self.assertEqual(self.launch.call_count, 1)
            self.assertFalse(sky.APT_LOCK.locked())

    def test_manager_contention_returns_immediately(self):
        with sky.APT_LOCK, self.assertRaisesRegex(ValueError, "занят"):
            self.simulate([])
        self.launch.assert_not_called()

    def test_no_sudo_without_explicit_live_consent(self):
        with self.assertRaisesRegex(ValueError, "отменена"):
            self.simulate([], confirm=lambda: False)
        self.launch.assert_not_called()
        commands = self.simulate([(0, "ok")])
        self.assertEqual(commands[0][:3], ["/usr/bin/pkexec", "--disable-internal-agent", "/usr/bin/apt-get"])

    def test_timeout_does_not_kill_dpkg_or_launch_a_second_installer(self):
        proc = Mock()
        proc.wait.side_effect = subprocess.TimeoutExpired(["apt-get"], 3)
        proc.poll.return_value = None
        with patch.object(sky.subprocess, "Popen", return_value=proc), \
                patch.object(sky.time, "monotonic", side_effect=[0, 100]):
            with self.assertRaises(TimeoutError):
                sky.apt_command(["apt-get", "install", "test"], self.log)
        proc.kill.assert_not_called()
        proc.terminate.assert_not_called()
        with self.assertRaisesRegex(ValueError, "занят"):
            self.simulate([])
        self.launch.assert_not_called()

    def test_offline_local_install_skips_refresh(self):
        local = self.root / "local.deb"
        commands = self.simulate([(0, "")], (str(local),), indexed=False, confirm=lambda: True)
        self.assertEqual(len(commands), 1)
        self.assertEqual(commands[0][:3], ["/usr/bin/sudo", "-n", "--"])
        self.assertEqual(commands[0][-2:], ["install", str(local)])

    def test_network_fallback_when_nm_is_inconclusive(self):
        for response in ("connected:limited", "connected:unknown", "disconnected:unknown"):
            with patch.object(sky.shutil, "which", return_value="/usr/bin/nmcli"), \
                    patch.object(sky.subprocess, "run", side_effect=[
                        subprocess.CompletedProcess([], 0, response, ""), subprocess.CompletedProcess([], 0)]) as run:
                self.assertTrue(sky.network_ready())
                self.assertTrue(all(call.kwargs["timeout"] <= 7 for call in run.call_args_list))

    def test_dns_deadline_and_corrupt_file_fallback(self):
        payload = b"expected"
        digest = hashlib.sha256(payload).hexdigest()
        (self.root / "test.deb").write_bytes(b"corrupt")
        with patch.object(sky, "__file__", str(self.root / "SkyOS.py")), \
                patch.object(sky, "fetch_bytes", side_effect=[TimeoutError(), payload]) as network:
            self.assertEqual(sky.package_bytes("test.deb", digest, 64), payload)
            self.assertEqual(network.call_count, 2)
        with patch.object(sky, "fetch_bytes") as network:
            with self.assertRaises(ValueError):
                sky.package_bytes("test.deb", digest, 64, local=self.root / "test.deb")
            network.assert_not_called()

    def test_reject_partial_or_oversized_downloads(self):
        for n in (1, 5, 65):
            stream = io.BytesIO(b"abc")
            stream.headers = {"Content-Length": str(n)}
            stream.status = 200
            with patch.object(sky.urllib.request, "build_opener") as opener:
                opener.return_value.open.return_value = stream
                with self.assertRaises(ValueError):
                    sky.copy_download("https://example.org", io.BytesIO(), 64)

    def test_staged_debs_match_expected_hashes(self):
        for name, sha in [(sky.STASYA_PACKAGE, sky.STASYA_SHA256),
                          (sky.SKYLAUNCHER_PACKAGE, sky.SKYLAUNCHER_SHA256)]:
            data = sky.package_bytes(name, sha, 4 * 1024**2, local=Path(sky.__file__).with_name(name))
            self.assertTrue(data.startswith(b"!<arch>\n"))

    def test_reject_copy_to_descendant_and_escaping_archive(self):
        subdir = self.root / "nested"
        subdir.mkdir()
        with self.assertRaises(ValueError):
            sky.transfer_file(self.root, subdir, "copy")
        with zipfile.ZipFile(io.BytesIO(), "w") as archive:
            archive.writestr("../escaped", "no")
            with self.assertRaises(ValueError):
                sky.extract_archive(archive, subdir)


if __name__ == "__main__":
    unittest.main()
