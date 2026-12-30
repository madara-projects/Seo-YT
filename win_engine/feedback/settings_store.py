"""Creator settings kept on this device, starting with the channel-wide description footer.

Each setting is one row of ``app_settings`` (schema version 14). Settings are
local: they are not cloud-synced, backups keep them, and a database reset keeps
them as it keeps the channel connection.

The description footer is the creator's own closing lines: the music credit
(for example "Piano: "Salamander Grand Piano V3" by Alexander Holm, licensed
under CC BY 3.0"), a subscribe line, links. It is never part of a generated
package. History stores the generated description alone and the quality gate
checks that alone; the footer is joined on when a package is shown or copied
(``upload_description``), so editing the footer changes every package, old
ones included, and a credit can no longer be forgotten on one upload.
"""

from __future__ import annotations

import logging
import re
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:  # history_store imports a great deal; only its type is needed here
    from win_engine.feedback.history_store import HistoryStore

logger = logging.getLogger(__name__)

DESCRIPTION_FOOTER_KEY = "description_footer"
# Room for a credit, a subscribe line and a handful of links, while most of
# YouTube's 5,000 characters stay with the generated description.
DESCRIPTION_FOOTER_MAX_LENGTH = 1500
# YouTube refuses a longer description (Studio counts characters).
YOUTUBE_DESCRIPTION_LIMIT = 5000

FOOTER_UNREADABLE_WARNING = (
    "The channel footer in Settings could not be read, so it is not included here. "
    "Add it by hand before you upload."
)


class SettingsStore:
    """Read and write creator settings; every connection is closed when its block ends."""

    def __init__(self, history: HistoryStore) -> None:
        # The HistoryStore has prepared (migrated) the database, and its
        # connections come from migrations.connect_managed, which closes the
        # file handle on exit: an open handle keeps the file locked on Windows.
        self.history = history

    def get(self, key: str) -> dict[str, str] | None:
        """``{"value": ..., "updated_at": ...}`` for a stored setting, or None."""
        with self.history._connect() as connection:
            row = connection.execute("SELECT value, updated_at FROM app_settings WHERE key = ?", (key,)).fetchone()
        return {"value": str(row[0]), "updated_at": str(row[1])} if row else None

    def set(self, key: str, value: str) -> dict[str, str]:
        updated_at = datetime.now(timezone.utc).isoformat()
        with self.history._connect() as connection:
            connection.execute(
                """INSERT INTO app_settings (key, value, updated_at) VALUES (?, ?, ?)
                   ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at""",
                (key, value, updated_at),
            )
        return {"value": value, "updated_at": updated_at}

    def delete(self, key: str) -> None:
        with self.history._connect() as connection:
            connection.execute("DELETE FROM app_settings WHERE key = ?", (key,))

    def description_footer(self) -> dict[str, str | None]:
        """The footer and when it was saved; ``{"footer": "", "updated_at": None}`` when none is set."""
        stored = self.get(DESCRIPTION_FOOTER_KEY)
        if not stored or not stored["value"].strip():
            return {"footer": "", "updated_at": None}
        return {"footer": stored["value"], "updated_at": stored["updated_at"]}

    def set_description_footer(self, footer: str) -> dict[str, str | None]:
        """Save an already validated footer (schemas.DescriptionFooterRequest); an empty one clears it.

        Clearing removes the row, so "no footer" has one representation and
        no package gains a blank line and nothing.
        """
        if not footer.strip():
            self.delete(DESCRIPTION_FOOTER_KEY)
            return {"footer": "", "updated_at": None}
        saved = self.set(DESCRIPTION_FOOTER_KEY, footer)
        return {"footer": saved["value"], "updated_at": saved["updated_at"]}


def read_description_footer(history: HistoryStore) -> str | None:
    """The current footer ("" when none is set), or None when it cannot be read.

    Read after a package is made: a database hiccup here must not throw away
    a package that already spent research and Gemini quota. The package goes
    out with a warning to add the footer by hand instead.
    """
    try:
        return str(SettingsStore(history).description_footer()["footer"] or "")
    except Exception as exc:
        logger.warning("The description footer could not be read: %s", type(exc).__name__)
        return None


def upload_description(description: str, footer: str) -> str:
    """The generated description, a blank line, then the footer; the description itself when there is no footer."""
    footer = (footer or "").strip()
    if not footer:
        return description
    text = (description or "").rstrip()
    return f"{text}\n\n{footer}" if text else footer


def _upload_fields(description: str, footer: str | None) -> dict[str, Any]:
    if footer is None:
        return {"upload_description": description, "description_footer": "", "upload_description_warning": FOOTER_UNREADABLE_WARNING}
    footer = footer.strip()
    text = upload_description(description, footer)
    warning = None
    # Still returned when too long: the creator decides what to cut, and
    # silently dropping the footer would drop the music credit with it.
    if footer and len(text) > YOUTUBE_DESCRIPTION_LIMIT:
        warning = (
            f"With the channel footer this description is {len(text):,} characters, and YouTube allows "
            f"{YOUTUBE_DESCRIPTION_LIMIT:,}. Shorten the footer in Settings or the description before you upload."
        )
    return {"upload_description": text, "description_footer": footer, "upload_description_warning": warning}


def with_upload_description(package: Any, footer: str | None) -> Any:
    """A copy of the package with ``upload_description``, ``description_footer`` and ``upload_description_warning``.

    The three fields go beside every description: the package's own and each
    language package's in ``multilang``, since the Creator copies the language
    package's description when one was requested. ``footer`` None means it
    could not be read (see ``read_description_footer``). The package itself is
    not changed: it may be the dict History was just given, and the footer
    must never be stored there.
    """
    if not isinstance(package, dict):
        return package
    result = dict(package)
    if isinstance(result.get("description"), str):
        result.update(_upload_fields(result["description"], footer))
    multilang = result.get("multilang")
    if isinstance(multilang, dict):
        result["multilang"] = {
            language: {**entry, **_upload_fields(entry["description"], footer)}
            if isinstance(entry, dict) and isinstance(entry.get("description"), str) else entry
            for language, entry in multilang.items()
        }
    return result


def without_description_footer(published: str, footer: str | None) -> tuple[str, bool]:
    """The published description without the channel footer at its end, and whether it was there.

    Whitespace-insensitive: Studio and the paste itself can change line
    breaks and spaces, and "Piano: ... CC BY 3.0" pasted over two lines is
    still the footer. Only the current footer is recognised; an older footer
    left on a video is compared like any other text.
    """
    words = (footer or "").split()
    if not words or not published:
        return published, False
    # The footer must start a word: "xPiano: ..." does not end with "Piano: ...".
    match = re.search(r"(?:\A|\s)" + r"\s+".join(map(re.escape, words)) + r"\s*\Z", published)
    if not match:
        return published, False
    return published[: match.start()].rstrip(), True
