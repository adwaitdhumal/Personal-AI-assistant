"""Asynchronous bridge for Tkinter desktop applications.

Executes asynchronous coroutines (LLM streaming, voice processing, tools, planning)
on a dedicated background asyncio event loop thread while safely marshaling events
and callbacks back to the Tk main thread without freezing the UI.
"""

from __future__ import annotations

import asyncio
import queue
import threading
from typing import Any, Awaitable, Callable, Coroutine, TypeVar
import tkinter as tk

from src.config.logging import get_logger

T = TypeVar("T")
logger = get_logger("ui.desktop.async_bridge")


class AsyncBridge:
    """Thread-safe bridge connecting Tkinter mainloop with background asyncio execution."""

    def __init__(self, root: tk.Misc | None = None) -> None:
        self._root = root
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._running = False
        self._tasks: set[asyncio.Task[Any]] = set()
        self._ui_queue: queue.Queue[tuple[Callable[..., Any], tuple[Any, ...], dict[str, Any]]] = queue.Queue()
        self._started_event = threading.Event()
        self._poll_id: str | None = None

    @property
    def is_running(self) -> bool:
        """True if the background event loop is running."""
        return self._running and self._loop is not None and self._loop.is_running()

    @property
    def loop(self) -> asyncio.AbstractEventLoop | None:
        """The active background event loop."""
        return self._loop

    def set_root(self, root: tk.Misc) -> None:
        """Assign the Tk root widget used for dispatching UI thread callbacks."""
        self._root = root
        self._schedule_poll()

    def _schedule_poll(self) -> None:
        """Schedule periodic drain of the UI queue on Tk main thread."""
        if self._root:
            try:
                self._poll_id = self._root.after(20, self._process_ui_queue)
            except Exception:
                pass

    def _process_ui_queue(self) -> None:
        """Internal callback to drain the UI queue and reschedule."""
        self.drain_ui_queue()
        self._schedule_poll()

    def drain_ui_queue(self) -> None:
        """Process all pending UI callbacks in the queue (thread-safe, called on UI thread)."""
        while not self._ui_queue.empty():
            try:
                callback, args, kwargs = self._ui_queue.get_nowait()
                callback(*args, **kwargs)
            except queue.Empty:
                break
            except Exception as exc:
                logger.error("ui_callback_execution_failed", error=str(exc))

    def start(self) -> None:
        """Start the background event loop on a dedicated daemon thread."""
        if self._running:
            return

        self._running = True
        self._started_event.clear()
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(
            target=self._run_loop,
            name="AddyAsyncWorker",
            daemon=True,
        )
        self._thread.start()
        self._started_event.wait(timeout=5.0)
        logger.info("async_bridge_started")

    def _run_loop(self) -> None:
        """Thread worker target running the asyncio loop."""
        if not self._loop:
            return
        asyncio.set_event_loop(self._loop)
        self._started_event.set()
        try:
            self._loop.run_forever()
        finally:
            # Cancel remaining tasks on loop exit
            pending = asyncio.all_tasks(self._loop)
            for task in pending:
                task.cancel()
            if pending:
                self._loop.run_until_complete(
                    asyncio.gather(*pending, return_exceptions=True)
                )
            self._loop.close()
            logger.info("async_bridge_loop_closed")

    def stop(self) -> None:
        """Stop the background event loop and join the worker thread."""
        if not self._running or not self._loop:
            return

        self._running = False
        if self._root and self._poll_id:
            try:
                self._root.after_cancel(self._poll_id)
            except Exception:
                pass
            self._poll_id = None
        self._root = None

        while not self._ui_queue.empty():
            try:
                self._ui_queue.get_nowait()
            except queue.Empty:
                break

        for task in list(self._tasks):
            if not task.done():
                self._loop.call_soon_threadsafe(task.cancel)

        self._loop.call_soon_threadsafe(self._loop.stop)
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        logger.info("async_bridge_stopped")

    def call_on_ui(self, callback: Callable[..., Any], *args: Any, **kwargs: Any) -> None:
        """Safely schedule a callback to run on the Tk main thread."""
        if not self._running:
            return
        self._ui_queue.put((callback, args, kwargs))
        if self._root:
            try:
                self._root.event_generate("<<AsyncBridgeCall>>", when="tail")
            except Exception:
                pass
        else:
            # Fallback if no root is registered (e.g. headless tests)
            self.drain_ui_queue()

    def run_coroutine(
        self,
        coro: Coroutine[Any, Any, T],
        on_success: Callable[[T], Any] | None = None,
        on_error: Callable[[BaseException], Any] | None = None,
    ) -> asyncio.Task[T] | None:
        """Submit a coroutine to run on the background loop with UI callbacks.

        Args:
            coro: The coroutine to execute.
            on_success: UI callback invoked with result when coroutine completes.
            on_error: UI callback invoked with exception if coroutine fails.

        Returns:
            The background asyncio.Task, or None if bridge is not running.
        """
        if not self._running or not self._loop or not self._loop.is_running():
            logger.error("cannot_run_coroutine_bridge_stopped")
            if on_error:
                self.call_on_ui(on_error, RuntimeError("Async bridge is not running"))
            return None

        async def _wrapper() -> T:
            try:
                res = await coro
                if on_success:
                    self.call_on_ui(on_success, res)
                return res
            except asyncio.CancelledError:
                logger.debug("coroutine_cancelled")
                raise
            except BaseException as exc:
                logger.error("coroutine_failed", error=str(exc), error_type=type(exc).__name__)
                if on_error:
                    self.call_on_ui(on_error, exc)
                raise

        future = asyncio.run_coroutine_threadsafe(_wrapper(), self._loop)
        # Note: future is a concurrent.futures.Future
        return future  # type: ignore[return-value]

    async def prompt_ui_decision(
        self,
        ui_prompt_func: Callable[[asyncio.Future[bool]], Any],
    ) -> bool:
        """Request a decision from the UI thread (e.g. user confirmation dialog).

        Creates an asyncio.Future on the background loop, dispatches the prompt
        to the UI thread, and awaits the user's response.
        """
        loop = asyncio.get_running_loop()
        future: asyncio.Future[bool] = loop.create_future()

        # Schedule prompt on UI thread, passing the future
        self.call_on_ui(ui_prompt_func, future)

        # Await decision from UI
        return await future
