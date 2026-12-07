#!/usr/bin/env python3
"""
rezmyt — YouTube Transcript + Local AI Summary (v2.4)
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from summarize_me_this_text.focus import ask_focus_theme, suggest_focus_label

from summarize_youtube.server import LlamaServerError, LlamaServerSession
from summarize_youtube.summarize import SummarizeError, generate_summaries
from summarize_youtube.transcript import TranscriptError, fetch_transcript


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="rezmyt — Clean YouTube transcript + local AI summary",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("url", nargs="?", help="YouTube URL to summarize")
    parser.add_argument(
        "-s",
        "--style",
        choices=["structured", "bullets", "concise", "detailed", "transcript"],
        help="Summary style. If omitted, generates all 3 versions",
    )
    parser.add_argument(
        "-l",
        "--lang",
        choices=["fr", "en"],
        default="fr",
        help="Language of the summary (default: fr)",
    )
    parser.add_argument(
        "-f",
        "--focus",
        default=None,
        help="Thematic focus for the summary (skip interactive ask)",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=Path("~/transcripts").expanduser(),
        help="Output directory",
    )
    parser.add_argument(
        "--keep-server",
        action="store_true",
        help="Do not stop llama-server if rezmyt started it",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=None,
        help="Prefer this llama-server port (default: auto-detect 8000 then 8080)",
    )
    return parser.parse_args(argv)


def _save_summary(
    *,
    transcript_file: Path,
    title: str,
    url: str,
    style: str,
    language: str,
    content: str,
    single_style: bool,
    focus: str | None = None,
    focus_label: str | None = None,
) -> Path:
    theme_part = f" - {focus_label}" if focus_label else ""
    if single_style:
        suffix = f"{theme_part} - Summary"
    else:
        suffix = f"{theme_part} - {style.capitalize()} Summary"
    summary_file = transcript_file.with_name(f"{title}{suffix} ({language}).md")
    focus_line = f"**Focus:** {focus}\n" if focus else ""
    header = f"""# Summary: {title}

**Video:** [{title}]({url})
**URL:** {url}

**Style:** {style}
**Language:** {language}
{focus_line}**Source:** {transcript_file.name}

---

"""
    summary_file.write_text(header + content, encoding="utf-8")
    return summary_file


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    print("🎥 rezmyt — YouTube Transcript + Local AI Summary")
    print("=" * 72)

    if not args.url:
        args.url = input("\n📎 Paste YouTube URL:\n> ").strip()
    if not args.url:
        print("❌ No URL provided.")
        return 1

    args.output.mkdir(parents=True, exist_ok=True)
    print(f"📁 Saving to: {args.output}")
    print(f"   Language: {args.lang}")
    if args.style:
        print(f"   Style   : {args.style} (single)")
    else:
        print("   Style   : ALL 3 (detailed + structured + bullets)")

    # Ask focus immediately — before transcript / server wait
    focus = ask_focus_theme(args.focus)
    if focus:
        print(f"🎯 Focus: {focus}")
    print()

    # 1. Transcript
    print("📥 Fetching clean transcript...")
    try:
        transcript_file = fetch_transcript(args.url, args.output)
    except TranscriptError as e:
        print(f"❌ {e}")
        return 1

    title = transcript_file.stem
    transcript_text = transcript_file.read_text(encoding="utf-8")
    if len(transcript_text.strip()) < 50:
        print("❌ Transcript too short / empty.")
        return 1
    print(f"   ✅ Transcript loaded: {transcript_file.name}")

    # 2. Server (prefer healthy existing instance)
    ports = (args.port,) if args.port else (8000, 8080)
    session = LlamaServerSession(ports=ports, start_port=args.port or 8000)
    try:
        session.open()
    except LlamaServerError as e:
        print(f"❌ {e}")
        return 1

    exit_code = 0
    try:
        focus_label = None
        if focus:
            print("🏷️  Asking model for filename keywords...")
            focus_label = suggest_focus_label(
                focus, base_url=session.base_url, language=args.lang
            )
            print(f"   File label: {focus_label}")

        styles = (args.style,) if args.style else None
        label = args.style if args.style else "3 summaries (detailed + structured + bullets)"
        print(f"\n🤖 Generating {label}...")
        print(f"   API    : {session.base_url}")

        try:
            summaries = generate_summaries(
                transcript_text,
                title=title,
                language=args.lang,
                base_url=session.base_url,
                styles=styles,
                focus=focus,
            )
        except SummarizeError as e:
            print(f"❌ {e}")
            return 1

        for style, content in summaries.items():
            path = _save_summary(
                transcript_file=transcript_file,
                title=title,
                url=args.url,
                style=style,
                language=args.lang,
                content=content,
                single_style=bool(args.style),
                focus=focus,
                focus_label=focus_label,
            )
            print(f"✅ Saved → {path.name}")

        print("\n✅ Success!")
    except KeyboardInterrupt:
        print("\n❌ Interrupted.")
        exit_code = 130
    finally:
        if args.keep_server:
            print("🔄 Server kept running (--keep-server)")
        else:
            session.close()

    return exit_code


if __name__ == "__main__":
    sys.exit(main())
