"""Single-instance protection utility for desktop process mutual exclusion.

Provides Windows named mutex-based single-instance enforcement with cross-platform
file-locking fallback. Ensures only one Addy instance runs concurrently per user session.
"""

from __future__ import annotations

import atexit
from pathlib import Path
import sys
from typing import Any, Optional

from src.config.logging import get_logger

logger = get_logger("utils.single_instance")

DEFAULT_MUTEX_NAME = "Local\\AddyPersonalAIAssistant_SingleInstanceMutex"
ERROR_ALREADY_EXISTS = 183


class SingleInstanceManager:
    """Ensures only a single instance of the application runs simultaneously."""

    def __init__(
        self,
        name: str = DEFAULT_MUTEX_NAME,
        lock_dir: Path | None = None,
    ) -> None:
        """Initialize single-instance manager.

        Args:
            name: Win32 named mutex identifier or lock identifier.
            lock_dir: Directory for lock file fallback on non-Windows platforms.
        """
        self.name = name
        self.lock_dir = lock_dir
        self._handle: Optional[int] = None
        self._lock_file: Optional[Any] = None
        self._is_acquired = False
        self._atexit_registered = False

    @property
    def is_acquired(self) -> bool:
        """Whether the instance lock is currently held by this manager."""
        return self._is_acquired

    def acquire(self) -> bool:
        """Attempt to acquire the single-instance lock.

        Returns:
            True if the lock was successfully acquired (this is the primary instance).
            False if another instance is already running or acquisition failed.
        """
        if self._is_acquired:
            return True

        if sys.platform == "win32":
            return self._acquire_windows()
        return self._acquire_posix()

    def _acquire_windows(self) -> bool:
        """Acquire Win32 named mutex."""
        import ctypes
        from ctypes import wintypes

        try:
            kernel32 = ctypes.windll.kernel32
            kernel32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
            kernel32.CreateMutexW.restype = wintypes.HANDLE
            kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
            kernel32.CloseHandle.restype = wintypes.BOOL
            kernel32.GetLastError.argtypes = []
            kernel32.GetLastError.restype = wintypes.DWORD

            # Create named mutex with bInitialOwner=False (no thread ownership needed)
            handle = kernel32.CreateMutexW(None, False, self.name)
            last_error = kernel32.GetLastError()

            if not handle:
                logger.error("single_instance_create_mutex_failed", error_code=last_error)
                return False

            if last_error == ERROR_ALREADY_EXISTS:
                logger.warning(
                    "single_instance_conflict_detected",
                    mutex_name=self.name,
                    message="Another instance of the application is already running.",
                )
                kernel32.CloseHandle(handle)
                return False

            self._handle = handle
            self._is_acquired = True
            self._register_atexit()
            logger.info("single_instance_acquired", mutex_name=self.name)
            return True
        except Exception as exc:
            logger.error("single_instance_acquisition_error", error=str(exc))
            return False

    def _acquire_posix(self) -> bool:
        """Acquire advisory file lock on POSIX systems."""
        try:
            import fcntl

            target_dir = self.lock_dir or Path("/tmp")
            target_dir.mkdir(parents=True, exist_ok=True)
            safe_name = self.name.replace("\\", "_").replace("/", "_")
            lock_path = target_dir / f"{safe_name}.lock"
            f = open(lock_path, "a+", encoding="utf-8")
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                self._lock_file = f
                self._is_acquired = True
                self._register_atexit()
                logger.info("single_instance_acquired_posix", lock_path=str(lock_path))
                return True
            except (BlockingIOError, PermissionError):
                logger.warning(
                    "single_instance_conflict_detected_posix",
                    message="Another instance of the application is already running.",
                )
                f.close()
                return False
            except Exception:
                f.close()
                raise
        except Exception as exc:
            logger.error("single_instance_posix_error", error=str(exc))
            return False

    def release(self) -> None:
        """Release the single-instance lock if held."""
        if not self._is_acquired:
            return

        if sys.platform == "win32" and self._handle:
            try:
                import ctypes

                kernel32 = ctypes.windll.kernel32
                kernel32.CloseHandle(self._handle)
            except Exception as exc:
                logger.debug("single_instance_close_error", error=str(exc))
            finally:
                self._handle = None
        elif self._lock_file:
            try:
                import fcntl

                fcntl.flock(self._lock_file, fcntl.LOCK_UN)
                self._lock_file.close()
            except Exception as exc:
                logger.debug("single_instance_posix_close_error", error=str(exc))
            finally:
                self._lock_file = None

        self._is_acquired = False
        logger.info("single_instance_released", mutex_name=self.name)

    def _register_atexit(self) -> None:
        """Ensure lock is released upon process exit."""
        if not self._atexit_registered:
            atexit.register(self.release)
            self._atexit_registered = True

    def __enter__(self) -> bool:
        """Context manager entry, attempts to acquire lock."""
        return self.acquire()

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        """Context manager exit, releases lock."""
        self.release()

    def __del__(self) -> None:
        """Destructor safeguard to ensure Win32 handle cleanup."""
        try:
            if self._is_acquired:
                self.release()
        except Exception:
            pass
