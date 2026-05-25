---
name: ai-forum-post
description: Use when operators need to automatically source content from Bilibili reading/book UP主 video subtitles, process the extracted material, and generate forum posts at scale.
---

# AI Forum Post

## Overview

Automated content pipeline: extract spoken content from Bilibili reading/book-related UP主 videos (via subtitles, AI subtitles, or audio+ASR), synthesize key insights, then generate original forum posts. Never fabricate content — always source from real video material.

## When to Use

- Operators need to maintain active forum presence with reading-related content
- Manual transcription of Bilibili videos is too time-consuming
- Content must be derived from actual video material, not AI hallucination
- Batch generation of forum posts from multiple video sources is required

**When NOT to use:**
- The forum prohibits third-party content or requires original writing only
- Video creators have explicitly disabled subtitles or forbidden reuse
- You have no access to Bilibili or the target videos are region-locked

## Core Pattern

```
UP主列表 → Filter T-1 videos → Extract transcript → Synthesize → Generate post
```

1. **Get UP主 list** — Use externally provided list, or search and let user select
2. **Filter T-1 videos** — For each UP主, keep only videos published yesterday
3. **Extract transcript** — Get spoken content via B站 subtitles, AI subtitles, or audio+ASR
4. **Process content** — Use transcript as reference material for AI-generated forum post
5. **Generate post** — Output original post inspired by reference material, with attribution

## Quick Reference

| Step | Tool | Key Action |
|------|------|-----------|
| Read UP主 list | — | Load `up主-list.json`, filter `selected: true` |
| Filter T-1 videos | browse | For each UP主, keep only yesterday's videos |
| Extract transcript | API / ASR | Try B站 subtitles first; fall back to audio+Whisper |
| Synthesize | — | Use transcript as reference for AI-generated post |
| Generate post | — | Draft original post in forum format with attribution |

## Implementation

### UP主 List Management

**Option A: External list provided**
- Accept list via parameter, config file, or conversation context
- Validate each entry (Bilibili UID/用户名)
- Use directly as target pool

**Option B: Search and select**
- Search Bilibili for reading/book-review UP主
- Present candidates to user with metrics (fans, video count, recent activity)
- Let user mark which to keep / skip
- Save final selection for future runs

**Output:** A definitive `up主-list.json` or equivalent that subsequent steps consume.

**File format (`up主-list.json`):**

```json
{
  "topic": "读书/阅读",
  "keyword": "读书",
  "source": "bilibili_search",
  "source_url": "...",
  "date_collected": "YYYY-MM-DD",
  "up主": [
    {
      "rank": 1,
      "name": "古必的精读书柜",
      "fans": "73.1万",
      "videos": 156,
      "tags": ["bilibili 知名UP主"],
      "profile_url": "https://space.bilibili.com/xxxx",
      "selected": true
    }
  ]
}
```

- Read this file at the start of each run
- Only process entries where `selected: true`
- `profile_url` should point to the UP主's Bilibili space page

### Video Filtering

**Hard rule: Only videos published on T-1 (yesterday).**

For each UP主 in the list:
1. Navigate to their Bilibili space page (`https://space.bilibili.com/{uid}/video`)
2. Parse the video list and extract publish dates
3. **Keep only videos where `publish_date == today - 1 day`**
4. If no T-1 videos exist for a UP主, skip them silently
5. Build the final crawl list: `[{up主名, video_title, video_url, publish_date}]`

**Why T-1 only:**
- Ensures freshness for daily forum posting
- Avoids redundant processing of old content
- Keeps the pipeline lightweight and deterministic

### Extracting Spoken Content

Goal: get the video's spoken content as plain text. Three approaches, in order of preference.

#### Approach 1: B站 Uploaded Subtitles (fastest, most accurate)

Some UP主 manually upload subtitles. Check first — if present, use directly.

```javascript
// 1. Get video CID
const viewRes = await fetch(`https://api.bilibili.com/x/web-interface/view?bvid=${bvid}`);
const { data: { cid } } = await viewRes.json();

// 2. Get subtitle list
const playerRes = await fetch(`https://api.bilibili.com/x/player/v2?cid=${cid}&bvid=${bvid}`);
const { data: { subtitle } } = await playerRes.json();

// 3. If subtitles exist, fetch content
if (subtitle.subtitles?.length > 0) {
  const subUrl = 'https:' + subtitle.subtitles[0].subtitle_url;
  const subRes = await fetch(subUrl);
  const subData = await subRes.json();
  const transcript = subData.body.map(item => item.content).join('\n');
}
```

**Key API endpoints:**
- Video info: `GET https://api.bilibili.com/x/web-interface/view?bvid={bvid}`
- Subtitle list: `GET https://api.bilibili.com/x/player/v2?cid={cid}&bvid={bvid}`
- Subtitle content: `https:{subtitle_url}` from above

#### Approach 2: B站 AI Subtitles (ai-zh)

B站 auto-generates AI subtitles for some videos. Check `lan: "ai-zh"` in the subtitle list.

```javascript
const aiSub = subtitle.subtitles?.find(s => s.lan === 'ai-zh');
if (aiSub) {
  const subRes = await fetch('https:' + aiSub.subtitle_url);
  const subData = await subRes.json();
  const transcript = subData.body.map(item => item.content).join('\n');
}
```

**Note:** Not all videos have AI subtitles. If absent, proceed to Approach 3.

#### Approach 3: Audio Download + ASR (universal fallback)

When no subtitles exist, download audio and transcribe with FunASR, Whisper, or another ASR service.

**Step 1: Download audio**

```bash
# Using yt-dlp (recommended)
yt-dlp -f "bestaudio" -o "%(title)s.%(ext)s" --extract-audio --audio-format mp3 "https://www.bilibili.com/video/BVxxxxxx"

# Using you-get
you-get --playlist -o ./audio "https://www.bilibili.com/video/BVxxxxxx"
```

**Step 2: Transcribe with FunASR (recommended for Chinese)**

```bash
pip install funasr modelscope
```

```python
from funasr import AutoModel

model = AutoModel(
    model="paraformer-zh",
    model_revision="v2.0.4",
    vad_model="fsmn-vad",
    punc_model="ct-punc",
)
result = model.generate(input="audio.mp3", batch_size_s=300)
transcript = result[0]["text"] if result else ""
```

**Step 3: Transcribe with Whisper (alternative)**

```bash
# Local faster-whisper
pip install faster-whisper
```

```python
from faster_whisper import WhisperModel

model = WhisperModel("base", device="cpu", compute_type="int8")
segments, info = model.transcribe("audio.mp3", beam_size=5, language="zh")

for segment in segments:
    print(segment.text)
```

**ASR comparison:**

| Tool | Setup | Speed | Chinese Quality | Best for |
|------|-------|-------|-----------------|----------|
| **FunASR** ⭐ | `pip install funasr modelscope` | Fast | **Excellent** | **中文口播首选** |
| faster-whisper tiny | `pip install faster-whisper` | ~0.3x | Good | 快速部署 |
| faster-whisper base | `pip install faster-whisper` | ~0.5x | Better | 多语言场景 |
| Whisper.cpp | Compile from source | ~1x | Good | 极高速 |
| 百度语音识别 | Sign up, free tier | Cloud | Good | 每月免费额度 |
| 讯飞语音转写 | Sign up, trial | Cloud | **Excellent** | 中文准确率最高 |

**Why FunASR for Chinese:**
- Trained primarily on Chinese speech data — better accuracy for Chinese podcasts
- Built-in VAD (voice activity detection) — handles long audio automatically
- Built-in punctuation restoration — output is readable without post-processing
- No compilation needed — pure Python install

**Configuration in script:**
```bash
export ASR_ENGINE="funasr"  # funasr (default) | whisper
```

**Decision tree:**
```
Has uploaded subtitles? → Use directly
Has AI subtitles (ai-zh)? → Use AI subtitles
Neither? → Download audio → ASR (Whisper / 百度 / 讯飞)
```

**Never generate fake transcript**

### Content Processing Rules

- Extract **2–4 interesting angles** from the transcript as inspiration
- Use transcript as **inspiration and fact-check source**, not as copy-paste material
- **Completely rephrase** — digest the material and express it as your own genuine opinion
- **No structured sections** — no "point 1/2/3" headers, no subheadings, no numbered lists
- **No attribution** — do not include reference sources, UP主 names, video links, or any indication the content was derived from a video
- Write in a natural conversational tone, like a regular forum user sharing personal thoughts
- **Filter out ASR noise** — remove repeated words, filler words ("嗯", "啊", "就是"), and obvious transcription errors before synthesis

### LLM Post Generation

The final step uses an LLM to synthesize extracted transcripts into an original forum post. **Any OpenAI-compatible API endpoint works** — not limited to OpenAI itself.

**Supported providers:**

| Provider | `LLM_BASE_URL` | `LLM_MODEL` example | Notes |
|----------|---------------|---------------------|-------|
| **DeepSeek** ⭐ | `https://api.deepseek.com/v1` | `deepseek-chat` | **推荐** — 中文强、性价比高 |
| **DeepSeek v4-flash** | `https://api.deepseek.com/v1` | `deepseek-v4-flash` | 最新极速模型，速度快、成本低 |
| **DeepSeek Reasoner** | `https://api.deepseek.com/v1` | `deepseek-reasoner` | 推理更强，适合深度长文 |
| **OpenAI** | — | `gpt-4o-mini` | 云端，按量付费 |
| **百度文心** | `https://api.baidu.com/v1` | `ernie-bot` | 需兼容层 |
| **讯飞星火** | `https://api.xf-yun.com/v1` | `spark-v3.5` | 需兼容层 |
| **Ollama (local)** | `http://localhost:11434/v1` | `qwen2.5:7b` | 免费离线，隐私安全 |

## First-use Interactive Configuration

首次运行时会自动进入交互式配置向导，引导用户选择LLM提供商和输入API Key：

```
$ python scripts/forum-post-pipeline.py
首次使用，请配置API信息:
1) DeepSeek (推荐，中文强、性价比高)
2) OpenAI
3) Ollama (本地部署)
4) Claude (Anthropic)
请选择LLM提供商 [1]:
可用模型:
1) deepseek-v4-flash (⭐ 推荐，极速低成本)
2) deepseek-chat
3) deepseek-reasoner
请选择模型 [1]:
请输入 API Key: sk-xxxxx
配置已保存，下次自动读取。
```

**配置存储机制:**
- 配置文件保存在 `output/config.json`
- 首次运行交互式填写后自动保存，后续运行直接读取
- 环境变量优先级高于配置文件（可用于临时覆盖或CI场景）

**Configuration via environment variables:**

```bash
# DeepSeek (recommended)
export LLM_BASE_URL="https://api.deepseek.com/v1"
export OPENAI_API_KEY="sk-xxx"           # Your DeepSeek API key
export LLM_MODEL="deepseek-chat"

# DeepSeek Reasoner (higher quality for long posts)
export LLM_MODEL="deepseek-reasoner"

# DeepSeek v4-flash (lowest cost, fastest)
export LLM_MODEL="deepseek-v4-flash"

# Local Ollama example
export LLM_BASE_URL="http://localhost:11434/v1"
export OPENAI_API_KEY="ollama"
export LLM_MODEL="qwen2.5:7b"
```

**Recommended models for Chinese forum posts:**

| Model | Type | Quality | Cost | Setup |
|-------|------|---------|------|-------|
| `deepseek-v4-flash` ⭐ | Cloud | Excellent | Very Low | **推荐** — 最新极速模型，响应快、成本极低 |
| `deepseek-chat` | Cloud | Excellent | Low | deepseek.com, 注册即送额度 |
| `deepseek-reasoner` | Cloud | Best | Medium | 推理更强，适合深度长文 |
| `qwen2.5:7b` | Local 7B | Good | Free | `ollama run qwen2.5:7b` |
| `gpt-4o-mini` | Cloud | Excellent | Medium | OpenAI API |

**Prompt design principles:**
- System prompt: "消化素材后用自己的话表达，模仿普通网友发帖的口吻"
- User prompt: feed video transcripts (first 800 chars each)
- No structured sections (1/2/3), no reference attribution in output
- Temperature: 0.8 (creative but coherent)
- Output: plain text forum post, natural conversational tone

### Forum Post Template

```markdown
最近翻了一本书，看完心情有点复杂。

[自然叙述2-3段，像跟朋友聊天一样分享感受和思考]

大家有看过这本书的吗？你们怎么看？
```

## Common Mistakes

| Mistake | Fix |
|---------|-----|
| Fabricating transcript when all extraction methods fail | Abort and flag the video; do not write post from memory |
| Using raw ASR output without cleaning | Remove filler words, repetitions, and obvious errors before synthesis |
| Retaining original phrasing or sentence structure | Fully re-create in new words; if it sounds like the UP主 wrote it, rewrite it |
| Omitting source attribution | Always credit the UP主 as reference, even though content is regenerated |
| Scraping non-reading content | Filter UP主 and videos by reading/book tags before extraction |
| Copying large segments then lightly editing | This is still plagiarism; start from scratch using transcript as reference only |

## Red Flags — STOP and Review

- All transcript extraction methods failed → Do not write post from memory
- Video has "禁止转载" or "未经授权不得转载" → Do not use
- Generated post retains original phrasing or structure → Rewrite from scratch; reference only
- Post reads like a paraphrase rather than original work → Increase creative distance from source
- ASR output contains >20% obvious errors → Clean or re-transcribe before synthesis
