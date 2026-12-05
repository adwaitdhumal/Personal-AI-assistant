"""Text normalization for speech synthesis (TTS).

Converts LLM responses, system text, and formatted Markdown into clean,
natural spoken language for TTS engines like Windows SAPI.
"""

from __future__ import annotations

import re


def normalize_for_speech(text: str) -> str:
    """Normalize text into natural, spoken phrasing for TTS.

    Pure function that transforms raw text and Markdown into clean speech:
    - Eliminates Markdown headers, bold, italics, strikethrough, blockquotes, horizontal rules.
    - Extracts display text from Markdown links while stripping target URLs.
    - Preserves standalone URLs, currency, percentages, and numbers.
    - Strips code block fences and inline backticks while retaining code text.
    - Converts bullet points and lists to spoken sentences with natural pauses.
    - Replaces literal escaped newlines/tabs (`\\n`, `\\t`) and collapses excess whitespace.
    - Replaces stray backslashes to prevent speech engines from pronouncing 'backslash'.
    - Ensures sentences separated by line breaks pause naturally.

    Args:
        text: Raw response string to be spoken.

    Returns:
        Clean, speech-friendly text string.
    """
    if not text or not text.strip():
        return ""

    # 1. Unescape literal escaped newlines and tabs if present as raw strings (e.g. from JSON)
    clean = text.replace("\\r\\n", "\n").replace("\\r", "\n").replace("\\n", "\n").replace("\\t", " ")

    # 2. Markdown images: ![alt text](url) -> alt text
    clean = re.sub(r"!\[([^\]]*)\]\([^\)]+\)", r"\1", clean)

    # 3. Markdown links: [display text](url) -> display text
    clean = re.sub(r"\[([^\]]+)\]\([^\)]+\)", r"\1", clean)

    # 4. Fenced code blocks: remove ```language and ```
    clean = re.sub(r"```[a-zA-Z0-9_-]*\n?", "", clean)
    clean = clean.replace("```", "")

    # 5. Inline code: `code` -> code
    clean = re.sub(r"`([^`]+)`", r"\1", clean)
    clean = clean.replace("`", "")

    # 6. Markdown headers: # Heading -> Heading
    clean = re.sub(r"^\s*#{1,6}\s+", "", clean, flags=re.MULTILINE)

    # 7. Blockquotes and horizontal rules
    clean = re.sub(r"^\s*[-*_]{3,}\s*$", "", clean, flags=re.MULTILINE)
    clean = re.sub(r"^\s*>\s*", "", clean, flags=re.MULTILINE)

    # 8. Unordered list markers (*, -, +) at line starts
    clean = re.sub(r"^\s*[-*+]\s+", "", clean, flags=re.MULTILINE)

    # 9. Bold and Italic:
    # ***bold italic*** -> bold italic
    clean = re.sub(r"\*\*\*([^*]+)\*\*\*", r"\1", clean)
    # **bold** -> bold
    clean = re.sub(r"\*\*([^*]+)\*\*", r"\1", clean)
    # *italic* -> italic
    clean = re.sub(r"\*([^*]+)\*", r"\1", clean)
    # ___bold italic___ -> bold italic
    clean = re.sub(r"___([^_]+)___", r"\1", clean)
    # __bold__ -> bold
    clean = re.sub(r"__([^_]+)__", r"\1", clean)
    # _italic_ -> italic (only if isolated by word boundaries or punctuation)
    clean = re.sub(r"(?<!\w)_([^_]+)_(?!\w)", r"\1", clean)
    # ~~strikethrough~~ -> strikethrough
    clean = re.sub(r"~~([^~]+)~~", r"\1", clean)

    # 10. Escaped characters: \* -> *, \_ -> _, etc.
    clean = re.sub(r"\\([*#_`\[\]()\\~-])", r"\1", clean)

    # 11. Stray backslashes: replace with a space so SAPI doesn't pronounce 'backslash'
    clean = clean.replace("\\", " ")

    # 12. Process lines: strip and ensure sentence endings have a punctuation pause
    lines = [line.strip() for line in clean.split("\n")]
    filtered_lines = [line for line in lines if line]

    if not filtered_lines:
        return ""

    punctuated_lines: list[str] = []
    for line in filtered_lines:
        # If line does not end with sentence-terminating or pause punctuation (accounting for closing quotes), append a period
        stripped_end = line.rstrip("\"'”’")
        if stripped_end and stripped_end[-1] not in ".!?—:;,":
            line += "."
        punctuated_lines.append(line)

    result = " ".join(punctuated_lines)

    # 13. Conversational filler: strip common leading/trailing filler phrases for voice
    orig_res = result
    stripped_leading = re.sub(
        r"^(?:certainly|sure thing|sure|of course|absolutely|gladly|no problem|ok|okay|alright)[!,.]*\s*(?:i(?:'ve| have)?(?:\s+gone ahead and)?\s*)?",
        "",
        result,
        flags=re.IGNORECASE,
    )
    if stripped_leading.strip(".?! "):
        result = stripped_leading
        if result and result[0].islower():
            result = result[0].upper() + result[1:]

    result = re.sub(
        r"(?:[\.\!\?]\s*)?(?:is\s+there\s+anything\s+else\s+(?:i\s+can\s+(?:help|do)(?:\s+(?:you\s+with|for\s+you))?|you\s+need))\??\s*$",
        ".",
        result,
        flags=re.IGNORECASE,
    )
    result = re.sub(
        r"(?:[\.\!\?]\s*)?(?:let\s+me\s+know\s+if\s+you\s+(?:need|have)(?:\s+any(?:thing)?)?\s+(?:else|questions|more\s+help|further\s+assistance))[\.\!]?\s*$",
        ".",
        result,
        flags=re.IGNORECASE,
    )

    # 14. Collapse multiple spaces and trim
    result = re.sub(r"[ \t]+", " ", result).strip()

    return result

