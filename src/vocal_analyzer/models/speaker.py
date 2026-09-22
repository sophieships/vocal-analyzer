"""Speaker reference identifiers shared by adapters and analysis settings."""

from typing import Final

_MAX_NAME_LENGTH: Final[int] = 64
_ALLOWED_NAME_CHARS: Final[frozenset[str]] = frozenset("abcdefghijklmnopqrstuvwxyz0123456789-_")


def sanitize_name(name: str) -> str:
    """Return ``name`` validated and normalised.

    Rules:
      - lower-case ASCII alphanumeric / hyphen / underscore only
      - non-empty, max 64 characters
      - no dotfile names, no path separators

    Raises:
        ValueError: name does not satisfy the rules. The caller is
            expected to surface the message to the user; the CLI
            enrollment command relies on this.
    """
    if not isinstance(name, str):
        raise ValueError("enrollment name must be a string")
    lowered = name.strip().lower()
    if not lowered:
        raise ValueError("enrollment name must not be empty")
    if len(lowered) > _MAX_NAME_LENGTH:
        raise ValueError(
            f"enrollment name must be {_MAX_NAME_LENGTH} characters or fewer, got {len(lowered)}"
        )
    if lowered.startswith("."):
        raise ValueError("enrollment name must not start with a dot")
    if "/" in lowered or "\\" in lowered:
        raise ValueError("enrollment name must not contain path separators")
    for ch in lowered:
        if ch not in _ALLOWED_NAME_CHARS:
            raise ValueError(
                f"enrollment name may only contain lowercase letters, digits, "
                f"hyphens, and underscores; got {ch!r}"
            )
    return lowered
