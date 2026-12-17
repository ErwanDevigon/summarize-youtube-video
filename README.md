# rezmyt — YouTube Summary Tool v2.4

[![Python](https://img.shields.io/badge/Python-3.10%2B-blue.svg)](https://www.python.org/)
[![License](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![llama.cpp](https://img.shields.io/badge/llama.cpp-supported-brightgreen)](https://github.com/ggerganov/llama.cpp)

**Clean YouTube transcript + powerful local AI summaries.**

## Features

- Downloads clean YouTube transcripts (with timestamps in raw JSON)
- Generates **3 summaries by default** (Detailed + Structured + Bullets)
- Option to generate a single style with `--style`
- Optional **thematic focus** asked right after the URL (before transcript/server)
- At start: choose **summarize** or **follow-up Q&A only** (no new summaries; reuse transcript / lean base)
- After summaries: interactive **follow-up Q&A** (multi-turn; Enter to end)
- Q&A stays **faithful to the transcript** (no invention / outside knowledge); answers printed and saved beside the summaries
- Model invents a short **1–3 word filename label** when a focus is set
- Saves video URL / video ID in summary headers (clickable link)
- Creates rich metadata (`_info.json`)
- Fully local (powered by llama.cpp)
- **VRAM gate** before start: **Pepper-X is quit automatically** when needed (restarted after the model loads); other GPU AI processes still require confirmation
- When this tool **starts** llama-server: default **`-t 16`**, CPU capped at ~**80% per worker thread** via systemd (`CPUQuota=1280%` = 80×16), plus CPU affinity that leaves spare cores free
- **n_ctx ladder** on start: try 32k, then smaller windows until the model loads
- If the transcript is larger than the available window: **degrease** into a lean base (saved beside the transcript) used for summaries + Q&A; optional `--refuse-oversize`
- Auto-detects a healthy `llama-server` on **8000** then **8080**
- Fails hard (non-zero exit) if the server or summaries fail — no fake success

## Prerequisites

- Python 3.10+
- `python3-venv`
- [llama.cpp](https://github.com/ggerganov/llama.cpp) with `llama-server`
- A good LLM model (Gemma-4, Llama-3.1, Mistral, Qwen, etc.)
- https://github.com/ErwanDevigon/youtube-clean-transcript
- https://github.com/ErwanDevigon/summarize-me-this-text

## Installation

```bash
# 1. Clone the repositories
git clone https://github.com/ErwanDevigon/summarize-youtube-video.git
git clone https://github.com/ErwanDevigon/youtube-clean-transcript
git clone https://github.com/ErwanDevigon/summarize-me-this-text.git

# 2. Create virtual environment and install in editable mode
ROOT=~/Projets/summarizers
cd "$ROOT/summarize-youtube-video"
rm -rf venv
python3 -m venv venv
# Prefer: python -m pip (avoids conda pip hijacking activate)
./venv/bin/python -m pip install -e "$ROOT/summarize-me-this-text" \
  -e "$ROOT/youtube-clean-transcript" \
  -e .
```

## Usage

```bash
rezmyt
rezmyt https://youtu.be/v4F1gFy-hqg
rezmyt https://youtu.be/v4F1gFy-hqg -s bullets
rezmyt https://youtu.be/v4F1gFy-hqg -s detailed -l en
rezmyt https://youtu.be/v4F1gFy-hqg -f "impact de l'IA sur le travail"
```

### Thematic focus

Right after the URL (before transcript download / server start), rezmyt asks:

> 🎯 If you want to Focus on a particular point, write it here. (Optional. leave empty to skip to broad summaries)

- **Enter** empty → classic full summary (all topics)
- Text → the model summarizes **only** that theme
- With a focus, the model also invents a short 1–3 word label used in filenames

Example focused filenames:

- `{title} - IA emploi - Detailed Summary (fr).md`
- `{title} - IA emploi - Structured Summary (fr).md`
- `{title} - IA emploi - Bullets Summary (fr).md`

### Follow-up Q&A

After summaries are written (TTY only), or immediately with `--qa-only`:

> 💬 Follow-up: deepen points from the analyzed text

- Several questions in a row; **empty Enter** (or Ctrl-D) ends the session
- Answers must stay **faithful to the transcript** (lean base if degrease ran): no invention, no outside knowledge; if the text is silent, the model should say so; off-topic questions are refused
- Each answer is printed in the terminal and appended to `{title} - Q&A ({lang}).md` next to the summaries
- Skipped automatically when stdin is not interactive

### Options

| Option           | Description |
|------------------|-----------|
| `URL`            | YouTube URL (positional or interactive) |
| `-s, --style`    | Summary style. If omitted → generates **3 versions** |
| `-l, --lang`     | Language (`fr` or `en`, default: `fr`) |
| `-f, --focus`    | Thematic focus (skips the interactive ask) |
| `-o, --output`   | Output directory (default: `~/transcripts`) |
| `--port`         | Prefer this llama-server port (default: auto 8000 → 8080) |
| `--keep-server`  | Do not stop the llama-server after running |
| `--refuse-oversize` | Refuse instead of degreasing when the transcript exceeds n_ctx |
| `--qa-only` | Skip summaries; go straight to follow-up Q&A |

Note: if the llama-server is already running it won't be stopped by rezmyt.

## Recommended Alias (add to `~/.bashrc` or `~/.zshrc`)

Prefers an optional **RAM-disk mirror** when present (`SUMMARIZERS_RAM`), else `SUMMARIZERS_HOME`. Needs `summarize-me-this-text` on the same root (shared Q&A / VRAM helpers).

```bash
: "${SUMMARIZERS_HOME:=$HOME/Projets/summarizers}"
: "${SUMMARIZERS_RAM:=/dev/shm/ramdisk$HOME/Projets/summarizers}"   # optional mirror

_summarizers_resolve() {
    local name="$1"; shift
    local siblings=("$@") root proj sib ok
    for root in "${SUMMARIZERS_RAM%/}" "${SUMMARIZERS_HOME%/}"; do
        proj="$root/$name"
        [[ -x "$proj/venv/bin/python" && -d "$proj/src" ]] || continue
        ok=1
        for sib in "${siblings[@]}"; do
            [[ -d "$root/$sib/src" ]] || { ok=0; break; }
        done
        (( ok )) && { printf '%s\n' "$proj"; return 0; }
    done
    return 1
}

rezmyt() {
    local project_dir home
    project_dir="$(_summarizers_resolve summarize-youtube-video summarize-me-this-text)" || {
        echo "❌ summarize-youtube-video (+ summarize-me-this-text) introuvable" >&2
        return 1
    }
    home="${project_dir%/*}"
    PYTHONPATH="$project_dir/src:$home/summarize-me-this-text/src${PYTHONPATH:+:$PYTHONPATH}" \
        "$project_dir/venv/bin/python" -m summarize_youtube.main "$@"
}
```

Then `source ~/.bashrc` or `source ~/.zshrc` (or open a new terminal).

## Output Files

For each video you will get:

- `{title}.txt` — Clean readable transcript
- `{title}_raw.json` — Complete raw transcript
- `{title}_info.json` — Video metadata (URL, ID, title, date…)
- Three summary files (classic):
  - `{title} - Detailed Summary (fr).md`
  - `{title} - Structured Summary (fr).md`
  - `{title} - Bullets Summary (fr).md`
- Or focused summaries:
  - `{title} - {keywords} - Detailed Summary (fr).md`
  - …

All Markdown summaries contain a **clickable YouTube link** at the top. Focused ones also store the focus text in the header.

---

**Ready to summarize!** 🚀

**Author:** Erwan Devigon
