"""Unit tests for text normalization for speech synthesis (TTS)."""

from __future__ import annotations

import pytest

from src.voice.tts.normalizer import normalize_for_speech


class TestNormalizeForSpeech:
    """Tests for normalize_for_speech pure function."""

    # 1. Empty and whitespace inputs
    def test_empty_string_returns_empty(self) -> None:
        assert normalize_for_speech("") == ""

    def test_whitespace_only_returns_empty(self) -> None:
        assert normalize_for_speech("   \n\t  ") == ""

    # 2. Ordinary natural-language responses
    def test_natural_language_sentence(self) -> None:
        text = "Hello there! How can I assist you today?"
        assert normalize_for_speech(text) == "Hello there! How can I assist you today?"

    def test_simple_acknowledgment(self) -> None:
        assert normalize_for_speech("I am ready.") == "I am ready."

    # 3. Newlines and sentence pauses
    def test_newlines_with_existing_punctuation(self) -> None:
        text = "I have opened Spotify for you.\nEnjoy your favorite music!"
        expected = "I have opened Spotify for you. Enjoy your favorite music!"
        assert normalize_for_speech(text) == expected

    def test_newlines_without_punctuation_adds_sentence_pause(self) -> None:
        text = "Line one without punctuation\nLine two follows here"
        expected = "Line one without punctuation. Line two follows here."
        assert normalize_for_speech(text) == expected

    def test_multiple_consecutive_newlines_collapsed(self) -> None:
        text = "First paragraph.\n\n\n\nSecond paragraph."
        expected = "First paragraph. Second paragraph."
        assert normalize_for_speech(text) == expected

    # 4. Quotes
    def test_double_quotes_dialogue(self) -> None:
        text = 'Addy replied, "The weather in New York is sunny today."'
        expected = 'Addy replied, "The weather in New York is sunny today."'
        assert normalize_for_speech(text) == expected

    def test_double_quotes_without_trailing_period(self) -> None:
        text = 'She said "hello"'
        expected = 'She said "hello".'
        assert normalize_for_speech(text) == expected

    def test_single_quotes_and_apostrophes(self) -> None:
        text = "It's a great day, isn't it?"
        assert normalize_for_speech(text) == "It's a great day, isn't it?"

    # 5. Backslashes and literal escape sequences
    def test_literal_escaped_newline_string(self) -> None:
        # Literal two-character sequence '\\n' from raw JSON
        text = "Opened Notepad.\\nReady for input."
        expected = "Opened Notepad. Ready for input."
        assert normalize_for_speech(text) == expected

    def test_literal_escaped_tab_string(self) -> None:
        text = "Task:\\tcompleted successfully."
        expected = "Task: completed successfully."
        assert normalize_for_speech(text) == expected

    def test_stray_backslashes_removed(self) -> None:
        text = "Option A \\ Option B \\ Option C."
        expected = "Option A Option B Option C."
        assert normalize_for_speech(text) == expected

    def test_escaped_markdown_characters(self) -> None:
        text = r"Here is an escaped item: \*item\* and \[bracket\]."
        expected = "Here is an escaped item: item and [bracket]."
        assert normalize_for_speech(text) == expected

    # 6. Markdown formatting
    def test_markdown_bold_and_italics(self) -> None:
        text = "I have launched **Spotify** with *high* volume and ***maximum*** clarity."
        expected = "I have launched Spotify with high volume and maximum clarity."
        assert normalize_for_speech(text) == expected

    def test_markdown_strikethrough(self) -> None:
        text = "That was ~~incorrect~~ corrected now."
        expected = "That was incorrect corrected now."
        assert normalize_for_speech(text) == expected

    def test_markdown_headers(self) -> None:
        text = "### System Status\nEverything is operational."
        expected = "System Status. Everything is operational."
        assert normalize_for_speech(text) == expected

    def test_markdown_blockquotes(self) -> None:
        text = "> Important notice: server restart at midnight."
        expected = "Important notice: server restart at midnight."
        assert normalize_for_speech(text) == expected

    def test_markdown_horizontal_rules(self) -> None:
        text = "Section 1\n---\nSection 2"
        expected = "Section 1. Section 2."
        assert normalize_for_speech(text) == expected

    def test_markdown_bullet_lists(self) -> None:
        text = "Your tasks today:\n* Review pull requests\n- Run smoke tests\n+ Deploy release"
        expected = "Your tasks today: Review pull requests. Run smoke tests. Deploy release."
        assert normalize_for_speech(text) == expected

    # 7. Links and URLs
    def test_markdown_links_extract_display_text(self) -> None:
        text = "You can view the document at [Project Documentation](https://example.com/docs)."
        expected = "You can view the document at Project Documentation."
        assert normalize_for_speech(text) == expected

    def test_markdown_image_extracts_alt_text(self) -> None:
        text = "Here is the diagram: ![Architecture Flow](https://example.com/arch.png)"
        expected = "Here is the diagram: Architecture Flow."
        assert normalize_for_speech(text) == expected

    def test_standalone_urls_preserved(self) -> None:
        text = "Visit https://spotify.com for your web player."
        expected = "Visit https://spotify.com for your web player."
        assert normalize_for_speech(text) == expected

    # 8. Code formatting
    def test_inline_code_stripped_of_backticks(self) -> None:
        text = "Run `notepad.exe` or `calc.exe` to continue."
        expected = "Run notepad.exe or calc.exe to continue."
        assert normalize_for_speech(text) == expected

    def test_fenced_code_block_stripped(self) -> None:
        text = "Here is your script:\n```python\nimport sys\nprint(sys.version)\n```\nAll done!"
        expected = "Here is your script: import sys. print(sys.version). All done!"
        assert normalize_for_speech(text) == expected

    # 9. Numbers and Currency
    def test_integers_decimals_percentages(self) -> None:
        text = "Temperature is 72.5 degrees with 99.9% uptime across 1,000 servers."
        expected = "Temperature is 72.5 degrees with 99.9% uptime across 1,000 servers."
        assert normalize_for_speech(text) == expected

    def test_currency_symbols(self) -> None:
        text = "The subscription costs $9.99 per month, or €10 in Europe and £8 in the UK."
        expected = "The subscription costs $9.99 per month, or €10 in Europe and £8 in the UK."
        assert normalize_for_speech(text) == expected

    # 10. Conversational filler stripping
    def test_leading_conversational_filler_stripped(self) -> None:
        assert normalize_for_speech("Certainly! Opening Brave.") == "Opening Brave."
        assert normalize_for_speech("Sure thing! Volume set to 50%.") == "Volume set to 50%."
        assert normalize_for_speech("Of course, here is the answer.") == "Here is the answer."
        assert normalize_for_speech("Absolutely! Spotify is launched.") == "Spotify is launched."

    def test_trailing_conversational_filler_stripped(self) -> None:
        assert (
            normalize_for_speech("Volume set to 50%. Is there anything else I can help you with?")
            == "Volume set to 50%."
        )
        assert (
            normalize_for_speech("Found report.pdf. Let me know if you need more help!")
            == "Found report.pdf."
        )
        assert (
            normalize_for_speech("Opened Notepad. Is there anything else you need?")
            == "Opened Notepad."
        )

