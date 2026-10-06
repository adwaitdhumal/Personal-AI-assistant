"""Memory management window allowing inspection and control of saved user facts."""

from __future__ import annotations

import asyncio
import tkinter as tk
from tkinter import ttk, messagebox
from typing import Any, Callable, List, Optional

from src.config.logging import get_logger
from src.memory.models import Memory, MemoryCategory
from src.ui.desktop.theme import (
    ACCENT_PRIMARY,
    BG_INPUT,
    BG_MAIN,
    BG_PANEL,
    BG_SURFACE,
    FONT_BODY,
    FONT_CAPTION,
    FONT_SMALL,
    FONT_TITLE,
    STATUS_ERROR,
    STATUS_WARNING,
    TEXT_MUTED,
    TEXT_PRIMARY,
)

logger = get_logger("ui.desktop.dialogs.memory")


class MemoryDialog(tk.Toplevel):
    """Window for viewing, searching, and deleting saved memories via MemoryService."""

    def __init__(
        self,
        parent: tk.Misc,
        memory_service: Any,
        async_bridge: Any = None,
    ) -> None:
        super().__init__(parent)
        self.memory_service = memory_service
        self.async_bridge = async_bridge

        self.title("Memory Management — Addy")
        self.geometry("560x520")
        self.minsize(480, 400)
        self.configure(bg=BG_MAIN)
        self.transient(parent.winfo_toplevel() if hasattr(parent, "winfo_toplevel") else parent)

        self._memories: list[Memory] = []
        self._build_ui()
        self.refresh_memories()

    def _build_ui(self) -> None:
        container = tk.Frame(self, bg=BG_MAIN, padx=16, pady=14)
        container.pack(fill=tk.BOTH, expand=True)

        # Header Frame
        header = tk.Frame(container, bg=BG_MAIN)
        header.pack(fill=tk.X, side=tk.TOP, pady=(0, 10))

        tk.Label(
            header,
            text="🧠 Remembered Information",
            font=FONT_TITLE,
            fg=ACCENT_PRIMARY,
            bg=BG_MAIN,
        ).pack(side=tk.LEFT)

        self._count_label = tk.Label(
            header,
            text="0 items",
            font=FONT_SMALL,
            fg=TEXT_MUTED,
            bg=BG_MAIN,
        )
        self._count_label.pack(side=tk.RIGHT)

        # Search Bar & Filter Frame
        filter_frame = tk.Frame(container, bg=BG_PANEL, padx=8, pady=6)
        filter_frame.pack(fill=tk.X, side=tk.TOP, pady=(0, 10))

        tk.Label(
            filter_frame,
            text="Search:",
            font=FONT_CAPTION,
            fg=TEXT_MUTED,
            bg=BG_PANEL,
        ).pack(side=tk.LEFT, padx=(0, 6))

        self._search_var = tk.StringVar()
        self._search_entry = tk.Entry(
            filter_frame,
            textvariable=self._search_var,
            font=FONT_BODY,
            fg=TEXT_PRIMARY,
            bg=BG_INPUT,
            insertbackground=TEXT_PRIMARY,
            relief=tk.FLAT,
        )
        self._search_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 6))
        self._search_entry.bind("<Return>", lambda e: self._handle_search())

        search_btn = tk.Button(
            filter_frame,
            text="Search",
            font=FONT_SMALL,
            fg=TEXT_PRIMARY,
            bg=BG_SURFACE,
            activebackground=BG_PANEL,
            activeforeground=TEXT_PRIMARY,
            relief=tk.FLAT,
            command=self._handle_search,
        )
        search_btn.pack(side=tk.LEFT, padx=(0, 4))

        reset_btn = tk.Button(
            filter_frame,
            text="Reset",
            font=FONT_SMALL,
            fg=TEXT_MUTED,
            bg=BG_SURFACE,
            activebackground=BG_PANEL,
            activeforeground=TEXT_PRIMARY,
            relief=tk.FLAT,
            command=self.refresh_memories,
        )
        reset_btn.pack(side=tk.LEFT)

        # Scrollable Memory List Canvas
        list_container = tk.Frame(container, bg=BG_MAIN)
        list_container.pack(fill=tk.BOTH, expand=True, side=tk.TOP, pady=(0, 10))

        self._canvas = tk.Canvas(list_container, bg=BG_MAIN, highlightthickness=0)
        self._scrollbar = tk.Scrollbar(list_container, orient=tk.VERTICAL, command=self._canvas.yview)
        self._cards_frame = tk.Frame(self._canvas, bg=BG_MAIN)

        self._cards_window = self._canvas.create_window((0, 0), window=self._cards_frame, anchor="nw")
        self._canvas.configure(xscrollcommand=None, yscrollcommand=self._scrollbar.set)

        self._canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self._scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        self._cards_frame.bind(
            "<Configure>",
            lambda e: self._canvas.configure(scrollregion=self._canvas.bbox("all")),
        )
        self._canvas.bind(
            "<Configure>",
            lambda e: self._canvas.itemconfig(self._cards_window, width=e.width),
        )

        # Footer Actions Frame
        footer = tk.Frame(container, bg=BG_MAIN)
        footer.pack(fill=tk.X, side=tk.BOTTOM)

        clear_btn = tk.Button(
            footer,
            text="Clear All Memories…",
            font=FONT_SMALL,
            fg=STATUS_ERROR,
            bg=BG_SURFACE,
            activebackground=BG_PANEL,
            activeforeground=STATUS_ERROR,
            relief=tk.FLAT,
            padx=10,
            pady=4,
            command=self._handle_clear_all,
        )
        clear_btn.pack(side=tk.LEFT)

        close_btn = tk.Button(
            footer,
            text="Close",
            font=FONT_BODY,
            fg=TEXT_PRIMARY,
            bg=BG_SURFACE,
            activebackground=BG_PANEL,
            activeforeground=TEXT_PRIMARY,
            relief=tk.FLAT,
            padx=14,
            pady=4,
            command=self.destroy,
        )
        close_btn.pack(side=tk.RIGHT)

    def refresh_memories(self) -> None:
        """Fetch and reload all memories from MemoryService."""
        self._search_var.set("")
        if not self.memory_service:
            self._render_cards([])
            return

        async def _fetch() -> list[Memory]:
            return await self.memory_service.list_memories(limit=100)

        if self.async_bridge and self.async_bridge.is_running:
            self.async_bridge.run_coroutine(_fetch(), on_success=self._render_cards)
        else:
            # Synchronous or direct execution fallback for unit tests
            try:
                loop = asyncio.get_event_loop()
                memories = loop.run_until_complete(_fetch()) if loop.is_running() else asyncio.run(_fetch())
                self._render_cards(memories)
            except Exception as exc:
                logger.debug("memory_fetch_fallback_error", error=str(exc))
                self._render_cards([])

    def _handle_search(self) -> None:
        query = self._search_var.get().strip()
        if not query:
            self.refresh_memories()
            return

        if not self.memory_service:
            return

        async def _search() -> list[Memory]:
            results = await self.memory_service.search_memories(query=query, limit=50)
            return [r.memory for r in results]

        if self.async_bridge and self.async_bridge.is_running:
            self.async_bridge.run_coroutine(_search(), on_success=self._render_cards)
        else:
            try:
                loop = asyncio.get_event_loop()
                memories = loop.run_until_complete(_search()) if loop.is_running() else asyncio.run(_search())
                self._render_cards(memories)
            except Exception as exc:
                logger.debug("memory_search_error", error=str(exc))
                self._render_cards([])

    def _render_cards(self, memories: list[Memory]) -> None:
        self._memories = memories
        self._count_label.config(text=f"{len(memories)} item{'s' if len(memories) != 1 else ''}")

        for child in self._cards_frame.winfo_children():
            child.destroy()

        if not memories:
            empty_lbl = tk.Label(
                self._cards_frame,
                text="No memories stored yet.\n\nTell Addy \"Remember that...\" to save preferences.",
                font=FONT_CAPTION,
                fg=TEXT_MUTED,
                bg=BG_MAIN,
                pady=40,
            )
            empty_lbl.pack(fill=tk.BOTH, expand=True)
            return

        for mem in memories:
            card = tk.Frame(self._cards_frame, bg=BG_SURFACE, padx=10, pady=8)
            card.pack(fill=tk.X, expand=True, pady=4)

            # Card Header: Category & Key
            top_row = tk.Frame(card, bg=BG_SURFACE)
            top_row.pack(fill=tk.X, side=tk.TOP, pady=(0, 4))

            cat_val = mem.category.value if hasattr(mem.category, "value") else str(mem.category)
            tk.Label(
                top_row,
                text=cat_val.upper(),
                font=FONT_SMALL,
                fg=ACCENT_PRIMARY,
                bg=BG_PANEL,
                padx=5,
                pady=1,
            ).pack(side=tk.LEFT, padx=(0, 6))

            key_val = getattr(mem, "key", None) or (mem.metadata.get("key") if hasattr(mem, "metadata") and mem.metadata else None) or mem.id[:8]
            tk.Label(
                top_row,
                text=f"ref: {key_val}",
                font=FONT_SMALL,
                fg=TEXT_MUTED,
                bg=BG_SURFACE,
            ).pack(side=tk.LEFT)

            del_btn = tk.Button(
                top_row,
                text="✕ Delete",
                font=FONT_SMALL,
                fg=STATUS_ERROR,
                bg=BG_PANEL,
                activebackground=BG_SURFACE,
                activeforeground=STATUS_ERROR,
                relief=tk.FLAT,
                padx=4,
                pady=1,
                command=lambda mid=mem.id: self._handle_delete(mid),
            )
            del_btn.pack(side=tk.RIGHT)

            # Content
            tk.Label(
                card,
                text=mem.content,
                font=FONT_BODY,
                fg=TEXT_PRIMARY,
                bg=BG_SURFACE,
                justify=tk.LEFT,
                wraplength=480,
                anchor="w",
            ).pack(fill=tk.X, side=tk.TOP)

    def _handle_delete(self, memory_id: str) -> None:
        if not messagebox.askyesno("Delete Memory", "Are you sure you want to delete this memory?", parent=self):
            return

        async def _delete() -> bool:
            return await self.memory_service.delete_memory(memory_id)

        def _on_done(success: bool) -> None:
            self.refresh_memories()

        if self.async_bridge and self.async_bridge.is_running:
            self.async_bridge.run_coroutine(_delete(), on_success=_on_done)
        else:
            try:
                loop = asyncio.get_event_loop()
                if loop.is_running():
                    loop.run_until_complete(_delete())
                else:
                    asyncio.run(_delete())
                self.refresh_memories()
            except Exception as exc:
                logger.debug("delete_memory_error", error=str(exc))

    def _handle_clear_all(self) -> None:
        if not messagebox.askyesno(
            "Clear All Memories",
            "Are you sure you want to permanently clear ALL saved memories?\nThis action cannot be undone.",
            parent=self,
        ):
            return

        async def _clear() -> int:
            return await self.memory_service.clear_memories()

        def _on_done(count: int) -> None:
            self.refresh_memories()

        if self.async_bridge and self.async_bridge.is_running:
            self.async_bridge.run_coroutine(_clear(), on_success=_on_done)
        else:
            try:
                loop = asyncio.get_event_loop()
                if loop.is_running():
                    loop.run_until_complete(_clear())
                else:
                    asyncio.run(_clear())
                self.refresh_memories()
            except Exception as exc:
                logger.debug("clear_memories_error", error=str(exc))
