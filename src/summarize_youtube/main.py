#!/usr/bin/env python3
"""
rezmyt — YouTube Transcript + Local AI Summary (v2.4)
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from summarize_me_this_text.degrease import ensure_base_text, load_preferred_base_text
from summarize_me_this_text.focus import ask_focus_theme, suggest_focus_label
from summarize_me_this_text.qa import ask_run_mode, run_qa_session
from summarize_me_this_text.source_meta import YoutubeSourceMeta
from summarize_me_this_text.summarizer import LocalSummarizer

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
    parser.add_argument(
        "--refuse-oversize",
        action="store_true",
        help=(
            "If the transcript exceeds the available context window, refuse "
            "instead of degreasing into a lean base (default: degrease)"
        ),
    )
    parser.add_argument(
        "--qa-only",
        action="store_true",
        help="Skip summaries; follow-up Q&A on the transcript (or lean base)",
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

    mode = ask_run_mode("qa" if args.qa_only else None)
    if mode == "qa":
        print("➡️  Follow-up Q&A only (no new summaries)\n")
    else:
        print("➡️  Summarize (optional Q&A after)\n")

    if not args.url:
        args.url = input("\n📎 Paste YouTube URL:\n> ").strip()
    if not args.url:
        print("❌ No URL provided.")
        return 1

    args.output.mkdir(parents=True, exist_ok=True)
    print(f"📁 Saving to: {args.output}")
    print(f"   Language: {args.lang}")
    if mode == "summarize":
        if args.style:
            print(f"   Style   : {args.style} (single)")
        else:
            print("   Style   : ALL 3 (detailed + structured + bullets)")

    focus = None
    if mode == "summarize":
        focus = ask_focus_theme(args.focus)
        if focus:
            print(f"🎯 Focus: {focus}")
        print()
    elif args.focus:
        focus = args.focus.strip() or None

    # 1. Transcript (reuse / refresh under output dir)
    print("📥 Fetching clean transcript...")
    try:
        transcript_file = fetch_transcript(args.url, args.output)
    except TranscriptError as e:
        print(f"❌ {e}")
        return 1

    title = transcript_file.stem
    try:
        preferred, label = load_preferred_base_text(
            transcript_file,
            output_dir=transcript_file.parent,
            language=args.lang,
        )
    except OSError as e:
        print(f"❌ Cannot read transcript: {e}")
        return 1

    if len(preferred.strip()) < 50:
        # Fall back to raw transcript file if lean base was empty/broken.
        transcript_text = transcript_file.read_text(encoding="utf-8")
        preferred, label = transcript_text, transcript_file.name
    if len(preferred.strip()) < 50:
        print("❌ Transcript too short / empty.")
        return 1
    print(f"   ✅ Transcript loaded: {transcript_file.name}")
    if label != transcript_file.name:
        print(f"   📎 Using lean base: {label}")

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
        summarizer = LocalSummarizer(base_url=session.base_url)
        print(f"   API    : {session.base_url}")

        try:
            base_text = ensure_base_text(
                summarizer,
                preferred,
                output_dir=transcript_file.parent,
                source_stem=title,
                source_name=transcript_file.name,
                language=args.lang,
                title=title,
                refuse_oversize=args.refuse_oversize,
            )
        except SummarizeError as e:
            print(f"❌ {e}")
            return 1

        yt_meta = YoutubeSourceMeta(url=args.url, title=title)

        if mode == "qa":
            print("\n💬 Follow-up Q&A (skipping summaries)")
            run_qa_session(
                summarizer,
                base_text,
                title=title,
                language=args.lang,
                output_dir=transcript_file.parent,
                focus=focus,
                focus_label=None,
                source_name=transcript_file.name,
                youtube=yt_meta,
            )
            return 0

        focus_label = None
        if focus:
            print("🏷️  Asking model for filename keywords...")
            focus_label = suggest_focus_label(
                focus, base_url=session.base_url, language=args.lang
            )
            print(f"   File label: {focus_label}")

        styles = (args.style,) if args.style else None
        label_sum = (
            args.style
            if args.style
            else "3 summaries (detailed + structured + bullets)"
        )
        print(f"\n🤖 Generating {label_sum}...")

        try:
            summaries = generate_summaries(
                base_text,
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

        print("\n✅ Success! Summaries ready — optional follow-up questions")
        run_qa_session(
            summarizer,
            base_text,
            title=title,
            language=args.lang,
            output_dir=transcript_file.parent,
            focus=focus,
            focus_label=focus_label,
            source_name=transcript_file.name,
            youtube=yt_meta,
        )
    except KeyboardInterrupt:
        print("\n❌ Interrupted.")
        exit_code = 130
    finally:
        # Free summarizer VRAM before offering to restore Pepper-X etc.
        if args.keep_server:
            print("🔄 Server kept running (--keep-server)")
        else:
            session.close()
        session.offer_restart_suspended()

    return exit_code


if __name__ == "__main__":
    sys.exit(main())
