"""Unit tests for FastPathRouter deterministic command routing."""

from __future__ import annotations

import pytest

from src.agent.orchestrator.fast_path import FastPathRouter


class TestFastPathRouter:
    """Tests for FastPathRouter pattern recognition and dispatching."""

    @pytest.fixture
    def router(self) -> FastPathRouter:
        return FastPathRouter()

    # --- Volume: Set ---
    def test_volume_set_percentage_phrasings(self, router: FastPathRouter) -> None:
        phrasings = [
            "turn the system volume to 100%",
            "set volume to 100%",
            "increase volume to 100%",
            "raise volume to 100%",
            "change volume to 100%",
            "volume to 100%",
            "volume 100%",
            "volume 100",
            "set volume 75",
            "adjust volume to 25%",
        ]
        for phrase in phrasings:
            route = router.match(phrase)
            assert route is not None, f"Failed to match: {phrase}"
            assert route.tool_name == "manage_volume"
            assert route.arguments is not None
            assert route.arguments["action"] == "set"
            assert isinstance(route.arguments["level_percent"], int)

    def test_volume_special_named_levels(self, router: FastPathRouter) -> None:
        # Full / max
        route_full = router.match("full volume")
        assert route_full is not None
        assert route_full.arguments == {"action": "set", "level_percent": 100}

        route_max = router.match("max volume")
        assert route_max is not None
        assert route_max.arguments == {"action": "set", "level_percent": 100}

        # Half
        route_half = router.match("half volume")
        assert route_half is not None
        assert route_half.arguments == {"action": "set", "level_percent": 50}

        # Min / Zero
        route_min = router.match("min volume")
        assert route_min is not None
        assert route_min.arguments == {"action": "set", "level_percent": 0}

    # --- Volume: Get ---
    def test_volume_get_queries(self, router: FastPathRouter) -> None:
        queries = [
            "what is the volume",
            "what's the volume",
            "what is the system volume?",
            "get volume",
            "current volume",
            "check volume",
        ]
        for query in queries:
            route = router.match(query)
            assert route is not None, f"Failed to match query: {query}"
            assert route.tool_name == "manage_volume"
            assert route.arguments == {"action": "get"}

    # --- Volume: Mute / Unmute / Toggle ---
    def test_volume_mute_unmute_toggle(self, router: FastPathRouter) -> None:
        route_mute = router.match("mute")
        assert route_mute is not None
        assert route_mute.arguments == {"action": "mute"}

        route_unmute = router.match("unmute sound")
        assert route_unmute is not None
        assert route_unmute.arguments == {"action": "unmute"}

        route_toggle = router.match("toggle mute")
        assert route_toggle is not None
        assert route_toggle.arguments == {"action": "toggle_mute"}

    # --- App Launch ---
    def test_app_launch_phrasings(self, router: FastPathRouter) -> None:
        apps = ["notepad", "spotify", "brave", "calculator", "terminal"]
        for app in apps:
            route = router.match(f"open {app}")
            assert route is not None
            assert route.tool_name == "open_application"
            assert route.arguments == {"application": app}

            route_launch = router.match(f"launch {app}")
            assert route_launch is not None
            assert route_launch.tool_name == "open_application"
            assert route_launch.arguments == {"application": app}

    # --- Date and Time ---
    def test_date_and_time_queries(self, router: FastPathRouter) -> None:
        route_time = router.match("what time is it?")
        assert route_time is not None
        assert route_time.direct_response is not None
        assert "The current time is" in route_time.direct_response

        route_date = router.match("what is today's date?")
        assert route_date is not None
        assert route_date.direct_response is not None
        assert "Today is" in route_date.direct_response

    # --- File Search ---
    def test_file_search_phrasings(self, router: FastPathRouter) -> None:
        file_queries = [
            ("find file resume.pdf", "resume.pdf"),
            ("search for resume.pdf", "resume.pdf"),
            ("locate my document budget.xlsx", "budget.xlsx"),
            ("find files named notes", "notes"),
            ("find my file named project_plan", "project_plan"),
        ]
        for query, expected_target in file_queries:
            route = router.match(query)
            assert route is not None, f"Failed to match file search: {query}"
            assert route.tool_name == "search_files"
            assert route.arguments == {"query": expected_target}


    # --- Ambiguous / Open-ended (Must Fall Through to LLM) ---
    def test_non_deterministic_requests_return_none(self, router: FastPathRouter) -> None:
        non_fast_queries = [
            "who created Python?",
            "tell me a programming joke",
            "search the web for artificial intelligence news",
            "how do I install docker on windows?",
            "write a python function to compute fibonacci",
            "why is the sky blue?",
        ]
        for query in non_fast_queries:
            route = router.match(query)
            assert route is None, f"Query '{query}' should not have matched fast path!"

