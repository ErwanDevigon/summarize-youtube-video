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
- Model invents a short **1–3 word filename label** when a focus is set
- Saves video URL as clickable link in all summaries
- Creates rich metadata (`_info.json`)
- Fully local (powered by llama.cpp)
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
cd ~/Projets/summarize-youtube-video
rm -rf venv
python3 -m venv venv
source venv/bin/activate

cd ~/Projets/summarize-me-this-text && pip install -e .
cd ~/Projets/youtube-clean-transcript && pip install -e .
cd ~/Projets/summarize-youtube-video && pip install -e .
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

Note: if the llama-server is already running it won't be stopped by rezmyt.

## Recommended Alias (add to `~/.bashrc` or `~/.zshrc`)

```bash
rezmyt() {
    local project_dir="$HOME/Projets/summarize-youtube-video"
    cd "$project_dir"
    source venv/bin/activate
    summarize-youtube-video "$@"
}
```

> After adding the alias, run 
```bash
source ~/.bashrc
```
or 
```bash
source ~/.zshrc
```
(or restart your terminal).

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
