import json
import os
import tempfile
import time
import subprocess
import unittest
from unittest import mock
from pathlib import Path

TEMP_DATA = tempfile.mkdtemp(prefix="smb-ai-tests-")
os.environ["SOCIAL_MUSIC_BEAT_DATA"] = TEMP_DATA

import ia_local


class WorkerLockAcquisitionInterruptionTests(unittest.TestCase):
    def test_model_download_lock_interruption_marks_job_error(self):
        jid = ia_local._job("model")
        with mock.patch.object(ia_local, "_model_operation_lock", side_effect=KeyboardInterrupt("model lock interrupted")):
            with self.assertRaisesRegex(KeyboardInterrupt, "model lock interrupted"):
                ia_local._download_model_worker(jid, "qwen3-4b-q4km")
        self.assertEqual(ia_local.JOBS[jid]["status"], "error")
        self.assertIn("model lock interrupted", ia_local.JOBS[jid]["message"])

    def test_runtime_install_lock_interruption_marks_job_error(self):
        jid = ia_local._job("runtime")
        variant = next(iter(ia_local.RUNTIME_CATALOG))
        with mock.patch.object(ia_local, "_runtime_install_lock", side_effect=KeyboardInterrupt("runtime lock interrupted")):
            with self.assertRaisesRegex(KeyboardInterrupt, "runtime lock interrupted"):
                ia_local._install_runtime_worker(jid, variant)
        self.assertEqual(ia_local.JOBS[jid]["status"], "error")
        self.assertIn("runtime lock interrupted", ia_local.JOBS[jid]["message"])


class AIJobPollingSnapshotTests(unittest.TestCase):
    def test_job_endpoint_returns_detached_snapshot_under_guard(self):
        jid = ia_local._job("snapshot-test")
        request = mock.Mock()
        with mock.patch.object(ia_local, "_guard_local_request"):
            snapshot = ia_local.ai_job(jid, request)
        self.assertEqual(snapshot["id"], jid)
        self.assertIsNot(snapshot, ia_local.JOBS[jid])
        snapshot["status"] = "changed-by-caller"
        self.assertEqual(ia_local.JOBS[jid]["status"], "queued")

    def test_job_endpoint_returns_404_for_missing_job(self):
        request = mock.Mock()
        with mock.patch.object(ia_local, "_guard_local_request"):
            with self.assertRaises(ia_local.HTTPException) as caught:
                ia_local.ai_job("missing-job-id", request)
        self.assertEqual(caught.exception.status_code, 404)


class RuntimeStopEscalationTests(unittest.TestCase):
    def test_stop_runtime_waits_after_kill_escalation(self):
        class StubbornProcess:
            def __init__(self):
                self.terminate_called = False
                self.kill_called = False
                self.wait_calls = 0

            def poll(self):
                return None

            def terminate(self):
                self.terminate_called = True

            def wait(self, timeout=None):
                self.wait_calls += 1
                if self.wait_calls == 1:
                    raise subprocess.TimeoutExpired("llama-server", timeout)
                return 0

            def kill(self):
                self.kill_called = True

        proc = StubbornProcess()
        with mock.patch.multiple(ia_local, PROCESS=proc, ACTIVE_MODEL="test-model", ACTIVE_VARIANT="test-runtime"):
            self.assertTrue(ia_local._stop_runtime())
        self.assertTrue(proc.terminate_called)
        self.assertTrue(proc.kill_called)
        self.assertEqual(proc.wait_calls, 2)
        self.assertIsNone(ia_local.PROCESS)
        self.assertIsNone(ia_local.ACTIVE_MODEL)
        self.assertIsNone(ia_local.ACTIVE_VARIANT)

    def test_stop_runtime_keeps_state_if_kill_wait_times_out(self):
        class NeverStopsProcess:
            def __init__(self):
                self.wait_calls = 0
            def poll(self):
                return None
            def terminate(self):
                pass
            def kill(self):
                pass
            def wait(self, timeout=None):
                self.wait_calls += 1
                raise subprocess.TimeoutExpired("llama-server", timeout)

        proc = NeverStopsProcess()
        with mock.patch.multiple(ia_local, PROCESS=proc, ACTIVE_MODEL="model-stuck", ACTIVE_VARIANT="runtime-stuck"):
            with self.assertRaises(subprocess.TimeoutExpired):
                ia_local._stop_runtime()
            self.assertIs(ia_local.PROCESS, proc)
            self.assertEqual(ia_local.ACTIVE_MODEL, "model-stuck")
            self.assertEqual(ia_local.ACTIVE_VARIANT, "runtime-stuck")
        self.assertEqual(proc.wait_calls, 2)


class RuntimeStatusSnapshotTests(unittest.TestCase):
    def test_status_returns_consistent_locked_runtime_and_job_snapshot(self):
        from starlette.requests import Request
        request = Request({"type": "http", "method": "GET", "headers": [
            (b"host", b"localhost:8002")
        ]})
        class RunningProcess:
            def poll(self):
                return None

        job = {"id": "job-status-snapshot", "status": "downloading", "progress": 42}
        with mock.patch.multiple(
            ia_local, PROCESS=RunningProcess(), ACTIVE_MODEL="model-status",
            ACTIVE_VARIANT="runtime-status", JOBS={"job-status-snapshot": job}
        ), mock.patch.object(ia_local, "_runtime_binary", return_value=None):
            result = ia_local.ai_status(request)
        self.assertTrue(result["runtime_running"])
        self.assertEqual(result["active_model"], "model-status")
        self.assertEqual(result["active_variant"], "runtime-status")
        self.assertEqual(result["jobs"], [job])
        self.assertIsNot(result["jobs"][0], job)

class RuntimeCatalogTests(unittest.TestCase):
    def test_runtime_root_safe_accepts_normal_directory(self):
        root = Path(TEMP_DATA) / "runtime-root-normal"
        root.mkdir(parents=True, exist_ok=True)
        with mock.patch.object(ia_local, "RUNTIME_DIR", root):
            self.assertEqual(ia_local._assert_runtime_root_safe(), root.resolve())

    def test_runtime_root_safe_rejects_symlinked_directory(self):
        root = Path(TEMP_DATA) / "runtime-root-link"
        external = root / "external"
        external.mkdir(parents=True, exist_ok=True)
        linked = root / "runtime"
        try:
            linked.symlink_to(external, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("Directory symlink creation is not available on this platform")
        with mock.patch.object(ia_local, "RUNTIME_DIR", linked):
            with self.assertRaisesRegex(ValueError, "link simbólico"):
                ia_local._assert_runtime_root_safe()

    def test_runtime_install_worker_refuses_symlinked_runtime_root(self):
        root = Path(TEMP_DATA) / "runtime-install-root-link"
        external = root / "external"
        external.mkdir(parents=True, exist_ok=True)
        linked = root / "runtime"
        try:
            linked.symlink_to(external, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("Directory symlink creation is not available on this platform")
        jid = ia_local._job("runtime")
        with mock.patch.object(ia_local, "RUNTIME_DIR", linked), \
             mock.patch.object(ia_local, "_download") as download:
            ia_local._install_runtime_worker(jid, "win-cpu-x64")
        self.assertEqual(ia_local.JOBS[jid]["status"], "error")
        self.assertIn("link simbólico", ia_local.JOBS[jid]["message"])
        download.assert_not_called()

    def test_model_download_worker_refuses_symlinked_models_root(self):
        root = Path(TEMP_DATA) / "model-download-root-link"
        external = root / "external"
        external.mkdir(parents=True, exist_ok=True)
        linked = root / "models"
        try:
            linked.symlink_to(external, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("Directory symlink creation is not available on this platform")
        jid = ia_local._job("model")
        with mock.patch.object(ia_local, "MODELS_DIR", linked), \
             mock.patch.object(ia_local, "_hf_file_digest") as digest:
            ia_local._download_model_worker(jid, "qwen3-4b-q4km")
        self.assertEqual(ia_local.JOBS[jid]["status"], "error")
        self.assertIn("link simbólico", ia_local.JOBS[jid]["message"])
        digest.assert_not_called()

    def test_models_root_safe_accepts_normal_directory(self):
        root = Path(TEMP_DATA) / "models-root-normal"
        root.mkdir(parents=True, exist_ok=True)
        with mock.patch.object(ia_local, "MODELS_DIR", root):
            self.assertEqual(ia_local._assert_models_root_safe(), root.resolve())

    def test_models_root_safe_rejects_symlinked_directory(self):
        root = Path(TEMP_DATA) / "models-root-symlink"
        external = root / "external"
        external.mkdir(parents=True, exist_ok=True)
        link = root / "models"
        try:
            link.symlink_to(external, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("Directory symlink creation is not available on this platform")
        with mock.patch.object(ia_local, "MODELS_DIR", link):
            with self.assertRaisesRegex(ValueError, "link simbólico"):
                ia_local._assert_models_root_safe()

    def test_runtime_activation_rejects_symlinked_model_root(self):
        root = Path(TEMP_DATA) / "activate-model-root-link"
        external = root / "external"
        external.mkdir(parents=True, exist_ok=True)
        linked_root = root / "models"
        try:
            linked_root.symlink_to(external, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("Directory symlink creation is not available on this platform")
        with mock.patch.object(ia_local, "MODELS_DIR", linked_root), \
             mock.patch.object(ia_local, "_runtime_binary", return_value=Path("fake-llama-server")):
            with self.assertRaisesRegex(ValueError, "validação de segurança"):
                ia_local._start_runtime_locked("imported-0123456789", "win-cpu-x64")

    def test_runtime_activation_rejects_imported_model_file_symlink(self):
        root = Path(TEMP_DATA) / "activate-model-file-link"
        model_folder = root / "imported-0123456789"
        model_folder.mkdir(parents=True, exist_ok=True)
        outside = root / "outside.gguf"
        outside.write_bytes(b"GGUF" + b"0" * 8)
        linked = model_folder / "model.gguf"
        try:
            linked.symlink_to(outside)
        except (OSError, NotImplementedError):
            self.skipTest("File symlink creation is not available on this platform")
        installed = [{"id": model_folder.name, "path": str(linked)}]
        with mock.patch.object(ia_local, "MODELS_DIR", root), \
             mock.patch.object(ia_local, "_runtime_binary", return_value=Path("fake-llama-server")), \
             mock.patch.object(ia_local, "_installed_models", return_value=installed):
            with self.assertRaisesRegex(ValueError, "caminho inseguro"):
                ia_local._start_runtime_locked(model_folder.name, "win-cpu-x64")

    def test_installed_import_discovery_only_accepts_direct_gguf(self):
        root = Path(TEMP_DATA) / "import-discovery-safe"
        model_folder = root / "imported-0123456789"
        nested = model_folder / "nested"
        nested.mkdir(parents=True, exist_ok=True)
        (model_folder / "model.gguf").write_bytes(b"GGUF" + b"0" * 8)
        (nested / "hidden.gguf").write_bytes(b"GGUF" + b"0" * 8)
        with mock.patch.object(ia_local, "MODELS_DIR", root):
            installed = ia_local._installed_models()
        imported = [item for item in installed if item["id"] == model_folder.name]
        self.assertEqual(len(imported), 1)
        self.assertEqual(imported[0]["name"], "model.gguf")

    def test_installed_import_discovery_rejects_symlinked_models_root(self):
        root = Path(TEMP_DATA) / "import-discovery-root-link"
        external = root / "external"
        external.mkdir(parents=True, exist_ok=True)
        (external / "imported-0123456789").mkdir()
        (external / "imported-0123456789" / "model.gguf").write_bytes(b"GGUF" + b"0" * 8)
        linked_root = root / "models"
        try:
            linked_root.symlink_to(external, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("Directory symlink creation is not available on this platform")
        with mock.patch.object(ia_local, "MODELS_DIR", linked_root):
            self.assertEqual(ia_local._installed_models(), [])

    def test_safe_model_file_rejects_symlinked_model_folder(self):
        root = Path(TEMP_DATA) / "safe-model-folder-link"
        external = root / "external"
        external.mkdir(parents=True, exist_ok=True)
        target = external / "model.gguf"
        target.write_bytes(b"GGUF")
        linked_folder = root / "model"
        try:
            linked_folder.symlink_to(external, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("Directory symlink creation is not available on this platform")
        self.assertFalse(ia_local._safe_model_file(linked_folder, linked_folder / "model.gguf"))

    def test_safe_model_file_rejects_paths_outside_model_directory(self):
        root = Path(TEMP_DATA) / "safe-model-path"
        model_folder = root / "model"
        outside = root / "outside.gguf"
        model_folder.mkdir(parents=True, exist_ok=True)
        outside.write_bytes(b"GGUF")
        self.assertFalse(ia_local._safe_model_file(model_folder, outside))
        inside = model_folder / "model.gguf"
        inside.write_bytes(b"GGUF")
        self.assertTrue(ia_local._safe_model_file(model_folder, inside))

    def test_safe_model_file_rejects_symlinked_nested_directory(self):
        root = Path(TEMP_DATA) / "safe-model-nested-link"
        model_folder = root / "model"
        external = root / "external"
        model_folder.mkdir(parents=True, exist_ok=True)
        external.mkdir(parents=True, exist_ok=True)
        target = external / "model.gguf"
        target.write_bytes(b"GGUF")
        linked_dir = model_folder / "nested"
        try:
            linked_dir.symlink_to(external, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("Directory symlink creation is not available on this platform")
        self.assertFalse(ia_local._safe_model_file(model_folder, linked_dir / "model.gguf"))

    def test_safe_model_file_rejects_symlinked_model_file(self):
        root = Path(TEMP_DATA) / "safe-model-symlink"
        model_folder = root / "model"
        model_folder.mkdir(parents=True, exist_ok=True)
        outside = root / "outside.gguf"
        outside.write_bytes(b"GGUF")
        linked = model_folder / "linked.gguf"
        try:
            linked.symlink_to(outside)
        except (OSError, NotImplementedError):
            self.skipTest("Symlink creation is not available on this platform")
        self.assertFalse(ia_local._safe_model_file(model_folder, linked))

    def test_safe_import_filename_normalizes_cross_platform_names(self):
        self.assertEqual(ia_local._safe_import_filename("folder\\unsafe name.gguf"), "unsafe_name.gguf")
        self.assertEqual(ia_local._safe_import_filename("C:\\models\\model.gguf"), "model.gguf")
        self.assertEqual(ia_local._safe_import_filename("CON.gguf"), "model_CON.gguf")
        safe = ia_local._safe_import_filename("x" * 250 + ".gguf")
        self.assertLessEqual(len(safe), 180)
        self.assertTrue(safe.lower().endswith(".gguf"))

    def test_safe_import_filename_rejects_non_gguf(self):
        with self.assertRaises(ia_local.HTTPException):
            ia_local._safe_import_filename("model.exe")
        with self.assertRaises(ia_local.HTTPException):
            ia_local._safe_import_filename("..\\.gguf")

    def test_local_request_guard_requires_exact_host_and_same_origin_for_mutations(self):
        from starlette.requests import Request

        def request(headers):
            return Request({"type": "http", "method": "POST", "headers": headers})

        with self.assertRaises(ia_local.HTTPException):
            ia_local._guard_local_request(request([(b"host", b"localhost:8002")]))
        with self.assertRaises(ia_local.HTTPException):
            ia_local._guard_local_request(request([
                (b"host", b"localhost:8002"),
                (b"origin", b"https://attacker.example"),
            ]))
        with self.assertRaises(ia_local.HTTPException):
            ia_local._guard_local_request(request([
                (b"host", b"localhost:8002"),
                (b"origin", b"http://localhost:8002"),
                (b"sec-fetch-site", b"cross-site"),
            ]))
        ia_local._guard_local_request(request([
            (b"host", b"localhost:8002"),
            (b"origin", b"http://localhost:8002"),
            (b"sec-fetch-site", b"same-origin"),
        ]))

    def test_local_request_guard_rejects_cross_origin_read_requests(self):
        from starlette.requests import Request

        def get_request(headers):
            return Request({"type": "http", "method": "GET", "headers": headers})

        with self.assertRaises(ia_local.HTTPException):
            ia_local._guard_local_request(get_request([(b"host", b"evil.example")]))
        with self.assertRaises(ia_local.HTTPException):
            ia_local._guard_local_request(get_request([
                (b"host", b"localhost:8002"),
                (b"origin", b"https://attacker.example"),
            ]))
        ia_local._guard_local_request(get_request([(b"host", b"127.0.0.1:8002")]))

    def test_runtime_assets_are_pinned_and_https(self):
        self.assertTrue(ia_local.RUNTIME_CATALOG)
        for variant, item in ia_local.RUNTIME_CATALOG.items():
            with self.subTest(variant=variant):
                self.assertTrue(item["url"].startswith("https://github.com/ggml-org/llama.cpp/"))
                self.assertEqual(len(item["sha256"]), 64)
                self.assertEqual(item["size"], int(item["size"]))
                self.assertGreater(item["size"], 1_000_000)
                for extra in item.get("extras", []):
                    self.assertTrue(extra["url"].startswith("https://github.com/ggml-org/llama.cpp/"))
                    self.assertEqual(len(extra["sha256"]), 64)
                    self.assertGreater(extra["size"], 1_000_000)

    def test_sha256_normalization_accepts_prefixed_and_plain_values(self):
        digest = "a" * 64
        self.assertEqual(ia_local._normalize_sha256(digest), digest)
        self.assertEqual(ia_local._normalize_sha256("sha256:" + digest), digest)
        with self.assertRaises(ValueError):
            ia_local._normalize_sha256("not-a-sha")

    def test_stale_model_download_cleanup_removes_old_artifacts_in_catalog_folders(self):
        root = Path(TEMP_DATA) / "stale-download-cleanup"
        root.mkdir(parents=True, exist_ok=True)
        model_id = next(iter(ia_local.MODEL_CATALOG))
        model_folder = root / model_id
        model_folder.mkdir(exist_ok=True)
        stale_download = model_folder / ".model.gguf.older.download"
        stale_part = model_folder / ".other.gguf.download.part"
        recent = model_folder / ".recent.gguf.download"
        backup = model_folder / ".model.gguf.backup"
        unrelated = root / "nested"
        unrelated.mkdir(exist_ok=True)
        unrelated_stale = unrelated / ".nested.gguf.download"
        for path in (stale_download, stale_part, recent, backup, unrelated_stale):
            path.write_text("artifact", encoding="utf-8")
        old_time = 1
        os.utime(stale_download, (old_time, old_time))
        os.utime(stale_part, (old_time, old_time))
        os.utime(unrelated_stale, (old_time, old_time))
        removed = ia_local._cleanup_stale_model_downloads(root, older_than_seconds=3600)
        self.assertEqual(removed, 2)
        self.assertFalse(stale_download.exists())
        self.assertFalse(stale_part.exists())
        self.assertTrue(recent.exists())
        self.assertTrue(backup.exists())
        self.assertTrue(unrelated_stale.exists())

    def test_stale_model_download_cleanup_does_not_follow_symlinked_model_folder(self):
        root = Path(TEMP_DATA) / "stale-download-cleanup-symlink"
        root.mkdir(parents=True, exist_ok=True)
        model_id = next(iter(ia_local.MODEL_CATALOG))
        external = root / "external"
        external.mkdir(exist_ok=True)
        stale = external / ".model.gguf.download"
        stale.write_text("keep", encoding="utf-8")
        os.utime(stale, (1, 1))
        linked = root / model_id
        try:
            linked.symlink_to(external, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("Directory symlink creation is not available on this platform")
        removed = ia_local._cleanup_stale_model_downloads(root, older_than_seconds=3600)
        self.assertEqual(removed, 0)
        self.assertTrue(stale.exists())

    def test_download_stops_when_over_expected_size_and_cleans_partial(self):
        import io
        class FakeResponse:
            headers = {"Content-Length": "3"}
            def __init__(self): self.stream = io.BytesIO(b"ABCD")
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def read(self, size=-1): return self.stream.read(size)
        dest = Path(TEMP_DATA) / "download-test.bin"
        partial = dest.with_suffix(dest.suffix + ".part")
        dest.unlink(missing_ok=True)
        partial.unlink(missing_ok=True)
        with mock.patch.object(ia_local, "urlopen", return_value=FakeResponse()), \
             mock.patch.object(ia_local, "_update_job"):
            with self.assertRaises(ValueError):
                ia_local._download("https://example.test/file", dest, 3, "job-test")
        self.assertFalse(dest.exists())
        self.assertFalse(partial.exists())

    def test_download_accepts_exact_expected_size(self):
        import io
        class FakeResponse:
            headers = {"Content-Length": "4"}
            def __init__(self): self.stream = io.BytesIO(b"DATA")
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def read(self, size=-1): return self.stream.read(size)
        dest = Path(TEMP_DATA) / "download-exact.bin"
        dest.unlink(missing_ok=True)
        with mock.patch.object(ia_local, "urlopen", return_value=FakeResponse()), \
             mock.patch.object(ia_local, "_update_job"):
            ia_local._download("https://example.test/file", dest, 4, "job-test")
        self.assertEqual(dest.read_bytes(), b"DATA")
        dest.unlink(missing_ok=True)

    def test_download_cleans_partial_file_when_interrupted(self):
        class InterruptedResponse:
            headers = {}
            def __init__(self):
                self.read_calls = 0
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def read(self, size=-1):
                self.read_calls += 1
                if self.read_calls == 1:
                    return b"DA"
                raise KeyboardInterrupt("download cancelled")

        dest = Path(TEMP_DATA) / "download-interrupted.bin"
        partial = dest.with_suffix(dest.suffix + ".part")
        dest.unlink(missing_ok=True)
        partial.unlink(missing_ok=True)
        with mock.patch.object(ia_local, "urlopen", return_value=InterruptedResponse()), \
             mock.patch.object(ia_local, "_update_job"):
            with self.assertRaisesRegex(KeyboardInterrupt, "download cancelled"):
                ia_local._download("https://example.test/file", dest, 4, "job-interrupted")
        self.assertFalse(dest.exists())
        self.assertFalse(partial.exists())

    def test_model_download_interruption_marks_job_error_and_cleans_staging(self):
        model_id = "qwen3-4b-q4km"
        root = Path(TEMP_DATA) / "model-download-interrupted"
        # A pasta de modelos precisa existir: sem ela o download é bloqueado antes de começar.
        root.mkdir(parents=True, exist_ok=True)
        jid = ia_local._job("model")
        def interrupt(url, dest, size, job_id):
            dest.write_bytes(b"partial")
            raise KeyboardInterrupt("worker interrupted")
        with mock.patch.object(ia_local, "MODELS_DIR", root), \
             mock.patch.object(ia_local, "_hf_file_digest", return_value=("a" * 64, 100)), \
             mock.patch.object(ia_local, "_download", side_effect=interrupt):
            with self.assertRaisesRegex(KeyboardInterrupt, "worker interrupted"):
                ia_local._download_model_worker(jid, model_id)
        self.assertEqual(ia_local.JOBS[jid]["status"], "error")
        self.assertIn("worker interrupted", ia_local.JOBS[jid]["message"])
        self.assertEqual(list((root / model_id).glob(".*.download*")), [])
        self.assertEqual(list((root / model_id).glob(".model.*.json.tmp")), [])

    def test_runtime_install_interruption_marks_job_error(self):
        variant = next(iter(ia_local.RUNTIME_CATALOG))
        jid = ia_local._job("runtime")
        def interrupt(url, dest, size, job_id):
            raise KeyboardInterrupt("runtime worker interrupted")
        with mock.patch.object(ia_local, "_assert_runtime_root_safe"), \
             mock.patch.object(ia_local, "_runtime_binary", return_value=None), \
             mock.patch.object(ia_local, "_download", side_effect=interrupt):
            with self.assertRaisesRegex(KeyboardInterrupt, "runtime worker interrupted"):
                ia_local._install_runtime_worker(jid, variant)
        self.assertEqual(ia_local.JOBS[jid]["status"], "error")
        self.assertIn("runtime worker interrupted", ia_local.JOBS[jid]["message"])

    def test_background_worker_start_failure_marks_job_as_error(self):
        for kind, target, args in (
            ("runtime", ia_local._install_runtime_worker, ("windows-x64",)),
            ("model", ia_local._download_model_worker, ("qwen3-4b-q4km",)),
        ):
            with self.subTest(kind=kind):
                jid = ia_local._job(kind)
                with mock.patch.object(ia_local.threading, "Thread", side_effect=RuntimeError("thread startup failed")):
                    started = ia_local._start_background_job(jid, target, *args)
                self.assertFalse(started)
                self.assertEqual(ia_local.JOBS[jid]["status"], "error")
                self.assertIn("thread startup failed", ia_local.JOBS[jid]["message"])

    def test_runtime_replacement_preserves_previous_install_on_swap_failure(self):
        root = Path(TEMP_DATA) / "runtime-swap-failure"
        final = root / "runtime"
        staged = root / ".runtime.staging"
        final.mkdir(parents=True, exist_ok=True)
        staged.mkdir(parents=True, exist_ok=True)
        (final / "llama-server").write_text("working-old", encoding="utf-8")
        (staged / "llama-server").write_text("new-runtime", encoding="utf-8")
        real_replace = os.replace
        calls = 0

        def fail_staged_swap(source, destination):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise OSError("simulated activation failure")
            return real_replace(source, destination)

        with mock.patch.object(ia_local.os, "replace", side_effect=fail_staged_swap):
            with self.assertRaisesRegex(OSError, "simulated activation failure"):
                ia_local._replace_runtime_directory(staged, final)

        self.assertEqual((final / "llama-server").read_text(encoding="utf-8"), "working-old")
        self.assertTrue(staged.exists())
        self.assertFalse(any(root.glob(".runtime.backup-*")))


    def test_runtime_swap_rejects_symlinked_final_directory(self):
        root = Path(TEMP_DATA) / "runtime-swap-final-symlink"
        root.mkdir(parents=True, exist_ok=True)
        external = root / "external"
        external.mkdir(exist_ok=True)
        (external / "llama-server").write_text("external", encoding="utf-8")
        final = root / "runtime"
        staged = root / ".runtime.staging"
        staged.mkdir(exist_ok=True)
        (staged / "llama-server").write_text("candidate", encoding="utf-8")
        try:
            final.symlink_to(external, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("Symlink directory creation is not available in this environment")
        with self.assertRaisesRegex(ValueError, "link simbólico"):
            ia_local._replace_runtime_directory(staged, final, expected_binary="llama-server")
        self.assertEqual((external / "llama-server").read_text(encoding="utf-8"), "external")
        self.assertTrue(final.is_symlink())
        self.assertTrue(staged.exists())

    def test_runtime_swap_rejects_symlinked_staged_executable(self):
        root = Path(TEMP_DATA) / "runtime-swap-staged-exe-symlink"
        root.mkdir(parents=True, exist_ok=True)
        final = root / "runtime"
        staged = root / ".runtime.staging"
        final.mkdir(exist_ok=True)
        staged.mkdir(exist_ok=True)
        (final / "llama-server").write_text("old-install", encoding="utf-8")
        external = root / "external-executable"
        external.write_text("outside", encoding="utf-8")
        try:
            (staged / "llama-server").symlink_to(external)
        except (OSError, NotImplementedError):
            self.skipTest("Symlink file creation is not available in this environment")
        with self.assertRaisesRegex(ValueError, "executável esperado"):
            ia_local._replace_runtime_directory(staged, final, expected_binary="llama-server")
        self.assertEqual((final / "llama-server").read_text(encoding="utf-8"), "old-install")
        self.assertEqual(external.read_text(encoding="utf-8"), "outside")

    def test_runtime_swap_rejects_staging_without_expected_binary_and_keeps_old(self):
        root = Path(TEMP_DATA) / "runtime-swap-invalid-stage"
        final = root / "runtime"
        staged = root / ".runtime.staging"
        final.mkdir(parents=True, exist_ok=True)
        staged.mkdir(parents=True, exist_ok=True)
        (final / "llama-server").write_text("old-install", encoding="utf-8")
        (staged / "wrong-file").write_text("bad", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "executável esperado"):
            ia_local._replace_runtime_directory(staged, final, expected_binary="llama-server")
        self.assertEqual((final / "llama-server").read_text(encoding="utf-8"), "old-install")
        self.assertTrue(staged.exists())

    def test_runtime_swap_interruption_restores_previous_install(self):
        root = Path(TEMP_DATA) / "runtime-swap-interrupted"
        final = root / "runtime"
        staged = root / ".runtime.staging"
        final.mkdir(parents=True, exist_ok=True)
        staged.mkdir(parents=True, exist_ok=True)
        (final / "llama-server").write_text("previous-runtime", encoding="utf-8")
        (staged / "llama-server").write_text("replacement-runtime", encoding="utf-8")
        real_replace = ia_local.os.replace
        calls = 0

        def interrupt_after_activation(source, destination):
            nonlocal calls
            calls += 1
            result = real_replace(source, destination)
            if calls == 2:
                raise KeyboardInterrupt("runtime swap interrupted")
            return result

        with mock.patch.object(ia_local.os, "replace", side_effect=interrupt_after_activation):
            with self.assertRaisesRegex(KeyboardInterrupt, "runtime swap interrupted"):
                ia_local._replace_runtime_directory(
                    staged, final, expected_binary="llama-server"
                )
        self.assertEqual((final / "llama-server").read_text(encoding="utf-8"), "previous-runtime")
        self.assertTrue(staged.exists())
        self.assertEqual((staged / "llama-server").read_text(encoding="utf-8"), "replacement-runtime")
        self.assertFalse(any(root.glob(".runtime.backup-*")))

    def test_runtime_swap_validates_active_binary_before_backup_cleanup(self):
        root = Path(TEMP_DATA) / "runtime-swap-validation"
        final = root / "runtime"
        staged = root / ".runtime.staging"
        final.mkdir(parents=True, exist_ok=True)
        staged.mkdir(parents=True, exist_ok=True)
        (final / "llama-server").write_text("previous", encoding="utf-8")
        (staged / "llama-server").write_text("new", encoding="utf-8")
        real_replace = os.replace
        calls = 0
        def corrupt_activation(source, destination):
            nonlocal calls
            calls += 1
            result = real_replace(source, destination)
            if calls == 2:
                (Path(destination) / "llama-server").unlink()
            return result
        with mock.patch.object(ia_local.os, "replace", side_effect=corrupt_activation):
            with self.assertRaisesRegex(ValueError, "runtime ativado"):
                ia_local._replace_runtime_directory(staged, final, expected_binary="llama-server")
        self.assertEqual((final / "llama-server").read_text(encoding="utf-8"), "previous")
        self.assertTrue(staged.exists())
        self.assertFalse(any(root.glob(".runtime.backup-*")))


    def test_runtime_backup_recovery_preserves_backup_when_final_is_dangling_symlink(self):
        root = Path(TEMP_DATA) / "runtime-backup-dangling-final"
        root.mkdir(parents=True, exist_ok=True)
        final = root / "variant"
        backup = root / ".variant.backup-valid"
        backup.mkdir()
        (backup / "server").write_bytes(b"valid-runtime")
        target = root / "missing-target"
        try:
            final.symlink_to(target, target_is_directory=True)
        except (OSError, NotImplementedError) as exc:
            self.skipTest(f"Symlink creation unavailable: {exc}")

        restored = ia_local._recover_runtime_backups(
            root, {"variant": {"binary": "server"}}
        )

        self.assertEqual(restored, 0)
        self.assertTrue(final.is_symlink())
        self.assertTrue(backup.exists())
        self.assertEqual((backup / "server").read_bytes(), b"valid-runtime")


    def test_runtime_backup_recovery_ignores_unreadable_stat_candidates(self):
        root = Path(TEMP_DATA) / "runtime-backup-stat-error"
        root.mkdir(parents=True, exist_ok=True)
        final = root / "variant"
        bad = root / ".variant.backup-bad"
        good = root / ".variant.backup-good"
        bad.mkdir()
        good.mkdir()
        (good / "server").write_text("recoverable", encoding="utf-8")
        catalog = {"variant": {"binary": "server"}}
        real_stat = Path.stat
        def fail_bad_stat(path, *args, **kwargs):
            if path == bad:
                raise OSError("permission denied")
            return real_stat(path, *args, **kwargs)
        with mock.patch.object(Path, "stat", fail_bad_stat):
            restored = ia_local._recover_runtime_backups(root, catalog)
        self.assertEqual(restored, 1)
        self.assertEqual((final / "server").read_text(encoding="utf-8"), "recoverable")
        self.assertTrue(bad.exists())


    def test_runtime_backup_recovery_skips_empty_executable_and_uses_valid_backup(self):
        root = Path(TEMP_DATA) / "runtime-backup-empty-binary"
        root.mkdir(parents=True, exist_ok=True)
        final = root / "variant"
        empty = root / ".variant.backup-empty"
        valid = root / ".variant.backup-valid"
        empty.mkdir()
        valid.mkdir()
        (empty / "server").write_bytes(b"")
        (valid / "server").write_bytes(b"valid-runtime")
        catalog = {"variant": {"binary": "server"}}

        restored = ia_local._recover_runtime_backups(root, catalog)

        self.assertEqual(restored, 1)
        self.assertEqual((final / "server").read_bytes(), b"valid-runtime")
        self.assertTrue(empty.exists())


    def test_runtime_binary_rejects_symlink_escape_and_accepts_internal_binary(self):
        root = Path(TEMP_DATA) / "runtime-binary-safe"
        variant = "win-cpu-x64"
        install = root / variant
        external = root / "external"
        install.mkdir(parents=True, exist_ok=True)
        external.mkdir(parents=True, exist_ok=True)
        binary_name = ia_local.RUNTIME_CATALOG[variant]["binary"]
        internal = install / binary_name
        internal.write_bytes(b"")
        with mock.patch.object(ia_local, "RUNTIME_DIR", root):
            self.assertIsNone(ia_local._runtime_binary(variant))
        internal.write_text("runtime", encoding="utf-8")
        with mock.patch.object(ia_local, "RUNTIME_DIR", root):
            self.assertEqual(ia_local._runtime_binary(variant), internal)
            internal.unlink()
            external_binary = external / binary_name
            external_binary.write_text("external", encoding="utf-8")
            link_dir = install / "linked"
            try:
                link_dir.symlink_to(external, target_is_directory=True)
            except (OSError, NotImplementedError):
                self.skipTest("Directory symlink creation is not available on this platform")
            self.assertIsNone(ia_local._runtime_binary(variant))

    def test_runtime_install_worker_swap_is_serialized_and_skips_if_already_installed(self):
        # Worker rechecks runtime state under the operation lock before replacing files.
        source = Path(ia_local.__file__).read_text(encoding='utf-8')
        self.assertIn('with _RUNTIME_OPERATION_LOCK:', source)
        self.assertIn('if _runtime_binary(variant) is None:', source)

    def test_runtime_replacement_activates_new_install_and_cleans_backup(self):
        root = Path(TEMP_DATA) / "runtime-swap-success"
        final = root / "runtime"
        staged = root / ".runtime.staging"
        final.mkdir(parents=True, exist_ok=True)
        staged.mkdir(parents=True, exist_ok=True)
        (final / "llama-server").write_text("old", encoding="utf-8")
        (staged / "llama-server").write_text("new", encoding="utf-8")

        ia_local._replace_runtime_directory(staged, final)

        self.assertEqual((final / "llama-server").read_text(encoding="utf-8"), "new")
        self.assertFalse(staged.exists())
        self.assertFalse(any(root.glob(".runtime.backup-*")))

    def test_model_download_hash_failure_preserves_existing_model(self):
        model_id = "qwen3-4b-q4km"
        meta = ia_local.MODEL_CATALOG[model_id]
        target_dir = Path(TEMP_DATA) / "qwen3-4b-q4km"
        target_dir.mkdir(parents=True, exist_ok=True)
        target = target_dir / meta["filename"]
        target.write_bytes(b"previous-valid-model")
        digest = "a" * 64

        def fake_download(url, dest, size, jid):
            dest.write_bytes(b"new-but-invalid-model")

        with mock.patch.object(ia_local, "MODELS_DIR", target_dir.parent), \
             mock.patch.object(ia_local, "_hf_file_digest", return_value=(digest, 23)), \
             mock.patch.object(ia_local, "_download", side_effect=fake_download), \
             mock.patch.object(ia_local, "_update_job") as update:
            ia_local._download_model_worker("job-model-hash", model_id)

        self.assertEqual(target.read_bytes(), b"previous-valid-model")
        self.assertEqual(update.call_args.kwargs["status"], "error")
        self.assertIn("download temporário descartado", update.call_args.kwargs["message"])
        self.assertEqual(list(target_dir.glob("*.download")), [])
        self.assertEqual(list(target_dir.glob("*.download.part")), [])

    def test_model_download_transport_failure_preserves_existing_model(self):
        model_id = "gemma3-4b-it-q4km"
        meta = ia_local.MODEL_CATALOG[model_id]
        target_dir = Path(TEMP_DATA) / "gemma3-4b-it-q4km"
        target_dir.mkdir(parents=True, exist_ok=True)
        target = target_dir / meta["filename"]
        target.write_bytes(b"previous-model")

        def fail_download(url, dest, size, jid):
            dest.with_suffix(dest.suffix + ".part").write_bytes(b"partial")
            raise OSError("connection interrupted")

        with mock.patch.object(ia_local, "MODELS_DIR", target_dir.parent), \
             mock.patch.object(ia_local, "_hf_file_digest", return_value=("b" * 64, 100)), \
             mock.patch.object(ia_local, "_download", side_effect=fail_download), \
             mock.patch.object(ia_local, "_update_job") as update:
            ia_local._download_model_worker("job-model-network", model_id)

        self.assertEqual(target.read_bytes(), b"previous-model")
        self.assertEqual(update.call_args.kwargs["status"], "error")
        self.assertEqual(list(target_dir.glob("*.download*")), [])

    def test_model_download_success_atomically_replaces_previous_file(self):
        model_id = "qwen3-4b-q4km"
        meta = ia_local.MODEL_CATALOG[model_id]
        target_dir = Path(TEMP_DATA) / "qwen3-4b-q4km"
        target_dir.mkdir(parents=True, exist_ok=True)
        target = target_dir / meta["filename"]
        target.write_bytes(b"old-model")
        new_content = b"verified-new-model"
        import hashlib
        digest = hashlib.sha256(new_content).hexdigest()

        def fake_download(url, dest, size, jid):
            dest.write_bytes(new_content)

        with mock.patch.object(ia_local, "MODELS_DIR", target_dir.parent), \
             mock.patch.object(ia_local, "_hf_file_digest", return_value=(digest, len(new_content))), \
             mock.patch.object(ia_local, "_download", side_effect=fake_download), \
             mock.patch.object(ia_local, "_update_job") as update:
            ia_local._download_model_worker("job-model-success", model_id)

        self.assertEqual(target.read_bytes(), new_content)
        self.assertTrue((target_dir / "model.json").is_file())
        self.assertEqual(update.call_args.kwargs["status"], "done")
        self.assertEqual(list(target_dir.glob("*.download*")), [])

    def test_model_download_metadata_publish_failure_restores_previous_pair(self):
        root = Path(TEMP_DATA) / "model-metadata-rollback"
        folder = root / "qwen3-4b-q4km"
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / ia_local.MODEL_CATALOG["qwen3-4b-q4km"]["filename"]
        metadata = folder / "model.json"
        target.write_bytes(b"previous-model")
        metadata.write_text("previous-metadata", encoding="utf-8")
        staged = folder / ".new-model.download"
        metadata_staged = folder / ".new-metadata.json.tmp"
        staged.write_bytes(b"verified-new-model")
        metadata_staged.write_text("new-metadata", encoding="utf-8")
        real_replace = ia_local.os.replace

        def fail_metadata_publish(source, destination):
            if Path(source) == metadata_staged and Path(destination) == metadata:
                raise OSError("metadata publish failed")
            return real_replace(source, destination)

        with mock.patch.object(ia_local.os, "replace", side_effect=fail_metadata_publish):
            with self.assertRaises(OSError):
                ia_local._publish_model_files(staged, target, metadata_staged, metadata)
        self.assertEqual(target.read_bytes(), b"previous-model")
        self.assertEqual(metadata.read_text(encoding="utf-8"), "previous-metadata")
        self.assertEqual(list(folder.glob("*.backup")), [])
        self.assertFalse(staged.exists())
        self.assertTrue(metadata_staged.exists())

    def test_model_publish_rejects_dangling_symlink_destination(self):
        root = Path(TEMP_DATA) / "model-publish-dangling-destination"
        root.mkdir(parents=True, exist_ok=True)
        staged = root / "staged.gguf"
        metadata_staged = root / "staged.json"
        target = root / "model.gguf"
        metadata = root / "model.json"
        staged.write_bytes(b"new-model")
        metadata_staged.write_text("new-meta", encoding="utf-8")
        try:
            target.symlink_to(root / "missing-file")
        except (OSError, NotImplementedError) as exc:
            self.skipTest(f"Symlink creation unavailable: {exc}")
        with self.assertRaisesRegex(ValueError, "simbólicos"):
            ia_local._publish_model_files(staged, target, metadata_staged, metadata)
        self.assertTrue(target.is_symlink())
        self.assertTrue(staged.exists())
        self.assertFalse(metadata.exists())

    def test_model_publish_rejects_directory_destination(self):
        root = Path(TEMP_DATA) / "model-publish-directory-destination"
        root.mkdir(parents=True, exist_ok=True)
        staged = root / "staged.gguf"
        metadata_staged = root / "staged.json"
        target = root / "model.gguf"
        metadata = root / "model.json"
        staged.write_bytes(b"new-model")
        metadata_staged.write_text("new-meta", encoding="utf-8")
        target.mkdir()
        (target / "keep.txt").write_text("do not move", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "arquivos regulares"):
            ia_local._publish_model_files(staged, target, metadata_staged, metadata)
        self.assertTrue(target.is_dir())
        self.assertEqual((target / "keep.txt").read_text(encoding="utf-8"), "do not move")
        self.assertFalse(metadata.exists())
        self.assertTrue(staged.exists())

    def test_model_publish_rejects_symlink_staging_file(self):
        root = Path(TEMP_DATA) / "model-publish-symlink-staging"
        root.mkdir(parents=True, exist_ok=True)
        real_model = root / "real-model.gguf"
        staged = root / "staged.gguf"
        metadata_staged = root / "staged.json"
        target = root / "published.gguf"
        metadata = root / "model.json"
        real_model.write_bytes(b"new-model")
        metadata_staged.write_text("new-meta", encoding="utf-8")
        try:
            staged.symlink_to(real_model)
        except (OSError, NotImplementedError) as exc:
            self.skipTest(f"Symlink creation unavailable: {exc}")
        with self.assertRaisesRegex(ValueError, "simbólicos"):
            ia_local._publish_model_files(staged, target, metadata_staged, metadata)
        self.assertFalse(target.exists())
        self.assertFalse(metadata.exists())
        self.assertTrue(real_model.exists())

    def test_model_publish_interruption_restores_previous_pair(self):
        root = Path(TEMP_DATA) / "model-publish-interrupted"
        folder = root / "qwen3-4b-q4km"
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / ia_local.MODEL_CATALOG["qwen3-4b-q4km"]["filename"]
        metadata = folder / "model.json"
        target.write_bytes(b"previous-model")
        metadata.write_text("previous-metadata", encoding="utf-8")
        staged = folder / ".new-model.download"
        metadata_staged = folder / ".new-metadata.json.tmp"
        staged.write_bytes(b"replacement-model")
        metadata_staged.write_text("replacement-metadata", encoding="utf-8")
        real_replace = ia_local.os.replace

        def interrupt_metadata_publish(source, destination):
            if Path(source) == metadata_staged and Path(destination) == metadata:
                raise KeyboardInterrupt("publish interrupted")
            return real_replace(source, destination)

        with mock.patch.object(ia_local.os, "replace", side_effect=interrupt_metadata_publish):
            with self.assertRaisesRegex(KeyboardInterrupt, "publish interrupted"):
                ia_local._publish_model_files(staged, target, metadata_staged, metadata)
        self.assertEqual(target.read_bytes(), b"previous-model")
        self.assertEqual(metadata.read_text(encoding="utf-8"), "previous-metadata")
        self.assertEqual(list(folder.glob("*.backup")), [])
        self.assertFalse(staged.exists())
        self.assertTrue(metadata_staged.exists())

    def test_rollback_continues_restoring_metadata_if_model_restore_fails(self):
        root = Path(TEMP_DATA) / "model-publish-rollback-partial"
        folder = root / "qwen3-4b-q4km"
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / ia_local.MODEL_CATALOG["qwen3-4b-q4km"]["filename"]
        metadata = folder / "model.json"
        target.write_bytes(b"old-model")
        metadata.write_text("old-metadata", encoding="utf-8")
        staged = folder / ".replacement.download"
        metadata_staged = folder / ".replacement-metadata.tmp"
        staged.write_bytes(b"new-model")
        metadata_staged.write_text("new-metadata", encoding="utf-8")
        real_replace = os.replace

        def fail_publish_and_model_restore(source, destination):
            source_path, destination_path = Path(source), Path(destination)
            if source_path == metadata_staged and destination_path == metadata:
                raise KeyboardInterrupt("publish interrupted")
            if source_path.name.endswith(".backup") and destination_path == target:
                raise OSError("model restore failed")
            return real_replace(source, destination)

        with mock.patch.object(ia_local.os, "replace", side_effect=fail_publish_and_model_restore):
            with self.assertRaisesRegex(KeyboardInterrupt, "publish interrupted") as caught:
                ia_local._publish_model_files(staged, target, metadata_staged, metadata)
        self.assertEqual(metadata.read_text(encoding="utf-8"), "old-metadata")
        self.assertTrue(any("Rollback had additional failures" in note
                           for note in getattr(caught.exception, "__notes__", [])))
        self.assertTrue(list(folder.glob(".*.backup")))

    def test_backup_stage_failure_preserves_original_files(self):
        root = Path(TEMP_DATA) / "model-backup-stage-failure"
        folder = root / "qwen3-4b-q4km"
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / ia_local.MODEL_CATALOG["qwen3-4b-q4km"]["filename"]
        metadata = folder / "model.json"
        target.write_bytes(b"original-model")
        metadata.write_text("original-metadata", encoding="utf-8")
        staged = folder / ".new-model.download"
        metadata_staged = folder / ".new-metadata.json.tmp"
        staged.write_bytes(b"replacement-model")
        metadata_staged.write_text("replacement-metadata", encoding="utf-8")
        real_replace = os.replace

        def fail_metadata_backup(source, destination):
            if Path(source) == metadata and Path(destination).name.endswith(".backup"):
                raise OSError("metadata backup move failed")
            return real_replace(source, destination)

        with mock.patch.object(ia_local.os, "replace", side_effect=fail_metadata_backup):
            with self.assertRaisesRegex(OSError, "metadata backup move failed"):
                ia_local._publish_model_files(staged, target, metadata_staged, metadata)
        self.assertEqual(target.read_bytes(), b"original-model")
        self.assertEqual(metadata.read_text(encoding="utf-8"), "original-metadata")
        # Os temporários continuam com quem chamou (o worker apaga no finally).
        self.assertTrue(staged.exists())
        self.assertTrue(metadata_staged.exists())
        self.assertEqual(list(folder.glob("*.backup")), [])

    def test_backup_cleanup_failure_does_not_fail_successful_publish(self):
        root = Path(TEMP_DATA) / "model-backup-cleanup-failure"
        folder = root / "qwen3-4b-q4km"
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / ia_local.MODEL_CATALOG["qwen3-4b-q4km"]["filename"]
        metadata = folder / "model.json"
        target.write_bytes(b"old-model")
        metadata.write_text("old-metadata", encoding="utf-8")
        staged = folder / ".new-model.download"
        metadata_staged = folder / ".new-metadata.json.tmp"
        staged.write_bytes(b"new-model")
        metadata_staged.write_text("new-metadata", encoding="utf-8")
        real_unlink = Path.unlink

        def fail_backup_cleanup(path, missing_ok=False):
            if path.name.endswith(".backup"):
                raise OSError("backup cleanup unavailable")
            return real_unlink(path, missing_ok=missing_ok)

        with mock.patch.object(Path, "unlink", fail_backup_cleanup):
            ia_local._publish_model_files(staged, target, metadata_staged, metadata)
        self.assertEqual(target.read_bytes(), b"new-model")
        self.assertEqual(metadata.read_text(encoding="utf-8"), "new-metadata")
        self.assertEqual(len(list(folder.glob(".*.backup"))), 2)

    def test_archive_path_rejects_parent_traversal(self):
        root = Path(TEMP_DATA) / "extract"
        with self.assertRaises(ValueError):
            ia_local._safe_member_path(root, "../outside.txt")
        with self.assertRaises(ValueError):
            ia_local._safe_member_path(root, "/absolute/path.txt")

    def test_archive_path_accepts_normal_member(self):
        root = Path(TEMP_DATA) / "extract"
        target = ia_local._safe_member_path(root, "bin/llama-server.exe")
        self.assertEqual(target.name, "llama-server.exe")
        self.assertIn("bin", target.parts)

    def test_catalog_has_qwen_model_and_explicit_license(self):
        model = ia_local.MODEL_CATALOG["qwen3-4b-q4km"]
        self.assertEqual(model["repo"], "Qwen/Qwen3-4B-GGUF")
        self.assertEqual(model["license"], "Apache-2.0")
        self.assertFalse(model["requires_license_acceptance"])
        self.assertTrue(model["filename"].endswith(".gguf"))

    def test_gemma_requires_explicit_terms_acceptance(self):
        model = ia_local.MODEL_CATALOG["gemma3-4b-it-q4km"]
        self.assertEqual(model["repo"], "ggml-org/gemma-3-4b-it-GGUF")
        self.assertEqual(model["license"], "Gemma Terms of Use")
        self.assertTrue(model["requires_license_acceptance"])

    def test_shared_models_directory_override_is_respected(self):
        shared = Path(TEMP_DATA) / "shared" / "LLM"
        with mock.patch.dict(os.environ, {"SOCIAL_MUSIC_BEAT_MODELS_DIR": str(shared)}):
            self.assertEqual(ia_local.models_dir(), shared)

    def test_default_models_directory_remains_inside_user_data(self):
        with mock.patch.dict(os.environ):
            os.environ.pop("SOCIAL_MUSIC_BEAT_MODELS_DIR", None)
            self.assertEqual(ia_local.models_dir(), ia_local.ROOT / "models")

    def test_status_flags_gguf_in_shared_library(self):
        # A rota de status exige uma requisição local (proteção da API da release 3.1.0).
        from starlette.requests import Request
        request = Request({"type": "http", "method": "GET", "headers": [(b"host", b"localhost:8002")]})
        library = Path(TEMP_DATA) / "IA_MODELS"
        (library / "LLM").mkdir(parents=True, exist_ok=True)
        with mock.patch.dict(os.environ, {"SOCIAL_NEXUS_MODELS_DIR": str(library)}),                 mock.patch.object(ia_local, "MODELS_DIR", library / "LLM"):
            status = ia_local.ai_status(request)
            self.assertIs(status["shared_library"], True)
            self.assertEqual(status["models_directory"], str(library / "LLM"))
        with mock.patch.dict(os.environ, {"SOCIAL_NEXUS_MODELS_DIR": str(library)}),                 mock.patch.object(ia_local, "MODELS_DIR", Path(TEMP_DATA) / "private-models"):
            self.assertIs(ia_local.ai_status(request)["shared_library"], False)
        with mock.patch.dict(os.environ):
            os.environ.pop("SOCIAL_NEXUS_MODELS_DIR", None)
            self.assertIs(ia_local.ai_status(request)["shared_library"], False)

    def test_data_is_outside_source_music_folder(self):
        self.assertNotEqual(ia_local.ROOT, Path(ia_local.__file__).parent / "musicas")


if __name__ == "__main__":
    unittest.main()


class LocalRequestSecurityMiddlewareTests(unittest.IsolatedAsyncioTestCase):
    async def _run(self, headers, chunks, limit=8):
        import sys
        import types
        if "server" not in sys.modules:
            from fastapi import APIRouter
            fake_legenda = types.ModuleType("legenda")
            fake_legenda.router = APIRouter()
            with mock.patch.dict(sys.modules, {"legenda": fake_legenda}):
                import server
        else:
            import server
        messages = [{"type": "http.request", "body": chunk, "more_body": i < len(chunks)-1}
                    for i, chunk in enumerate(chunks)]
        async def receive():
            return messages.pop(0) if messages else {"type": "http.request", "body": b"", "more_body": False}
        sent = []
        async def send(message):
            sent.append(message)
        async def app(scope, receive, send):
            while True:
                msg = await receive()
                if not msg.get("more_body", False):
                    break
            await send({"type": "http.response.start", "status": 200, "headers": []})
            await send({"type": "http.response.body", "body": b"ok"})
        middleware = server.LocalRequestSecurityMiddleware(app)
        scope = {"type": "http", "path": "/api/ai/models/import", "method": "POST", "headers": headers}
        with mock.patch.object(server, "MAX_MODEL_UPLOAD_BODY", limit):
            await middleware(scope, receive, send)
        return sent

    async def test_rejects_cross_origin_state_change(self):
        sent = await self._run([(b"host", b"localhost:8002"), (b"origin", b"https://evil.example")], [b"x"])
        self.assertEqual(sent[0]["status"], 403)

    async def test_rejects_body_exceeding_limit_without_content_length(self):
        sent = await self._run([(b"host", b"localhost:8002"), (b"origin", b"http://localhost:8002")], [b"1234", b"5678"], limit=6)
        self.assertEqual(sent[0]["status"], 413)

    async def test_accepts_body_at_limit(self):
        sent = await self._run([(b"host", b"localhost:8002"), (b"origin", b"http://localhost:8002")], [b"1234", b"5678"], limit=8)
        self.assertEqual(sent[0]["status"], 200)


class MultilingualLyricsTests(unittest.TestCase):
    def test_language_directive_covers_all_supported_song_languages(self):
        expected = {
            "português do Brasil": "português natural do Brasil",
            "inglês": "natural, idiomatic English",
            "espanhol": "español natural y fluido",
        }
        for language, phrase in expected.items():
            with self.subTest(language=language):
                self.assertIn(phrase, ia_local._language_directive(language))

    def test_language_directive_rejects_unknown_language(self):
        with self.assertRaises(ValueError):
            ia_local._language_directive("francês")

    def test_language_directive_keeps_structural_tags_in_english(self):
        expected = {
            "português do Brasil": "tags estruturais",
            "inglês": "song-structure tags",
            "espanhol": "etiquetas estructurales",
        }
        for language, phrase in expected.items():
            with self.subTest(language=language):
                self.assertIn(phrase, ia_local._language_directive(language))

    def test_lyrics_header_is_localized_for_each_supported_language(self):
        expected = {
            "português do Brasil": "TÍTULO:",
            "inglês": "TITLE:",
            "espanhol": "TÍTULO:",
        }
        for language, heading in expected.items():
            with self.subTest(language=language):
                header = ia_local._lyrics_header(language)
                self.assertIn(heading, header)

    def test_lyrics_header_rejects_unknown_language(self):
        with self.assertRaises(ValueError):
            ia_local._lyrics_header("francês")

class ModelDeleteSafetyTests(unittest.IsolatedAsyncioTestCase):
    async def test_delete_active_model_preserves_files_if_runtime_stop_fails(self):
        from starlette.requests import Request
        root = Path(TEMP_DATA) / "delete-active-stop-failure"
        model_id = "imported-0123456789"
        folder = root / model_id
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "model.gguf").write_bytes(b"GGUF" + b"0" * 8)
        request = Request({"type": "http", "method": "DELETE", "headers": [
            (b"host", b"localhost:8002"), (b"origin", b"http://localhost:8002")
        ]})
        with mock.patch.multiple(ia_local, MODELS_DIR=root, ACTIVE_MODEL=model_id), \
             mock.patch.object(ia_local, "_stop_runtime", side_effect=RuntimeError("shutdown failed")):
            with self.assertRaises(ia_local.HTTPException) as caught:
                ia_local.delete_model(model_id, request)
        self.assertEqual(caught.exception.status_code, 503)
        self.assertTrue(folder.is_dir())
        self.assertEqual((folder / "model.gguf").read_bytes()[:4], b"GGUF")
        self.assertEqual(list(root.glob(".*.deleting-*")), [])

class OperationLockRegistryCleanupTests(unittest.TestCase):
    def test_model_lock_registry_cleans_up_when_acquire_raises(self):
        class BrokenLock:
            def acquire(self):
                raise RuntimeError("interrupted acquire")
            def release(self):
                raise AssertionError("unacquired lock must not be released")

        model_id = "test-interrupted-model-lock"
        with ia_local._MODEL_LOCKS_GUARD:
            ia_local._MODEL_LOCKS[model_id] = (BrokenLock(), 0)
        with self.assertRaisesRegex(RuntimeError, "interrupted acquire"):
            with ia_local._model_operation_lock(model_id):
                self.fail("lock acquisition should fail")
        self.assertNotIn(model_id, ia_local._MODEL_LOCKS)

    def test_runtime_lock_registry_cleans_up_when_acquire_raises(self):
        class BrokenLock:
            def acquire(self):
                raise RuntimeError("interrupted acquire")
            def release(self):
                raise AssertionError("unacquired lock must not be released")

        variant = "test-interrupted-runtime-lock"
        with ia_local._RUNTIME_INSTALL_LOCKS_GUARD:
            ia_local._RUNTIME_INSTALL_LOCKS[variant] = (BrokenLock(), 0)
        with self.assertRaisesRegex(RuntimeError, "interrupted acquire"):
            with ia_local._runtime_install_lock(variant):
                self.fail("lock acquisition should fail")
        self.assertNotIn(variant, ia_local._RUNTIME_INSTALL_LOCKS)


class RuntimeInstallConcurrencyTests(unittest.TestCase):
    def test_same_variant_install_workers_are_serialized(self):
        import threading
        import time

        active = 0
        maximum_active = 0
        calls = 0
        guard = threading.Lock()

        def fake_worker(jid, variant):
            nonlocal active, maximum_active, calls
            with guard:
                active += 1
                calls += 1
                maximum_active = max(maximum_active, active)
            time.sleep(0.04)
            with guard:
                active -= 1

        with mock.patch.object(ia_local, "_install_runtime_worker_locked", side_effect=fake_worker):
            first = threading.Thread(target=ia_local._install_runtime_worker, args=("runtime-one", "win-cpu-x64"))
            second = threading.Thread(target=ia_local._install_runtime_worker, args=("runtime-two", "win-cpu-x64"))
            first.start()
            second.start()
            first.join(timeout=2)
            second.join(timeout=2)

        self.assertFalse(first.is_alive())
        self.assertFalse(second.is_alive())
        self.assertEqual(calls, 2)
        self.assertEqual(maximum_active, 1)
        self.assertEqual(ia_local._RUNTIME_INSTALL_LOCKS, {})


class DuplicateRuntimeInstallTests(unittest.TestCase):
    def test_worker_skips_download_when_runtime_already_installed(self):
        jid = "duplicate-runtime-job"
        with mock.patch.object(ia_local, "_assert_runtime_root_safe"), \
             mock.patch.object(ia_local, "_runtime_binary", return_value=Path("already-installed/llama-server.exe")), \
             mock.patch.object(ia_local, "_download", side_effect=AssertionError("downloads must be skipped")):
            ia_local.JOBS[jid] = {"status": "queued", "progress": 0, "message": "queued"}
            ia_local._install_runtime_worker(jid, "win-cpu-x64")
        self.assertEqual(ia_local.JOBS[jid]["status"], "done")
        self.assertEqual(ia_local.JOBS[jid]["progress"], 100)
        self.assertIn("já estava instalado", ia_local.JOBS[jid]["message"].lower())
        ia_local.JOBS.pop(jid, None)


class DuplicateModelDownloadTests(unittest.TestCase):
    def test_queued_worker_skips_network_if_model_is_already_installed(self):
        root = Path(TEMP_DATA) / "duplicate-model-download"
        model_id = "qwen3-4b-q4km"
        model_meta = ia_local.MODEL_CATALOG[model_id]
        model_dir = root / model_id
        model_dir.mkdir(parents=True, exist_ok=True)
        model_file = model_dir / model_meta["filename"]
        model_file.write_bytes(b"GGUF" + b"x" * 32)
        # Instalação concluída = arquivo + model.json gravado na publicação.
        (model_dir / "model.json").write_text(json.dumps({
            "model_id": model_id, "filename": model_meta["filename"], "sha256": "a" * 64}), encoding="utf-8")
        jid = "duplicate-download-job"
        with mock.patch.multiple(ia_local, MODELS_DIR=root), \
             mock.patch.object(ia_local, "_assert_models_root_safe"), \
             mock.patch.object(ia_local, "_hf_file_digest", side_effect=AssertionError("network metadata lookup should be skipped")):
            ia_local.JOBS[jid] = {"status": "queued", "progress": 0, "message": "queued"}
            ia_local._download_model_worker_locked(jid, model_id)
        self.assertEqual(ia_local.JOBS[jid]["status"], "done")
        self.assertEqual(ia_local.JOBS[jid]["progress"], 100)
        self.assertIn("já estava instalado", ia_local.JOBS[jid]["message"].lower())
        ia_local.JOBS.pop(jid, None)


class RedirectDetectionTests(unittest.TestCase):
    """A pasta só é bloqueada quando ELA MESMA aponta para outro lugar.

    No GitHub Actions a pasta temporária do Windows usa nome curto (RUNNER~1) e a do macOS
    fica sob /var -> /private/var; antes isso bloqueava modelos e runtime em todo teste.
    """

    def _link_dir(self, link: Path, target: Path):
        if os.name == "nt":
            result = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)],
                                    capture_output=True, text=True)
            if result.returncode != 0:
                self.skipTest("Não foi possível criar junção: " + result.stdout + result.stderr)
        else:
            try:
                link.symlink_to(target, target_is_directory=True)
            except OSError as exc:
                self.skipTest(f"Symlink creation unavailable: {exc}")

    def test_parent_redirection_by_the_system_is_not_blocked(self):
        base = Path(tempfile.mkdtemp(prefix="smb-redirect-"))
        real = base / "real"
        (real / "models").mkdir(parents=True)
        self._link_dir(base / "alias", real)
        self.assertFalse(ia_local._redirects_elsewhere(base / "alias" / "models"))
        self.assertFalse(ia_local._redirects_elsewhere(real / "models"))

    def test_folder_that_is_itself_a_link_is_still_blocked(self):
        base = Path(tempfile.mkdtemp(prefix="smb-redirect-"))
        outside = base / "outside"
        outside.mkdir()
        self._link_dir(base / "models", outside)
        self.assertTrue(ia_local._redirects_elsewhere(base / "models"))

class ModelImportAtomicityTests(unittest.IsolatedAsyncioTestCase):
    async def _request(self):
        from starlette.requests import Request
        return Request({"type": "http", "method": "POST", "headers": [
            (b"host", b"localhost:8002"), (b"origin", b"http://localhost:8002")
        ]})

    async def _upload(self, filename="model.gguf", content=None):
        import io
        from starlette.datastructures import UploadFile
        payload = content if content is not None else b"GGUF" + (b"m" * (1024 * 1024))
        return UploadFile(filename=filename, file=io.BytesIO(payload))

    async def test_import_publishes_only_after_model_and_metadata_are_complete(self):
        root = Path(TEMP_DATA) / "model-import-success"
        root.mkdir(parents=True, exist_ok=True)
        with mock.patch.object(ia_local, "MODELS_DIR", root):
            result = await ia_local.import_model(await self._request(), await self._upload())
        folder = root / result["id"]
        self.assertTrue((folder / "model.gguf").is_file())
        self.assertEqual((folder / "model.gguf").read_bytes()[:4], b"GGUF")
        self.assertTrue((folder / "model.json").is_file())
        self.assertEqual(list(root.glob(".*.staging")), [])

    async def test_import_holds_model_operation_lock_during_final_publication(self):
        from contextlib import contextmanager
        root = Path(TEMP_DATA) / "model-import-publication-lock"
        root.mkdir(parents=True, exist_ok=True)
        original_lock = ia_local._model_operation_lock
        acquired = []

        @contextmanager
        def tracked_lock(model_id):
            with original_lock(model_id):
                acquired.append(model_id)
                yield

        with mock.patch.object(ia_local, "MODELS_DIR", root):
            with mock.patch.object(ia_local, "_model_operation_lock", side_effect=tracked_lock):
                result = await ia_local.import_model(await self._request(), await self._upload())
        self.assertIn(result["id"], acquired)
        self.assertTrue((root / result["id"] / "model.gguf").is_file())

    async def test_import_revalidates_storage_before_publish_and_cleans_staging(self):
        root = Path(TEMP_DATA) / "model-import-root-revalidation"
        root.mkdir(parents=True, exist_ok=True)
        real_guard = ia_local._assert_models_root_safe
        calls = 0

        def reject_publish_root():
            nonlocal calls
            calls += 1
            if calls == 2:
                raise ValueError("storage root changed during upload")
            return real_guard()

        with mock.patch.object(ia_local, "MODELS_DIR", root):
            with mock.patch.object(ia_local, "_assert_models_root_safe", side_effect=reject_publish_root):
                with self.assertRaisesRegex(ValueError, "storage root changed"):
                    await ia_local.import_model(await self._request(), await self._upload())
        self.assertEqual(calls, 2)
        self.assertEqual(list(root.glob("imported-*")), [])
        self.assertEqual(list(root.glob(".*.staging")), [])

    async def test_invalid_import_leaves_no_visible_or_staging_folder(self):
        root = Path(TEMP_DATA) / "model-import-invalid"
        root.mkdir(parents=True, exist_ok=True)
        with mock.patch.object(ia_local, "MODELS_DIR", root):
            with self.assertRaises(ia_local.HTTPException):
                await ia_local.import_model(await self._request(), await self._upload(content=b"NOPE" + b"x" * (1024 * 1024)))
        self.assertEqual(list(root.glob("imported-*")), [])
        self.assertEqual(list(root.glob(".*.staging")), [])

    async def test_cancelled_import_cleans_staging_and_closes_upload(self):
        import asyncio

        class CancelledUpload:
            filename = "cancelled.gguf"
            closed = False
            async def read(self, size):
                raise asyncio.CancelledError()
            async def close(self):
                self.closed = True

        root = Path(TEMP_DATA) / "model-import-cancelled"
        root.mkdir(parents=True, exist_ok=True)
        upload = CancelledUpload()
        with mock.patch.object(ia_local, "MODELS_DIR", root):
            with self.assertRaises(asyncio.CancelledError):
                await ia_local.import_model(await self._request(), upload)
        self.assertTrue(upload.closed)
        self.assertEqual(list(root.glob("imported-*")), [])
        self.assertEqual(list(root.glob(".*.staging")), [])

    async def test_import_swap_failure_cleans_staging_without_publishing_model(self):
        root = Path(TEMP_DATA) / "model-import-swap-failure"
        root.mkdir(parents=True, exist_ok=True)
        real_replace = os.replace
        calls = 0

        def fail_folder_publish(source, destination):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise OSError("simulated publish failure")
            return real_replace(source, destination)

        with mock.patch.object(ia_local, "MODELS_DIR", root):
            with mock.patch.object(ia_local.os, "replace", side_effect=fail_folder_publish):
                with self.assertRaisesRegex(OSError, "simulated publish failure"):
                    await ia_local.import_model(await self._request(), await self._upload())
        self.assertEqual(calls, 2)
        self.assertEqual(list(root.glob("imported-*")), [])
        self.assertEqual(list(root.glob(".*.staging")), [])


class ModelSymlinkSafetyTests(unittest.TestCase):
    def test_installed_models_skips_symlinked_catalog_folder(self):
        root = Path(TEMP_DATA) / "models-symlink-catalog"
        root.mkdir(parents=True, exist_ok=True)
        outside = Path(TEMP_DATA) / "outside-catalog-model"
        outside.mkdir(parents=True, exist_ok=True)
        model_meta = ia_local.MODEL_CATALOG["qwen3-4b-q4km"]
        outside_file = outside / model_meta["filename"]
        outside_file.write_bytes(b"GGUF" + b"z" * 16)
        link = root / "qwen3-4b-q4km"
        try:
            link.symlink_to(outside, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("Symlink creation not supported in this environment")
        with mock.patch.object(ia_local, "MODELS_DIR", root):
            installed = ia_local._installed_models()
        self.assertNotIn("qwen3-4b-q4km", [item["id"] for item in installed])

    def test_installed_models_skips_import_with_invalid_gguf_header(self):
        root = Path(TEMP_DATA) / "models-invalid-import-header"
        root.mkdir(parents=True, exist_ok=True)
        folder = root / "imported-abcdef1234"
        folder.mkdir()
        (folder / "broken.gguf").write_bytes(b"NOPE" + b"x" * 32)
        with mock.patch.object(ia_local, "MODELS_DIR", root):
            installed = ia_local._installed_models()
        self.assertNotIn("imported-abcdef1234", [item["id"] for item in installed])

    def test_installed_models_skips_import_with_ambiguous_gguf_files(self):
        root = Path(TEMP_DATA) / "models-ambiguous-import"
        root.mkdir(parents=True, exist_ok=True)
        folder = root / "imported-abcdef1234"
        folder.mkdir()
        (folder / "one.gguf").write_bytes(b"GGUF" + b"x" * 32)
        (folder / "two.gguf").write_bytes(b"GGUF" + b"y" * 32)
        with mock.patch.object(ia_local, "MODELS_DIR", root):
            installed = ia_local._installed_models()
        self.assertNotIn("imported-abcdef1234", [item["id"] for item in installed])

    def test_installed_models_skips_symlinked_import_folder(self):
        root = Path(TEMP_DATA) / "models-symlink-imported"
        root.mkdir(parents=True, exist_ok=True)
        outside = Path(TEMP_DATA) / "outside-imported-model"
        outside.mkdir(parents=True, exist_ok=True)
        (outside / "external.gguf").write_bytes(b"GGUF" + b"y" * 16)
        link = root / "imported-abcdef1234"
        try:
            link.symlink_to(outside, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("Symlink creation not supported in this environment")
        with mock.patch.object(ia_local, "MODELS_DIR", root):
            installed = ia_local._installed_models()
        self.assertNotIn("imported-abcdef1234", [item["id"] for item in installed])


class ModelDeleteSafetyTests(unittest.TestCase):
    def _request(self):
        from starlette.requests import Request
        return Request({"type": "http", "method": "DELETE", "headers": [
            (b"host", b"localhost:8002"), (b"origin", b"http://localhost:8002")
        ]})

    def _model(self, root, model_id="imported-0123456789"):
        folder = root / model_id
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "model.gguf").write_bytes(b"GGUF" + b"x" * 32)
        return folder

    def test_invalid_model_id_does_not_stop_runtime(self):
        with mock.patch.object(ia_local, "_stop_runtime") as stop:
            with self.assertRaises(ia_local.HTTPException) as ctx:
                ia_local.delete_model("../outside", self._request())
        self.assertEqual(ctx.exception.status_code, 400)
        stop.assert_not_called()

    def test_missing_model_does_not_stop_runtime(self):
        root = Path(TEMP_DATA) / "model-delete-missing"
        root.mkdir(parents=True, exist_ok=True)
        with mock.patch.object(ia_local, "MODELS_DIR", root):
            with mock.patch.object(ia_local, "_stop_runtime") as stop:
                with self.assertRaises(ia_local.HTTPException) as ctx:
                    ia_local.delete_model("imported-0123456789", self._request())
        self.assertEqual(ctx.exception.status_code, 404)
        stop.assert_not_called()

    def test_delete_rejects_symlinked_model_folder_and_preserves_target(self):
        root = Path(TEMP_DATA) / "model-delete-symlink"
        root.mkdir(parents=True, exist_ok=True)
        outside = Path(TEMP_DATA) / "model-delete-symlink-target"
        outside.mkdir(parents=True, exist_ok=True)
        target_file = outside / "model.gguf"
        target_file.write_bytes(b"GGUF" + b"protected")
        link = root / "imported-0123456789"
        try:
            link.symlink_to(outside, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("Symlink creation not supported in this environment")
        with mock.patch.object(ia_local, "MODELS_DIR", root):
            with mock.patch.object(ia_local, "_stop_runtime") as stop:
                with self.assertRaises(ia_local.HTTPException) as ctx:
                    ia_local.delete_model(link.name, self._request())
        self.assertEqual(ctx.exception.status_code, 404)
        stop.assert_not_called()
        self.assertEqual(target_file.read_bytes(), b"GGUF" + b"protected")
        self.assertTrue(link.is_symlink())

    def test_delete_atomically_hides_then_removes_model(self):
        root = Path(TEMP_DATA) / "model-delete-success"
        root.mkdir(parents=True, exist_ok=True)
        folder = self._model(root)
        with mock.patch.object(ia_local, "MODELS_DIR", root):
            result = ia_local.delete_model(folder.name, self._request())
        self.assertEqual(result, {"ok": True})
        self.assertFalse(folder.exists())
        self.assertEqual(list(root.glob(".*.deleting-*")), [])

    def test_delete_rename_failure_preserves_installed_model(self):
        root = Path(TEMP_DATA) / "model-delete-rename-failure"
        root.mkdir(parents=True, exist_ok=True)
        folder = self._model(root)
        with mock.patch.object(ia_local, "MODELS_DIR", root):
            with mock.patch.object(ia_local.os, "replace", side_effect=OSError("rename failed")):
                with self.assertRaises(ia_local.HTTPException) as ctx:
                    ia_local.delete_model(folder.name, self._request())
        self.assertEqual(ctx.exception.status_code, 500)
        self.assertTrue((folder / "model.gguf").is_file())

    def test_delete_cleanup_failure_keeps_partial_folder_hidden(self):
        root = Path(TEMP_DATA) / "model-delete-cleanup-failure"
        root.mkdir(parents=True, exist_ok=True)
        folder = self._model(root)
        with mock.patch.object(ia_local, "MODELS_DIR", root):
            with mock.patch.object(ia_local.shutil, "rmtree", side_effect=OSError("cleanup failed")):
                with self.assertRaises(ia_local.HTTPException) as ctx:
                    ia_local.delete_model(folder.name, self._request())
        self.assertEqual(ctx.exception.status_code, 500)
        self.assertFalse(folder.exists())
        quarantined = list(root.glob(".*.deleting-*"))
        self.assertEqual(len(quarantined), 1)
        self.assertTrue((quarantined[0] / "model.gguf").is_file())

    def test_active_model_is_stopped_before_directory_isolation(self):
        root = Path(TEMP_DATA) / "model-delete-active"
        root.mkdir(parents=True, exist_ok=True)
        folder = self._model(root)
        with mock.patch.object(ia_local, "MODELS_DIR", root):
            with mock.patch.object(ia_local, "ACTIVE_MODEL", folder.name):
                with mock.patch.object(ia_local, "_stop_runtime") as stop:
                    result = ia_local.delete_model(folder.name, self._request())
        self.assertEqual(result, {"ok": True})
        stop.assert_called_once_with()
        self.assertFalse(folder.exists())

    def test_active_model_is_preserved_when_runtime_cannot_stop(self):
        root = Path(TEMP_DATA) / "model-delete-stop-failure"
        root.mkdir(parents=True, exist_ok=True)
        folder = self._model(root)
        with mock.patch.object(ia_local, "MODELS_DIR", root):
            with mock.patch.object(ia_local, "ACTIVE_MODEL", folder.name):
                with mock.patch.object(ia_local, "_stop_runtime", side_effect=RuntimeError("runtime busy")):
                    with self.assertRaises(ia_local.HTTPException) as ctx:
                        ia_local.delete_model(folder.name, self._request())
        self.assertEqual(ctx.exception.status_code, 503)
        self.assertTrue((folder / "model.gguf").is_file())
        self.assertEqual(list(root.glob(".*.deleting-*")), [])


class ModelDeleteRecoveryTests(unittest.TestCase):
    def _quarantine(self, root, model_id="imported-0123456789", valid=True):
        q = root / (f".{model_id}.deleting-" + "a" * 32)
        q.mkdir(parents=True, exist_ok=True)
        (q / "model.gguf").write_bytes((b"GGUF" if valid else b"NOPE") + b"x" * 32)
        return q

    def test_valid_quarantine_restored_when_original_missing(self):
        root = Path(TEMP_DATA) / "model-delete-recovery"
        root.mkdir(parents=True, exist_ok=True)
        q = self._quarantine(root)
        self.assertEqual(ia_local._recover_model_delete_quarantines(root, ia_local.MODEL_CATALOG), 1)
        self.assertTrue((root / "imported-0123456789" / "model.gguf").is_file())
        self.assertFalse(q.exists())

    def test_imported_quarantine_with_multiple_gguf_files_is_not_restored(self):
        root = Path(TEMP_DATA) / "model-delete-recovery-ambiguous"
        root.mkdir(parents=True, exist_ok=True)
        q = self._quarantine(root)
        (q / "extra.gguf").write_bytes(b"GGUF" + b"z" * 32)
        self.assertEqual(ia_local._recover_model_delete_quarantines(root, ia_local.MODEL_CATALOG), 0)
        self.assertTrue(q.exists())
        self.assertFalse((root / "imported-0123456789").exists())

    def test_quarantine_preserved_when_final_exists_or_candidate_invalid(self):
        root = Path(TEMP_DATA) / "model-delete-recovery-preserve"
        root.mkdir(parents=True, exist_ok=True)
        q = self._quarantine(root)
        final = root / "imported-0123456789"
        final.mkdir()
        self.assertEqual(ia_local._recover_model_delete_quarantines(root, ia_local.MODEL_CATALOG), 0)
        self.assertTrue(q.exists())
        final.rmdir()
        (q / "model.gguf").write_bytes(b"NOPE" + b"x" * 32)
        self.assertEqual(ia_local._recover_model_delete_quarantines(root, ia_local.MODEL_CATALOG), 0)
        self.assertTrue(q.exists())


class ModelDownloadPublicationRecoveryTests(unittest.TestCase):
    def test_recovery_restores_previous_model_pair_after_interrupted_publish(self):
        root = Path(TEMP_DATA) / "model-publish-recovery"
        folder = root / "test-model"
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / "model.gguf"
        metadata = folder / "model.json"
        token = "a" * 32
        target_backup = folder / f".model.gguf.{token}.backup"
        metadata_backup = folder / f".model.json.{token}.backup"
        # Simulate a crash after the new GGUF was published but before metadata.
        target.write_bytes(b"GGUFnew")
        target_backup.write_bytes(b"GGUFold")
        metadata_backup.write_text('{"version":"old"}', encoding="utf-8")
        restored = ia_local._recover_model_download_backups(
            root, {"test-model": {"filename": "model.gguf"}}
        )
        self.assertEqual(restored, 2)
        self.assertEqual(target.read_bytes(), b"GGUFold")
        self.assertEqual(json.loads(metadata.read_text(encoding="utf-8")), {"version": "old"})
        self.assertFalse(target_backup.exists())
        self.assertFalse(metadata_backup.exists())

    def test_recovery_restores_missing_model_file_from_matching_backup(self):
        root = Path(TEMP_DATA) / "model-publish-recovery-missing"
        folder = root / "test-model"
        folder.mkdir(parents=True, exist_ok=True)
        metadata = folder / "model.json"
        metadata.write_text('{"version":"old"}', encoding="utf-8")
        token = "c" * 32
        backup = folder / f".model.gguf.{token}.backup"
        backup.write_bytes(b"GGUFold")
        # Similar-looking files without a transaction token must not be used.
        (folder / ".model.gguf.not-a-token.backup").write_bytes(b"invalid")
        restored = ia_local._recover_model_download_backups(
            root, {"test-model": {"filename": "model.gguf"}}
        )
        self.assertEqual(restored, 1)
        self.assertEqual((folder / "model.gguf").read_bytes(), b"GGUFold")
        self.assertTrue((folder / ".model.gguf.not-a-token.backup").exists())

    def test_recovery_rolls_back_both_files_when_only_model_is_missing(self):
        root = Path(TEMP_DATA) / "model-publish-recovery-half-pair"
        folder = root / "test-model"
        folder.mkdir(parents=True, exist_ok=True)
        metadata = folder / "model.json"
        metadata.write_text('{"version":"new"}', encoding="utf-8")
        token = "e" * 32
        target_backup = folder / f".model.gguf.{token}.backup"
        metadata_backup = folder / f".model.json.{token}.backup"
        target_backup.write_bytes(b"GGUFold")
        metadata_backup.write_text('{"version":"old"}', encoding="utf-8")
        # A missing GGUF beside new metadata is an incomplete transaction;
        # restore the matching old pair rather than mixing generations.
        restored = ia_local._recover_model_download_backups(
            root, {"test-model": {"filename": "model.gguf"}}
        )
        self.assertEqual(restored, 2)
        self.assertEqual((folder / "model.gguf").read_bytes(), b"GGUFold")
        self.assertEqual(json.loads(metadata.read_text(encoding="utf-8")), {"version": "old"})
        self.assertFalse(target_backup.exists())
        self.assertFalse(metadata_backup.exists())

    def test_recovery_preserves_dangling_symlink_destinations(self):
        root = Path(TEMP_DATA) / "model-publish-recovery-dangling-link"
        folder = root / "test-model"
        folder.mkdir(parents=True, exist_ok=True)
        token = "d" * 32
        target = folder / "model.gguf"
        backup = folder / f".model.gguf.{token}.backup"
        backup.write_bytes(b"GGUFold")
        try:
            target.symlink_to(folder / "missing-target")
        except (OSError, NotImplementedError):
            self.skipTest("Symlink creation is not available on this system.")
        restored = ia_local._recover_model_download_backups(
            root, {"test-model": {"filename": "model.gguf"}}
        )
        self.assertEqual(restored, 0)
        self.assertTrue(target.is_symlink())
        self.assertTrue(backup.exists())

    def test_recovery_preserves_backups_when_published_pair_is_complete(self):
        root = Path(TEMP_DATA) / "model-publish-recovery-complete"
        folder = root / "test-model"
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / "model.gguf"
        metadata = folder / "model.json"
        token = "b" * 32
        target.write_bytes(b"GGUFnew")
        metadata.write_text('{"version":"new"}', encoding="utf-8")
        target_backup = folder / f".model.gguf.{token}.backup"
        metadata_backup = folder / f".model.json.{token}.backup"
        target_backup.write_bytes(b"GGUFold")
        metadata_backup.write_text('{"version":"old"}', encoding="utf-8")
        restored = ia_local._recover_model_download_backups(
            root, {"test-model": {"filename": "model.gguf"}}
        )
        self.assertEqual(restored, 0)
        self.assertEqual(target.read_bytes(), b"GGUFnew")
        self.assertEqual(json.loads(metadata.read_text(encoding="utf-8")), {"version": "new"})
        self.assertTrue(target_backup.exists())
        self.assertTrue(metadata_backup.exists())


class ModelOperationLockTests(unittest.TestCase):
    def test_same_model_operations_are_serialized_and_registry_is_cleaned(self):
        import threading
        entered = threading.Event()
        release = threading.Event()
        second_entered = threading.Event()

        def first():
            with ia_local._model_operation_lock("imported-aaaaaaaaaa"):
                entered.set()
                self.assertTrue(release.wait(3))

        def second():
            self.assertTrue(entered.wait(3))
            with ia_local._model_operation_lock("imported-aaaaaaaaaa"):
                second_entered.set()

        one = threading.Thread(target=first)
        two = threading.Thread(target=second)
        one.start()
        two.start()
        self.assertTrue(entered.wait(3))
        self.assertFalse(second_entered.wait(0.05))
        release.set()
        one.join(3)
        two.join(3)
        self.assertFalse(one.is_alive())
        self.assertFalse(two.is_alive())
        self.assertTrue(second_entered.is_set())
        self.assertNotIn("imported-aaaaaaaaaa", ia_local._MODEL_LOCKS)

    def test_different_models_can_operate_independently(self):
        import threading
        both_entered = threading.Barrier(2)
        errors = []

        def worker(model_id):
            try:
                with ia_local._model_operation_lock(model_id):
                    both_entered.wait(timeout=2)
            except Exception as exc:
                errors.append(exc)

        one = threading.Thread(target=worker, args=("qwen3-4b-q4km",))
        two = threading.Thread(target=worker, args=("gemma3-4b-it-q4km",))
        one.start()
        two.start()
        one.join(3)
        two.join(3)
        self.assertFalse(one.is_alive())
        self.assertFalse(two.is_alive())
        self.assertEqual(errors, [])
        self.assertNotIn("qwen3-4b-q4km", ia_local._MODEL_LOCKS)
        self.assertNotIn("gemma3-4b-it-q4km", ia_local._MODEL_LOCKS)


class InterruptedInstallRecoveryTests(unittest.TestCase):
    def test_runtime_backup_restored_only_when_final_missing_and_binary_valid(self):
        root = Path(TEMP_DATA) / "runtime-recovery"
        root.mkdir(parents=True, exist_ok=True)
        backup = root / ".variant.backup-test"
        (backup / "bin").mkdir(parents=True)
        (backup / "bin" / "llama-server").write_bytes(b"runtime")
        restored = ia_local._recover_runtime_backups(root, {"variant": {"binary": "llama-server"}})
        self.assertEqual(restored, 1)
        self.assertTrue((root / "variant" / "bin" / "llama-server").is_file())
        self.assertFalse(backup.exists())

    def test_runtime_backup_is_preserved_if_final_exists_or_backup_invalid(self):
        root = Path(TEMP_DATA) / "runtime-recovery-preserve"
        root.mkdir(parents=True, exist_ok=True)
        final = root / "variant"
        final.mkdir()
        backup = root / ".variant.backup-test"
        backup.mkdir()
        (backup / "llama-server").write_bytes(b"runtime")
        restored = ia_local._recover_runtime_backups(root, {"variant": {"binary": "llama-server"}})
        self.assertEqual(restored, 0)
        self.assertTrue(backup.exists())
        final.rmdir()
        (backup / "llama-server").unlink()
        restored = ia_local._recover_runtime_backups(root, {"variant": {"binary": "llama-server"}})
        self.assertEqual(restored, 0)
        self.assertTrue(backup.exists())

    def test_cleanup_accepts_full_uuid_import_staging_name(self):
        root = Path(TEMP_DATA) / "import-staging-full-uuid"
        root.mkdir(parents=True, exist_ok=True)
        stale = root / (".imported-" + "a" * 32 + ".staging")
        stale.mkdir()
        old = time.time() - 72 * 60 * 60
        os.utime(stale, (old, old))
        self.assertEqual(ia_local._cleanup_stale_model_import_staging(root), 1)
        self.assertFalse(stale.exists())

    def test_stale_import_staging_cleanup_is_age_gated_and_scope_limited(self):
        root = Path(TEMP_DATA) / "import-staging-cleanup"
        root.mkdir(parents=True, exist_ok=True)
        stale = root / ".imported-abcdef1234.staging"
        recent = root / ".imported-ffff000000.staging"
        malformed = root / ".imported-not-a-generated-id.staging"
        published = root / "imported-abcdef1234"
        stale.mkdir()
        recent.mkdir()
        malformed.mkdir()
        published.mkdir()
        old = time.time() - 72 * 60 * 60
        for candidate in (stale, malformed):
            os.utime(candidate, (old, old))
        self.assertEqual(ia_local._cleanup_stale_model_import_staging(root), 1)
        self.assertFalse(stale.exists())
        self.assertTrue(recent.exists())
        self.assertTrue(malformed.exists())
        self.assertTrue(published.exists())


class RuntimeSymlinkSafetyTests(unittest.TestCase):
    def test_runtime_discovery_rejects_symlink_binary_and_root(self):
        root = Path(TEMP_DATA) / "runtime-symlink-safety"
        root.mkdir(parents=True, exist_ok=True)
        variant = "win-cpu-x64"
        runtime_root = root / variant
        runtime_root.mkdir(exist_ok=True)
        outside = root / "outside.exe"
        outside.write_bytes(b"outside")
        link = runtime_root / "llama-server.exe"
        try:
            link.symlink_to(outside)
        except (OSError, NotImplementedError) as exc:
            self.skipTest(f"Symlink creation unavailable: {exc}")
        old_runtime_dir = ia_local.RUNTIME_DIR
        try:
            ia_local.RUNTIME_DIR = root
            self.assertIsNone(ia_local._runtime_binary(variant))
            runtime_root.rename(root / "real-runtime")
            (root / variant).symlink_to(root / "real-runtime", target_is_directory=True)
            self.assertIsNone(ia_local._runtime_binary(variant))
        finally:
            ia_local.RUNTIME_DIR = old_runtime_dir

    def test_runtime_backup_recovery_rejects_symlink_backup(self):
        root = Path(TEMP_DATA) / "runtime-symlink-backup"
        root.mkdir(parents=True, exist_ok=True)
        target = root / "real-backup"
        target.mkdir(exist_ok=True)
        (target / "llama-server").write_bytes(b"runtime")
        link = root / ".variant.backup-link"
        try:
            link.symlink_to(target, target_is_directory=True)
        except (OSError, NotImplementedError) as exc:
            self.skipTest(f"Symlink creation unavailable: {exc}")
        restored = ia_local._recover_runtime_backups(root, {"variant": {"binary": "llama-server"}})
        self.assertEqual(restored, 0)
        self.assertTrue(link.is_symlink())
        self.assertTrue(target.exists())


class RuntimeArchiveHardeningTests(unittest.TestCase):
    def test_member_path_rejects_drive_qualified_and_nul_paths(self):
        root = Path(TEMP_DATA) / "archive-path-validation"
        with self.assertRaises(ValueError):
            ia_local._safe_member_path(root, "C:/outside.exe")
        with self.assertRaises(ValueError):
            ia_local._safe_member_path(root, "bad" + chr(0) + "name")

    def test_zip_extraction_rejects_duplicate_case_insensitive_paths(self):
        import zipfile
        root = Path(TEMP_DATA) / "zip-duplicate-path"
        root.mkdir(parents=True, exist_ok=True)
        archive = root / "duplicate.zip"
        dest = root / "out"
        with zipfile.ZipFile(archive, "w") as zf:
            zf.writestr("bin/llama-server.exe", b"one")
            zf.writestr("BIN/LLAMA-SERVER.EXE", b"two")
        with self.assertRaisesRegex(ValueError, "duplicados"):
            ia_local._extract_archive(archive, dest, "zip")

    def test_zip_extraction_rejects_symlink_entries(self):
        import zipfile
        root = Path(TEMP_DATA) / "zip-symlink"
        root.mkdir(parents=True, exist_ok=True)
        archive = root / "link.zip"
        dest = root / "out"
        info = zipfile.ZipInfo("bin/link")
        info.create_system = 3
        info.external_attr = (0o120777 << 16)
        with zipfile.ZipFile(archive, "w") as zf:
            zf.writestr(info, "../outside")
        with self.assertRaisesRegex(ValueError, "Links simbólicos"):
            ia_local._extract_archive(archive, dest, "zip")

    def test_tar_extraction_rejects_symlink_members(self):
        import io
        import tarfile
        root = Path(TEMP_DATA) / "tar-symlink"
        root.mkdir(parents=True, exist_ok=True)
        archive = root / "link.tar.gz"
        dest = root / "out"
        with tarfile.open(archive, "w:gz") as tf:
            info = tarfile.TarInfo("bin/link")
            info.type = tarfile.SYMTYPE
            info.linkname = "../../outside"
            tf.addfile(info)
        with self.assertRaisesRegex(ValueError, "Links e tipos especiais"):
            ia_local._extract_archive(archive, dest, "tar.gz")

    def test_zip_repeated_directory_entries_are_allowed(self):
        import zipfile
        root = Path(TEMP_DATA) / "zip-repeated-directory"
        root.mkdir(parents=True, exist_ok=True)
        archive = root / "dirs.zip"
        dest = root / "out"
        with zipfile.ZipFile(archive, "w") as zf:
            zf.writestr("bin/", b"")
            zf.writestr("bin/", b"")
            zf.writestr("bin/server.exe", b"server")
        ia_local._extract_archive(archive, dest, "zip")
        self.assertEqual((dest / "bin" / "server.exe").read_bytes(), b"server")

    def test_zip_rejects_file_directory_path_collision(self):
        import zipfile
        root = Path(TEMP_DATA) / "zip-file-directory-collision"
        root.mkdir(parents=True, exist_ok=True)
        archive = root / "collision.zip"
        dest = root / "out"
        with zipfile.ZipFile(archive, "w") as zf:
            zf.writestr("bin", b"file")
            zf.writestr("bin/server.exe", b"child")
        with self.assertRaisesRegex(ValueError, "conflitantes"):
            ia_local._extract_archive(archive, dest, "zip")

    def test_zip_rejects_special_file_types(self):
        import zipfile
        root = Path(TEMP_DATA) / "zip-special-type"
        root.mkdir(parents=True, exist_ok=True)
        archive = root / "special.zip"
        dest = root / "out"
        info = zipfile.ZipInfo("bin/fifo")
        info.create_system = 3
        info.external_attr = (0o010644 << 16)
        with zipfile.ZipFile(archive, "w") as zf:
            zf.writestr(info, b"")
        with self.assertRaisesRegex(ValueError, "Tipos especiais"):
            ia_local._extract_archive(archive, dest, "zip")

    def test_unknown_archive_format_is_rejected(self):
        root = Path(TEMP_DATA) / "unknown-archive"
        root.mkdir(parents=True, exist_ok=True)
        with self.assertRaisesRegex(ValueError, "Formato"):
            ia_local._extract_archive(root / "unknown", root / "out", "rar")


class ImportedQuarantineRecoveryFullUUIDTests(unittest.TestCase):
    def test_recovers_quarantine_for_full_uuid_model_id(self):
        root = Path(TEMP_DATA) / "imported-quarantine-full-uuid"
        root.mkdir(parents=True, exist_ok=True)
        model_id = "imported-" + "a" * 32
        quarantine = root / ("." + model_id + ".deleting-" + "b" * 32)
        quarantine.mkdir(parents=True, exist_ok=True)
        (quarantine / "model.gguf").write_bytes(b"GGUF" + b"x" * 32)
        restored = ia_local._recover_model_delete_quarantines(root, {})
        self.assertEqual(restored, 1)
        self.assertTrue((root / model_id / "model.gguf").is_file())

class ImportedQuarantineRecoveryLegacyExtensionTests(unittest.TestCase):
    def test_recovers_single_legacy_uppercase_gguf_file(self):
        root = Path(TEMP_DATA) / "imported-quarantine-uppercase-extension"
        root.mkdir(parents=True, exist_ok=True)
        model_id = "imported-0123456789"
        quarantine = root / ("." + model_id + ".deleting-" + "a" * 32)
        quarantine.mkdir(parents=True, exist_ok=True)
        (quarantine / "LegacyModel.GGUF").write_bytes(b"GGUF" + b"x" * 32)
        restored = ia_local._recover_model_delete_quarantines(root, {})
        self.assertEqual(restored, 1)
        self.assertTrue((root / model_id / "LegacyModel.GGUF").is_file())


class ImportedFilenameNormalizationTests(unittest.TestCase):
    def test_imported_gguf_extension_is_normalized_to_lowercase(self):
        self.assertEqual(ia_local._safe_import_filename("MyModel.GGUF"), "MyModel.gguf")
        self.assertEqual(ia_local._safe_import_filename("nested\\\\folder\\\\MODEL.GgUf"), "MODEL.gguf")

    def test_long_import_filename_preserves_extension_and_limit(self):
        result = ia_local._safe_import_filename("x" * 500 + ".GGUF")
        self.assertTrue(result.endswith(".gguf"))
        self.assertLessEqual(len(result), 180)

    def test_import_filename_rejects_non_gguf_and_handles_reserved_names(self):
        for invalid in ("model.bin", "", None):
            with self.assertRaises(ia_local.HTTPException):
                ia_local._safe_import_filename(invalid)
        self.assertEqual(ia_local._safe_import_filename("CON.GGUF"), "model_CON.gguf")
        self.assertEqual(ia_local._safe_import_filename("../unsafe name.GGUF"), "unsafe_name.gguf")
