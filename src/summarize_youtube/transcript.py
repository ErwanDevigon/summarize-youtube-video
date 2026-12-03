"""Fetch a clean YouTube transcript via youtube-clean-transcript."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path


class TranscriptError(RuntimeError):
    """Transcript download or discovery failed."""


def fetch_transcript(url: str, output_dir: Path, timeout: int = 180) -> Path:
    """
    Run youtube_transcript.main and return the created .txt path.
    Prefers ===TRANSCRIPT_FILE: marker, else newest .txt in output_dir.
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    before = {p.resolve() for p in output_dir.glob("*.txt")}

    try:
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "youtube_transcript.main",
                "--url",
                url,
                "--output",
                str(output_dir),
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except subprocess.CalledProcessError as e:
        err = (e.stderr or e.stdout or "").strip() or str(e)
        raise TranscriptError(f"Failed to download transcript:\n{err}") from e
    except subprocess.TimeoutExpired as e:
        raise TranscriptError(f"Transcript download timed out after {timeout}s") from e

    marked = _parse_transcript_marker(result.stdout)
    if marked is not None and marked.exists():
        return marked

    after = [p for p in output_dir.glob("*.txt") if p.resolve() not in before]
    if after:
        return max(after, key=lambda p: p.stat().st_mtime)

    # Fallback: newest txt overall (legacy behavior)
    existing = sorted(output_dir.glob("*.txt"), key=lambda p: p.stat().st_mtime, reverse=True)
    if existing:
        return existing[0]

    raise TranscriptError("No transcript file found after download.")


def _parse_transcript_marker(stdout: str) -> Path | None:
    for line in stdout.splitlines():
        if "===TRANSCRIPT_FILE:" not in line:
            continue
        file_path = line.split("===TRANSCRIPT_FILE:", 1)[1].strip("= ").strip()
        if file_path:
            return Path(file_path)
    return None
