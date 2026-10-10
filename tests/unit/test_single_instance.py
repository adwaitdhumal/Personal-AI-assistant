"""Unit tests for SingleInstanceManager (Windows named mutex and POSIX fallback)."""

from __future__ import annotations

import sys
from unittest.mock import MagicMock, patch
import uuid

import pytest

from src.utils.single_instance import (
    DEFAULT_MUTEX_NAME,
    ERROR_ALREADY_EXISTS,
    SingleInstanceManager,
)


def _unique_mutex_name() -> str:
    return f"Local\\AddyTestMutex_{uuid.uuid4().hex[:12]}"


class TestSingleInstanceManagerWindows:
    """Tests for Win32 named mutex single-instance enforcement."""

    @pytest.mark.skipif(sys.platform != "win32", reason="Windows-specific Win32 mutex tests")
    def test_acquire_and_release_success(self) -> None:
        name = _unique_mutex_name()
        manager = SingleInstanceManager(name=name)

        assert not manager.is_acquired
        assert manager.acquire() is True
        assert manager.is_acquired is True

        manager.release()
        assert not manager.is_acquired

    @pytest.mark.skipif(sys.platform != "win32", reason="Windows-specific Win32 mutex tests")
    def test_duplicate_instance_blocked(self) -> None:
        name = _unique_mutex_name()
        manager1 = SingleInstanceManager(name=name)
        manager2 = SingleInstanceManager(name=name)

        assert manager1.acquire() is True

        # Second manager attempting to acquire the same named mutex must be blocked
        assert manager2.acquire() is False
        assert not manager2.is_acquired

        # Once first instance releases, second instance can acquire
        manager1.release()
        assert manager2.acquire() is True
        assert manager2.is_acquired is True

        manager2.release()

    @pytest.mark.skipif(sys.platform != "win32", reason="Windows-specific Win32 mutex tests")
    def test_context_manager_lifecycle(self) -> None:
        name = _unique_mutex_name()
        manager = SingleInstanceManager(name=name)

        with manager as acquired:
            assert acquired is True
            assert manager.is_acquired is True

            # Nested attempt on same mutex from another manager is blocked
            other = SingleInstanceManager(name=name)
            assert other.acquire() is False

        # Exiting with-block automatically released the mutex
        assert not manager.is_acquired
        assert other.acquire() is True
        other.release()

    @pytest.mark.skipif(sys.platform != "win32", reason="Windows-specific Win32 mutex tests")
    def test_acquire_and_release_idempotent(self) -> None:
        name = _unique_mutex_name()
        manager = SingleInstanceManager(name=name)

        assert manager.acquire() is True
        # Second call on same manager returns True
        assert manager.acquire() is True
        assert manager.is_acquired is True

        manager.release()
        assert not manager.is_acquired
        # Second release is a safe no-op
        manager.release()
        assert not manager.is_acquired

    def test_mock_windows_null_handle_fails_gracefully(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(sys, "platform", "win32")
        manager = SingleInstanceManager(name="Local\\TestNullHandle")

        mock_kernel32 = MagicMock()
        mock_kernel32.CreateMutexW.return_value = 0  # NULL handle
        mock_kernel32.GetLastError.return_value = 5  # Access denied or failure

        with patch("ctypes.windll.kernel32", mock_kernel32, create=True):
            assert manager.acquire() is False
            assert not manager.is_acquired

    def test_mock_windows_already_exists_closes_handle(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(sys, "platform", "win32")
        manager = SingleInstanceManager(name="Local\\TestAlreadyExists")

        mock_kernel32 = MagicMock()
        mock_kernel32.CreateMutexW.return_value = 12345
        mock_kernel32.GetLastError.return_value = ERROR_ALREADY_EXISTS

        with patch("ctypes.windll.kernel32", mock_kernel32, create=True):
            assert manager.acquire() is False
            assert not manager.is_acquired
            mock_kernel32.CloseHandle.assert_called_once_with(12345)

    def test_mock_windows_unexpected_exception_handled(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(sys, "platform", "win32")
        manager = SingleInstanceManager(name="Local\\TestException")

        mock_kernel32 = MagicMock()
        mock_kernel32.CreateMutexW.side_effect = RuntimeError("DLL error")

        with patch("ctypes.windll.kernel32", mock_kernel32, create=True):
            assert manager.acquire() is False
            assert not manager.is_acquired

    @pytest.mark.skipif(sys.platform != "win32", reason="Windows-specific Win32 mutex tests")
    def test_cross_thread_release_success(self) -> None:
        """Verify that mutex can be safely closed from a secondary worker thread without error."""
        import threading

        name = _unique_mutex_name()
        manager = SingleInstanceManager(name=name)

        assert manager.acquire() is True
        assert manager.is_acquired is True

        worker_error: list[Exception] = []

        def _release_worker() -> None:
            try:
                manager.release()
            except Exception as e:
                worker_error.append(e)

        t = threading.Thread(target=_release_worker)
        t.start()
        t.join()

        assert not worker_error
        assert not manager.is_acquired

        # Re-acquire to confirm handle was freed in OS
        manager2 = SingleInstanceManager(name=name)
        assert manager2.acquire() is True
        manager2.release()

    @pytest.mark.skipif(sys.platform != "win32", reason="Windows-specific Win32 mutex tests")
    def test_subprocess_cross_process_contention(self) -> None:
        """Verify real OS cross-process exclusion between main process and child subprocess."""
        import subprocess

        name = _unique_mutex_name()
        manager = SingleInstanceManager(name=name)
        assert manager.acquire() is True

        code = (
            "import sys; "
            "from src.utils.single_instance import SingleInstanceManager; "
            f"m = SingleInstanceManager(name={name!r}); "
            "sys.exit(0 if m.acquire() else 2)"
        )
        proc = subprocess.run([sys.executable, "-c", code], capture_output=True)
        assert proc.returncode == 2

        manager.release()

        proc2 = subprocess.run([sys.executable, "-c", code], capture_output=True)
        assert proc2.returncode == 0


class TestSingleInstanceManagerPosix:
    """Tests for fallback advisory lock on non-Windows platforms."""

    def test_posix_acquire_and_release(self, tmp_path: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(sys, "platform", "linux")
        manager1 = SingleInstanceManager(name="AddyTestPosix", lock_dir=tmp_path)
        manager2 = SingleInstanceManager(name="AddyTestPosix", lock_dir=tmp_path)

        # Mock fcntl for cross-platform test execution on Windows
        mock_fcntl = MagicMock()
        with patch.dict("sys.modules", {"fcntl": mock_fcntl}):
            assert manager1.acquire() is True
            assert manager1.is_acquired is True

            # Simulate flock blocking on second manager
            mock_fcntl.flock.side_effect = BlockingIOError("Resource temporarily unavailable")
            assert manager2.acquire() is False
            assert not manager2.is_acquired

            # Reset side effect and release manager1
            mock_fcntl.flock.side_effect = None
            manager1.release()
            assert not manager1.is_acquired

            # Manager2 can now acquire
            assert manager2.acquire() is True
            manager2.release()

    def test_posix_descriptor_cleanup_on_contention(
        self, tmp_path: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Verify file descriptor is explicitly closed if fcntl.flock fails."""
        monkeypatch.setattr(sys, "platform", "linux")
        manager = SingleInstanceManager(name="AddyTestPosixCleanup", lock_dir=tmp_path)

        mock_file = MagicMock()
        mock_fcntl = MagicMock()
        mock_fcntl.flock.side_effect = BlockingIOError("Lock busy")

        with patch("builtins.open", return_value=mock_file):
            with patch.dict("sys.modules", {"fcntl": mock_fcntl}):
                assert manager.acquire() is False
                assert not manager.is_acquired
                mock_file.close.assert_called_once()


class TestMainSingleInstanceIntegration:
    """Tests for SingleInstanceManager integration into application main() entrypoint."""

    def test_main_duplicate_instance_exits_cleanly(self) -> None:
        """When another instance holds the lock, main() exits 0 without initializing DesktopApp."""
        from src.main import main

        with patch("src.utils.single_instance.SingleInstanceManager.acquire", return_value=False):
            with patch("src.ui.desktop.app.DesktopApp") as mock_app_cls:
                exit_code = main([])
                assert exit_code == 0
                mock_app_cls.assert_not_called()

    def test_main_initialization_failure_releases_lock(self) -> None:
        """When DesktopApp initialization crashes, main() releases lock in finally block and returns 1."""
        from src.main import main

        mock_manager = MagicMock(spec=SingleInstanceManager)
        mock_manager.acquire.return_value = True

        with patch("src.utils.single_instance.SingleInstanceManager", return_value=mock_manager):
            with patch("src.ui.desktop.app.DesktopApp", side_effect=RuntimeError("Desktop initialization crash")):
                exit_code = main([])
                assert exit_code == 1
                mock_manager.acquire.assert_called_once()
                mock_manager.release.assert_called_once()

    def test_main_normal_run_acquires_and_releases_lock(self) -> None:
        """Normal execution acquires lock before startup and releases in finally upon exit."""
        from src.main import main

        mock_manager = MagicMock(spec=SingleInstanceManager)
        mock_manager.acquire.return_value = True

        mock_app = MagicMock()
        mock_app.run.return_value = None

        with patch("src.utils.single_instance.SingleInstanceManager", return_value=mock_manager):
            with patch("src.ui.desktop.app.DesktopApp", return_value=mock_app):
                exit_code = main(["--headless"])
                assert exit_code == 0
                mock_manager.acquire.assert_called_once()
                mock_app.initialize_services.assert_called_once()
                mock_app.run.assert_called_once()
                mock_app.shutdown.assert_called_once()
                mock_manager.release.assert_called_once()

    def test_main_runtime_crash_invokes_shutdown_and_releases_lock(self) -> None:
        """Runtime crash in app.run() triggers app.shutdown() and releases lock, returning 1."""
        from src.main import main

        mock_manager = MagicMock(spec=SingleInstanceManager)
        mock_manager.acquire.return_value = True

        mock_app = MagicMock()
        mock_app.run.side_effect = RuntimeError("Fatal UI crash during event loop")

        with patch("src.utils.single_instance.SingleInstanceManager", return_value=mock_manager):
            with patch("src.ui.desktop.app.DesktopApp", return_value=mock_app):
                exit_code = main(["--headless"])
                assert exit_code == 1
                mock_app.shutdown.assert_called_once()
                mock_manager.release.assert_called_once()

    def test_main_keyboard_interrupt_invokes_shutdown_and_releases_lock(self) -> None:
        """KeyboardInterrupt in app.run() triggers app.shutdown() and releases lock, returning 0."""
        from src.main import main

        mock_manager = MagicMock(spec=SingleInstanceManager)
        mock_manager.acquire.return_value = True

        mock_app = MagicMock()
        mock_app.run.side_effect = KeyboardInterrupt()

        with patch("src.utils.single_instance.SingleInstanceManager", return_value=mock_manager):
            with patch("src.ui.desktop.app.DesktopApp", return_value=mock_app):
                exit_code = main(["--headless"])
                assert exit_code == 0
                mock_app.shutdown.assert_called_once()
                mock_manager.release.assert_called_once()

    def test_main_shutdown_exception_does_not_mask_runtime_error(self) -> None:
        """Exception during app.shutdown() does not mask original runtime crash code 1."""
        from src.main import main

        mock_manager = MagicMock(spec=SingleInstanceManager)
        mock_manager.acquire.return_value = True

        mock_app = MagicMock()
        mock_app.run.side_effect = RuntimeError("Primary failure")
        mock_app.shutdown.side_effect = RuntimeError("Secondary shutdown failure")

        with patch("src.utils.single_instance.SingleInstanceManager", return_value=mock_manager):
            with patch("src.ui.desktop.app.DesktopApp", return_value=mock_app):
                exit_code = main(["--headless"])
                assert exit_code == 1
                mock_app.shutdown.assert_called_once()
                mock_manager.release.assert_called_once()

    def test_main_initialize_services_failure_triggers_shutdown_and_release(self) -> None:
        """When app.initialize_services() raises, app.shutdown() is attempted and lock is released."""
        from src.main import main

        mock_manager = MagicMock(spec=SingleInstanceManager)
        mock_manager.acquire.return_value = True

        mock_app = MagicMock()
        mock_app.initialize_services.side_effect = RuntimeError("Service initialization failed")

        with patch("src.utils.single_instance.SingleInstanceManager", return_value=mock_manager):
            with patch("src.ui.desktop.app.DesktopApp", return_value=mock_app):
                exit_code = main(["--headless"])
                assert exit_code == 1
                mock_app.initialize_services.assert_called_once()
                mock_app.shutdown.assert_called_once()
                mock_manager.release.assert_called_once()

    def test_main_release_exception_does_not_mask_exit_code(self) -> None:
        """Unexpected exception in instance_manager.release() does not mask normal exit 0 or crash 1."""
        from src.main import main

        mock_manager = MagicMock(spec=SingleInstanceManager)
        mock_manager.acquire.return_value = True
        mock_manager.release.side_effect = RuntimeError("Underlying OS lock release failure")

        mock_app = MagicMock()
        mock_app.run.return_value = None

        with patch("src.utils.single_instance.SingleInstanceManager", return_value=mock_manager):
            with patch("src.ui.desktop.app.DesktopApp", return_value=mock_app):
                exit_code = main(["--headless"])
                assert exit_code == 0
                mock_app.shutdown.assert_called_once()
                mock_manager.release.assert_called_once()

        # Also verify crash code 1 is preserved when release fails
        mock_app.run.side_effect = RuntimeError("Fatal app crash")
        with patch("src.utils.single_instance.SingleInstanceManager", return_value=mock_manager):
            with patch("src.ui.desktop.app.DesktopApp", return_value=mock_app):
                exit_code = main(["--headless"])
                assert exit_code == 1
                mock_manager.release.assert_called()
