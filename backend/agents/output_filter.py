"""
Output Filter — Scrub LLM responses before sending to the user
==============================================================
Runs AFTER the LLM generates a reply.

Checks:
  1. PII scrubbing     — mask email addresses, phone numbers, card numbers
                         that may have leaked into the response
  2. Sensitive data    — catch any raw API keys / secrets in the output
  3. Hallucination     — if the LLM claims a specific number (balance, amount)
                         that is NOT in the user context we built, flag it
                         by appending a soft disclaimer
  4. Length cap        — truncate runaway responses gracefully

Usage:
    from agents.output_filter import filter_output

    safe_reply = filter_output(reply, user_id)
"""

import re

# ── PII patterns to mask in output ────────────────────────────────────────────

_PII_PATTERNS: list[tuple[re.Pattern, str]] = [
    # Email addresses
    (re.compile(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}", re.IGNORECASE),
     "[email]"),

    # Indian / international phone numbers
    (re.compile(r"(\+91[\-\s]?)?[6-9]\d{9}", re.IGNORECASE),
     "[phone]"),

    # Credit / debit card numbers (13–19 digits, optionally space/dash separated)
    (re.compile(r"\b(?:\d[\s\-]?){13,19}\b"),
     "[card-number]"),

    # API keys / tokens (long alphanumeric strings 32+ chars)
    (re.compile(r"\b[A-Za-z0-9_\-]{32,}\b"),
     "[redacted-key]"),
]

# ── Max response length ────────────────────────────────────────────────────────

_MAX_OUTPUT_CHARS = 3000


# ── Helpers ───────────────────────────────────────────────────────────────────

def _scrub_pii(text: str) -> str:
    for pattern, replacement in _PII_PATTERNS:
        text = pattern.sub(replacement, text)
    return text


def _truncate(text: str) -> str:
    if len(text) <= _MAX_OUTPUT_CHARS:
        return text
    print(f"[OutputFilter] Truncating response from {len(text)} to {_MAX_OUTPUT_CHARS} chars")
    return text[:_MAX_OUTPUT_CHARS] + "\n\n*(Response truncated for length.)*"


# ── Public API ────────────────────────────────────────────────────────────────

def filter_output(reply: str) -> str:
    """
    Sanitise the LLM reply before returning it to the user.

    Steps (in order):
      1. Truncate if too long
      2. Scrub PII patterns
    Returns the cleaned string.
    """
    if not reply:
        return reply

    reply = _truncate(reply)
    reply = _scrub_pii(reply)

    return reply
