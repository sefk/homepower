"""Back up the SQLite database to the external drive and prune old copies.

    manage.py backup_db                      # to /Volumes/ext1/homepower_backups
    manage.py backup_db --dest /some/dir
    manage.py backup_db --no-archive         # skip the offsite copy

Then the same checked snapshot, uncompressed, goes to sef-dotfiles'
`restic-archive homepower`: an encrypted restic repo on the Synology's
Archive share (restic/homepower), which the NAS mirrors offsite.
Uncompressed because restic compresses and dedups it itself. If that
fails the local backup still stands and the command exits non-zero.

Uses SQLite's online backup, so it's consistent while the collectors keep
writing (copying db.sqlite3 alone would miss what's still in the -wal).
Keeps every local backup from the last week, then the first backup of each
ISO week for a year. Run daily by ops/com.sefk.homepower-backup.plist.
"""

import gzip
import shutil
import sqlite3
import subprocess
import sys
from datetime import date
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import connection
from django.utils import timezone

DEFAULT_DEST = Path("/Volumes/ext1/homepower_backups")
DEFAULT_RESTIC_ARCHIVE = Path.home() / "bin" / "restic-archive"
ARCHIVE_JOB = "homepower"
ARCHIVE_NAME = "homepower.sqlite3"
PREFIX = "homepower-"
SUFFIX = ".sqlite3.gz"
DAILY_DAYS = 7
WEEKLY_DAYS = 365


def backup_name(day: date) -> str:
    return f"{PREFIX}{day.isoformat()}{SUFFIX}"


def backup_day(name: str) -> date | None:
    if not (name.startswith(PREFIX) and name.endswith(SUFFIX)):
        return None
    try:
        return date.fromisoformat(name[len(PREFIX) : -len(SUFFIX)])
    except ValueError:
        return None


def to_prune(days: list[date], today: date) -> list[date]:
    """The backup days to delete: older than a week and not their ISO
    week's first, or older than a year."""
    first_of_week: dict[tuple[int, int], date] = {}
    for d in sorted(days):
        first_of_week.setdefault(d.isocalendar()[:2], d)
    doomed = []
    for d in days:
        age = (today - d).days
        if age < DAILY_DAYS:
            continue
        if age < WEEKLY_DAYS and first_of_week[d.isocalendar()[:2]] == d:
            continue
        doomed.append(d)
    return sorted(doomed)


def prune(dest: Path, today: date) -> list[str]:
    """Delete what to_prune says from dest; returns the names removed."""
    days = [d for p in dest.iterdir() if (d := backup_day(p.name))]
    removed = []
    for d in to_prune(days, today):
        (dest / backup_name(d)).unlink()
        removed.append(backup_name(d))
    return removed


def archive(script: Path, snapshot: Path) -> str | None:
    """Send the snapshot to restic-archive; the error, or None if it worked.
    The script logs to stderr, which is passed on for the job's log."""
    cmd = [str(script), ARCHIVE_JOB, "--file", str(snapshot), "--name", ARCHIVE_NAME]
    try:
        result = subprocess.run(
            cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, timeout=3600
        )
    except (OSError, subprocess.SubprocessError) as e:
        return f"{type(e).__name__}: {e}"
    if result.stderr:
        print(result.stderr, end="", file=sys.stderr)
    if result.returncode == 0:
        return None
    lines = [ln for ln in result.stderr.splitlines() if ln.strip()]
    return lines[-1] if lines else f"exit {result.returncode}"


class Command(BaseCommand):
    help = "Back up db.sqlite3 (daily for a week, weekly for a year) and offsite"

    def add_arguments(self, parser):
        parser.add_argument("--dest", type=Path, default=DEFAULT_DEST)
        parser.add_argument("--restic-archive", type=Path, default=DEFAULT_RESTIC_ARCHIVE)
        parser.add_argument(
            "--no-archive", action="store_true", help="skip the offsite copy"
        )

    def handle(self, *args, dest, restic_archive, no_archive, **options):
        # Writing under an unmounted /Volumes/ext1 would fill the boot disk.
        if not dest.is_dir():
            raise CommandError(f"backup directory missing (drive not mounted?): {dest}")

        today = timezone.localdate()
        final = dest / backup_name(today)
        raw = dest / f".{final.name}.partial.sqlite3"
        gz = dest / f".{final.name}.partial"
        offsite_error = None
        try:
            connection.ensure_connection()
            out = sqlite3.connect(raw)
            try:
                connection.connection.backup(out)
                check = out.execute("PRAGMA quick_check").fetchone()[0]
            finally:
                out.close()
            if check != "ok":
                raise CommandError(f"backup failed quick_check: {check}")
            with open(raw, "rb") as f_in, gzip.open(gz, "wb", compresslevel=6) as f_out:
                shutil.copyfileobj(f_in, f_out, 1 << 20)
            gz.replace(final)
            self.stdout.write(f"wrote {final} ({final.stat().st_size / 1e6:.1f} MB)")
            if not no_archive:
                offsite_error = archive(restic_archive, raw)
        finally:
            raw.unlink(missing_ok=True)
            gz.unlink(missing_ok=True)

        for name in prune(dest, today):
            self.stdout.write(f"pruned {name}")

        if offsite_error:
            raise CommandError(f"offsite copy failed: {offsite_error}")
        if not no_archive:
            self.stdout.write(f"sent to restic-archive {ARCHIVE_JOB}")
