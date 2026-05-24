# AI Forum Post · Bilibili → Forum Posts

Automated pipeline: extract spoken content from Bilibili reading/book UP主 videos, synthesize key insights, and generate original forum posts.

## Prerequisites

- **Python 3.11+** (FunASR requires conda env with Python 3.11)
- **yt-dlp**: `pip install yt-dlp` or `brew install yt-dlp`
- **FunASR** (recommended for Chinese ASR): `pip install funasr modelscope` in conda env
- **Chrome**: Logged-in to Bilibili account (for Space page rate-limit bypass)

## Quick Start

```bash
cd ~/.claude/skills/ai-forum-post

# First run (interactive API config)
python scripts/forum-post-pipeline.py

# Subsequent runs (auto-use saved config)
python scripts/forum-post-pipeline.py
```

## Configuration

| Env Var | Default | Description |
|---------|---------|-------------|
| `OPENAI_API_KEY` | from config | DeepSeek/OpenAI API Key |
| `LLM_MODEL` | `deepseek-v4-flash` | Model name |
| `LLM_BASE_URL` | `https://api.deepseek.com/v1` | API base URL |
| `ASR_ENGINE` | `funasr` | ASR engine (funasr / whisper) |

Priority: environment variable > `output/config.json` > default

## Pipeline

```
UP主 list → T-1 filter → 3-tier transcript (subs → AI subs → ASR) → LLM post generation
```
