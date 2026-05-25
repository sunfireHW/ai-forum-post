#!/usr/bin/env python3
"""
AI Forum Post Pipeline
从B站阅读类UP主视频提取口播内容，加工后生成论坛帖子。

流程：
1. 读取 up主-list.json
2. 对每个UP主，筛选T-1（昨天）发布的视频
3. 提取口播内容（字幕 → AI字幕 → 音频+ASR）
4. AI参考加工生成原创论坛帖子
5. 输出帖子内容

依赖：
    pip install requests funasr modelscope
    # 或 brew install yt-dlp / pip install yt-dlp
    # ASR 备选: pip install faster-whisper

ASR 配置：
    export ASR_ENGINE="funasr"    # funasr (推荐，中文好) | whisper

LLM 配置示例（推荐 DeepSeek）：
    # DeepSeek (推荐，中文强、性价比高)
    export LLM_BASE_URL="https://api.deepseek.com/v1"
    export OPENAI_API_KEY="sk-xxx"
    export LLM_MODEL="deepseek-chat"

    # DeepSeek 推理模型（质量更高，适合长文）
    export LLM_MODEL="deepseek-reasoner"

    # OpenAI
    export OPENAI_API_KEY="sk-xxx"
    export LLM_MODEL="gpt-4o-mini"

    # 本地 Ollama
    export LLM_BASE_URL="http://localhost:11434/v1"
    export OPENAI_API_KEY="ollama"
    export LLM_MODEL="qwen2.5:7b"
"""

import json
import os
import re
import subprocess
import sys
import time  # added for rate-limit avoidance
import random  # randomized delay for rate-limit avoidance
from datetime import datetime, timedelta
from pathlib import Path

import requests

# ========== 配置 ==========
SKILL_ROOT = Path(__file__).resolve().parent.parent
UP主_LIST_PATH = SKILL_ROOT / "up主-list.json"
# 用户数据放在家目录，与技能包分离
USER_DATA_DIR = Path.home() / ".ai-forum-post"
OUTPUT_DIR = USER_DATA_DIR
AUDIO_DIR = OUTPUT_DIR / "audio"
TRANSCRIPT_DIR = OUTPUT_DIR / "transcripts"
POSTS_DIR = OUTPUT_DIR / "posts"
CONFIG_PATH = OUTPUT_DIR / "config.json"
CACHE_DIR = OUTPUT_DIR / "cache"
COOKIES_FILE = USER_DATA_DIR / "cookies.txt"

# ASR 配置
ASR_ENGINE = os.environ.get("ASR_ENGINE", "funasr").lower()  # funasr (推荐) | whisper
WHISPER_MODEL = "base"  # tiny | base | small
WHISPER_DEVICE = "cpu"  # cpu | cuda

# Cookies 配置：优先用 cookies.txt，否则从 Chrome 读取
BROWSER_FOR_COOKIES = "chrome"


def _yt_dlp_cookie_args() -> list[str]:
    """返回 yt-dlp 的 cookies 参数，优先用文件，否则从浏览器读取"""
    if COOKIES_FILE.exists():
        return ["--cookies", str(COOKIES_FILE)]
    return ["--cookies-from-browser", BROWSER_FOR_COOKIES]


# 增强请求伪装，降低被 B站 拦截的概率
_YT_DLP_EXTRA_ARGS = [
    "--user-agent", "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/136.0.0.0 Safari/537.36",
    "--add-header", "Referer:https://space.bilibili.com",
    "--add-header", "Origin:https://space.bilibili.com",
]

# ========== 配置管理 ==========

def load_config() -> dict:
    """读取配置文件，不存在则返回默认值"""
    defaults = {
        "llm_provider": "openai",
        "llm_model": "deepseek-v4-flash",
        "llm_base_url": "https://api.deepseek.com/v1",
        "api_key": "",
    }
    if CONFIG_PATH.exists():
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                file_config = json.load(f)
                defaults.update(file_config)
        except Exception as e:
            print(f"  [警告] 读取配置文件失败: {e}")
    return defaults


def save_config(config: dict):
    """保存配置到文件"""
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(config, f, ensure_ascii=False, indent=2)
    print(f"  配置已保存至: {CONFIG_PATH}")


def interactive_setup() -> dict:
    """首次使用交互式配置向导"""
    # 检测是否在非交互环境运行
    if not sys.stdin.isatty():
        print("\n  [提示] 当前不是交互式终端，无法进行配置向导。")
        print("  [提示] 请通过环境变量配置后重试：")
        print(f"    OPENAI_API_KEY=\"你的API Key\" LLM_MODEL=\"deepseek-v4-flash\" python3 scripts/forum-post-pipeline.py")
        print(f"  或者在终端中直接运行脚本进行交互式配置。")
        sys.exit(1)

    print("\n" + "=" * 50)
    print("首次使用 — 请配置LLM API信息")
    print("=" * 50)

    print("\n请选择LLM提供商:")
    print("  1) DeepSeek (推荐，中文强、性价比高)")
    print("  2) OpenAI")
    print("  3) Ollama (本地部署)")
    print("  4) Claude (Anthropic)")
    choice = input("请选择 [1]: ").strip() or "1"

    config = {}

    provider_map = {"1": "openai", "2": "openai", "3": "openai", "4": "claude"}
    base_url_map = {
        "1": "https://api.deepseek.com/v1",
        "2": "https://api.openai.com/v1",
        "3": "http://localhost:11434/v1",
        "4": "https://api.anthropic.com/v1",
    }
    config["llm_provider"] = provider_map.get(choice, "openai")
    config["llm_base_url"] = base_url_map.get(choice, "")

    if choice == "1":
        print("\n可用模型:")
        print("  1) deepseek-v4-flash (⭐ 推荐，极速低成本)")
        print("  2) deepseek-chat")
        print("  3) deepseek-reasoner")
        mc = input("请选择模型 [1]: ").strip() or "1"
        model_map = {"1": "deepseek-v4-flash", "2": "deepseek-chat", "3": "deepseek-reasoner"}
        config["llm_model"] = model_map.get(mc, "deepseek-v4-flash")
    elif choice == "2":
        config["llm_model"] = input("请输入模型名 [gpt-4o-mini]: ").strip() or "gpt-4o-mini"
    elif choice == "3":
        config["llm_model"] = input("请输入模型名 [qwen2.5:7b]: ").strip() or "qwen2.5:7b"
    elif choice == "4":
        config["llm_model"] = input("请输入模型名 [claude-sonnet-4-6]: ").strip() or "claude-sonnet-4-6"

    api_key = input("\n请输入 API Key: ").strip()
    config["api_key"] = api_key

    save_config(config)
    return config

# B站 API
BILI_VIEW_API = "https://api.bilibili.com/x/web-interface/view"
BILI_PLAYER_API = "https://api.bilibili.com/x/player/v2"

_bili_cookies: dict | None = None
BVID_DATE_CACHE_PATH = CACHE_DIR / "bvid_dates.json"


def _get_bili_cookies() -> dict:
    """从 cookies.txt (Netscape格式) 读取 B站 cookies"""
    global _bili_cookies
    if _bili_cookies is not None:
        return _bili_cookies
    _bili_cookies = {}
    if COOKIES_FILE.exists():
        try:
            with open(COOKIES_FILE, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line or line.startswith("#"):
                        continue
                    parts = line.split("\t")
                    if len(parts) >= 7:
                        _bili_cookies[parts[5]] = parts[6]
        except Exception as e:
            print(f"  [警告] 读取 cookies.txt 失败: {e}")
    return _bili_cookies


def _load_up主_cache(mid: str, date_str: str) -> list[str] | None:
    """读取当日UP主BVID缓存"""
    cache_path = CACHE_DIR / f"{mid}_{date_str}.json"
    if cache_path.exists():
        try:
            with open(cache_path, "r") as f:
                return json.load(f)
        except Exception:
            return None
    return None


def _save_up主_cache(mid: str, date_str: str, bvid_list: list[str]):
    """缓存当日UP主BVID列表"""
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache_path = CACHE_DIR / f"{mid}_{date_str}.json"
    with open(cache_path, "w") as f:
        json.dump(bvid_list, f)


def _load_bvid_date_cache() -> dict:
    """读取 BVID 日期缓存（永久缓存，上传日期不会改变）"""
    if BVID_DATE_CACHE_PATH.exists():
        try:
            with open(BVID_DATE_CACHE_PATH, "r") as f:
                return json.load(f)
        except Exception:
            return {}
    return {}


def _save_bvid_date_cache(cache: dict):
    """保存 BVID 日期缓存"""
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    with open(BVID_DATE_CACHE_PATH, "w") as f:
        json.dump(cache, f)


def ensure_dirs():
    for d in [OUTPUT_DIR, AUDIO_DIR, TRANSCRIPT_DIR, POSTS_DIR, CACHE_DIR]:
        d.mkdir(parents=True, exist_ok=True)


def load_up主_list(path: Path) -> list[dict]:
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    return [u for u in data.get("up主", []) if u.get("selected", False)]


# B站 API 请求头（防拦截）
_BILI_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/136.0.0.0 Safari/537.36",
    "Referer": "https://www.bilibili.com",
}


def get_video_info(bvid: str) -> dict | None:
    """获取视频基本信息（标题、CID、发布日期等），带 cookies 避免限流"""
    try:
        resp = requests.get(
            BILI_VIEW_API,
            params={"bvid": bvid},
            cookies=_get_bili_cookies(),
            headers=_BILI_HEADERS,
            timeout=15,
        )
        data = resp.json()
        if data.get("code") != 0:
            return None
        return data["data"]
    except Exception as e:
        print(f"  [错误] 获取视频信息失败: {e}")
        return None


def get_subtitles(bvid: str, cid: int) -> list[dict]:
    """获取B站字幕列表（上传字幕 + AI字幕），带 cookies 避免限流"""
    try:
        resp = requests.get(
            BILI_PLAYER_API,
            params={"cid": cid, "bvid": bvid},
            cookies=_get_bili_cookies(),
            headers=_BILI_HEADERS,
            timeout=15,
        )
        data = resp.json()
        if data.get("code") != 0:
            return []
        return data.get("data", {}).get("subtitle", {}).get("subtitles", [])
    except Exception as e:
        print(f"  [错误] 获取字幕列表失败: {e}")
        return []


def fetch_subtitle_content(subtitle_url: str) -> str:
    """下载字幕文件并提取纯文本"""
    try:
        if not subtitle_url:
            return ""
        if subtitle_url.startswith("//"):
            subtitle_url = "https:" + subtitle_url
        resp = requests.get(subtitle_url, timeout=15)
        data = resp.json()
        return "\n".join(item["content"] for item in data.get("body", []))
    except Exception as e:
        print(f"  [错误] 下载字幕内容失败: {e}")
        return ""


def download_audio(bvid: str, output_path: Path) -> bool:
    """使用 yt-dlp 下载视频音频为 mp3"""
    try:
        url = f"https://www.bilibili.com/video/{bvid}"
        cmd = [
            "yt-dlp", *_yt_dlp_cookie_args(), *_YT_DLP_EXTRA_ARGS,
            "-f", "bestaudio/best",
            "--extract-audio",
            "--audio-format", "mp3",
            "--audio-quality", "128K",
            "-o", str(output_path.with_suffix(".%(ext)s")),
            url,
        ]
        subprocess.run(cmd, check=True, capture_output=True, text=True)
        return True
    except subprocess.CalledProcessError as e:
        err = e.stderr[:300]
        if "Requested format is not available" in err:
            print(f"  [错误] 该视频无可用音频流，跳过")
        else:
            print(f"  [错误] 音频下载失败: {err}")
        return False
    except FileNotFoundError:
        print("  [错误] 未找到 yt-dlp，请安装: pip install yt-dlp 或 brew install yt-dlp")
        return False


def transcribe_with_funasr(audio_path: Path) -> str:
    """使用 FunASR (阿里达摩院) 本地转录音频，中文效果优于 Whisper"""
    try:
        from funasr import AutoModel

        # Paraformer-zh: 中文语音识别模型，支持长音频
        model = AutoModel(
            model="paraformer-zh",
            model_revision="v2.0.4",
            vad_model="fsmn-vad",
            vad_model_revision="v2.0.4",
            punc_model="ct-punc",
            punc_model_revision="v2.0.4",
        )
        result = model.generate(input=str(audio_path), batch_size_s=300)

        if result and len(result) > 0:
            text = result[0].get("text", "")
            print(f"  [FunASR] 转录完成，长度: {len(text)} 字")
            return text
        return ""
    except ImportError:
        print("  [错误] 未安装 FunASR，请运行: pip install funasr modelscope")
        return ""
    except Exception as e:
        print(f"  [错误] FunASR 转录失败: {e}")
        return ""


def transcribe_with_whisper(audio_path: Path) -> str:
    """使用 faster-whisper 本地转录音频（备选方案）"""
    try:
        from faster_whisper import WhisperModel

        model = WhisperModel(WHISPER_MODEL, device=WHISPER_DEVICE, compute_type="int8")
        segments, info = model.transcribe(str(audio_path), beam_size=5, language="zh")

        print(f"  [Whisper] 检测到语言: {info.language}, 概率: {info.language_probability:.2f}")

        transcript_lines = []
        for segment in segments:
            transcript_lines.append(segment.text)

        return "\n".join(transcript_lines)
    except ImportError:
        print("  [错误] 未安装 faster-whisper，请运行: pip install faster-whisper")
        return ""
    except Exception as e:
        print(f"  [错误] Whisper 转录失败: {e}")
        return ""


def transcribe_audio(audio_path: Path) -> str:
    """根据配置选择 ASR 引擎转录音频"""
    if ASR_ENGINE == "funasr":
        return transcribe_with_funasr(audio_path)
    elif ASR_ENGINE == "whisper":
        return transcribe_with_whisper(audio_path)
    else:
        print(f"  [错误] 不支持的 ASR_ENGINE: {ASR_ENGINE} (支持: funasr, whisper)")
        return ""


def clean_asr_noise(text: str) -> str:
    """清理ASR口癖和噪音"""
    # 去除重复词（如"就是就是就是" → "就是"）
    text = re.sub(r"(.)\1{3,}", r"\1", text)
    # 去除常见口癖
    fillers = ["嗯", "啊", "呃", "就是", "那个", "这个", "对吧", "然后呢"]
    for f in fillers:
        text = re.sub(rf"{f}+", f, text)
    # 去除多余空格和换行
    text = re.sub(r"\n+", "\n", text)
    text = re.sub(r" +", " ", text)
    return text.strip()


def _extract_title_keywords(title: str) -> list[str]:
    """从标题提取关键词用于校验字幕相关性。
    优先提取书名号《》内的书名，否则取标题前15字。"""
    # 提取书名号内的书名
    books = re.findall(r'《([^》]+)》', title)
    if books:
        return books
    # 无书名号则取标题前15字（去除标点）
    clean = re.sub(r'[^\w一-鿿-]', '', title)
    if len(clean) >= 5:
        return [clean[:15]]
    return [title[:20]] if title else []


def _check_subtitle_relevance(transcript: str, title: str) -> bool:
    """校验字幕内容是否与标题相关。
    如果字幕文本包含标题中的关键书名/关键词则通过。"""
    keywords = _extract_title_keywords(title)
    if not keywords:
        return True
    transcript_lower = transcript.lower()
    for kw in keywords:
        if kw.lower() in transcript_lower:
            return True
    return False


def extract_transcript(bvid: str, cid: int, title: str) -> str:
    """
    三级递进提取口播内容：
    1. 上传字幕 → 2. AI字幕（校验内容相关性） → 3. 音频下载 + ASR
    """
    print(f"  正在提取口播内容: {title[:40]}...")

    # 方案1 & 2: 尝试获取字幕（上传字幕优先，AI字幕次之）
    subtitles = get_subtitles(bvid, cid)

    if subtitles:
        # 优先使用上传字幕，其次是AI字幕
        uploaded = [s for s in subtitles if not s.get("lan", "").startswith("ai-")]
        ai_subs = [s for s in subtitles if s.get("lan", "").startswith("ai-")]

        chosen = uploaded[0] if uploaded else (ai_subs[0] if ai_subs else None)

        if chosen:
            sub_type = "上传字幕" if chosen in uploaded else "AI字幕"
            print(f"  [方案1/2] 使用B站{sub_type}")
            transcript = fetch_subtitle_content(chosen["subtitle_url"])

            # 上传字幕直接信任；AI字幕需要校验相关性
            if chosen in ai_subs and not _check_subtitle_relevance(transcript, title):
                keywords = _extract_title_keywords(title)
                print(f"    [警告] AI字幕内容与标题不匹配（未找到关键词: {keywords}），降级到ASR")
                # 不返回，继续走方案3
            else:
                # 保存字幕到文件
                transcript_path = TRANSCRIPT_DIR / f"{bvid}.txt"
                transcript_path.write_text(transcript, encoding="utf-8")
                print(f"  字幕已保存至 {transcript_path}")
                return transcript

    # 方案3: 下载音频 + ASR 转录
    asr_name = "FunASR" if ASR_ENGINE == "funasr" else "Whisper"
    print(f"  [方案3] 字幕不可用或校验失败，下载音频并使用{asr_name}转录...")
    audio_path = AUDIO_DIR / f"{bvid}.mp3"

    if not audio_path.exists():
        if not download_audio(bvid, audio_path):
            return ""
        # yt-dlp 输出文件名可能带扩展名变化，找一下
        possible_files = list(AUDIO_DIR.glob(f"{bvid}*.mp3"))
        if possible_files:
            audio_path = possible_files[0]
        else:
            print("  [错误] 音频文件未找到")
            return ""

    transcript = transcribe_audio(audio_path)
    if transcript:
        transcript = clean_asr_noise(transcript)
        # 保存转录结果供复用
        transcript_path = TRANSCRIPT_DIR / f"{bvid}.txt"
        transcript_path.write_text(transcript, encoding="utf-8")
        print(f"  [方案3] {asr_name}转录完成，保存至 {transcript_path}")

    return transcript


def generate_post_with_llm(video_data_list: list[dict], config: dict | None = None) -> str:
    """
    调用LLM API基于视频口播参考内容生成原创论坛帖子。
    支持 OpenAI 和 Claude API。
    配置优先级: 环境变量 > 配置文件 > 默认值
    """
    if not video_data_list:
        return ""

    # 配置解析：环境变量 > 配置文件 > 默认值
    provider = (os.environ.get("LLM_PROVIDER")
                or (config or {}).get("llm_provider", "openai")).lower()
    model = (os.environ.get("LLM_MODEL")
             or (config or {}).get("llm_model", "deepseek-v4-flash"))
    base_url = (os.environ.get("LLM_BASE_URL")
                or (config or {}).get("llm_base_url", ""))
    references = []
    for vd in video_data_list:
        references.append(
            f"【UP主：{vd['up主名']}】\n"
            f"视频标题：{vd['title']}\n"
            f"口播内容摘要：{vd['transcript'][:800]}...\n"
            f"视频链接：https://www.bilibili.com/video/{vd['bvid']}\n"
        )
    reference_text = "\n---\n".join(references)

    # 系统提示词（针对 DeepSeek 优化，中文表达更自然）
    system_prompt = (
        "你是一个活跃的论坛网友，经常逛读书板块。"
        "你看完B站读书视频后，会用自己的话发帖分享感受，像平时跟帖聊天一样自然。"
        "别人看不出你是看了视频才写的，只觉得是你自己的读书心得。"
        "核心要求："
        "1. 看完参考素材后，用自己的话重新组织，完全消化成自己的表达；"
        "2. 模仿普通网友的口吻和格式发帖，不要分1/2/3的标题段落，不要加小标题；"
        "3. 语气自然随意，像在论坛跟人聊天，不是写文章；"
        "4. 不要出现参考来源、UP主、视频、引用标注等任何痕迹；"
        "5. 开头抓人、中间聊感受、结尾抛个问题互动，整个帖子浑然一体。"
    )

    user_prompt = (
        f"下面是从B站读书视频里看到的内容，"
        f"请你像普通网友发帖一样，自然地分享感受。\n\n"
        f"=== 参考素材 ===\n"
        f"{reference_text}\n\n"
        f"记住：不要分点分段标题，不要标注来源，"
        f"就像你自己读了这本书后的真实感想一样发帖。"
    )

    if provider == "openai" or base_url:
        # 支持 OpenAI API 及兼容端点（Ollama、vLLM、LM Studio 等）
        api_key = (os.environ.get("OPENAI_API_KEY")
                   or (config or {}).get("api_key", "sk-no-key-required"))
        url = base_url.rstrip("/") + "/chat/completions" if base_url else "https://api.openai.com/v1/chat/completions"

        resp = requests.post(
            url,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": model,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                "temperature": 0.8,
                "max_tokens": 2500,
            },
            timeout=300,
        )
        resp.raise_for_status()
        data = resp.json()
        return data["choices"][0]["message"]["content"]

    elif provider == "claude":
        api_key = (os.environ.get("CLAUDE_API_KEY")
                   or (config or {}).get("api_key", ""))
        if not api_key:
            raise RuntimeError("未设置 CLAUDE_API_KEY 环境变量或配置文件中未填写 API Key")

        resp = requests.post(
            "https://api.anthropic.com/v1/messages",
            headers={
                "x-api-key": api_key,
                "anthropic-version": "2023-06-01",
                "Content-Type": "application/json",
            },
            json={
                "model": model or "claude-3-5-sonnet-20241022",
                "max_tokens": 2500,
                "temperature": 0.8,
                "system": system_prompt,
                "messages": [{"role": "user", "content": user_prompt}],
            },
            timeout=300,
        )
        resp.raise_for_status()
        data = resp.json()
        return data["content"][0]["text"]

    else:
        raise RuntimeError(f"不支持的 LLM_PROVIDER: {provider} (支持: openai, claude)")


def get_recent_dates(days: int = 3) -> list[str]:
    """返回最近N天的日期字符串列表（YYYY-MM-DD格式），默认最近10天"""
    now = datetime.now()
    return [(now - timedelta(days=i)).strftime("%Y%m%d") for i in range(1, days + 1)]


def collect_t1_videos(up主_list: list[dict]) -> list[dict]:
    """
    使用 yt-dlp 获取每个UP主的视频列表，筛选T-1（昨天）发布的视频。
    优化：批量查询BVID日期 + 永久缓存 + cookies认证
    返回: [{bvid, cid, title, up主名, up主mid, upload_date}]
    """
    recent_dates = get_recent_dates(days=10)
    recent_videos = []
    cache_date = datetime.now().strftime("%Y%m%d")
    bvid_date_cache = _load_bvid_date_cache()

    for up主 in up主_list:
        name = up主["name"]
        profile_url = up主.get("profile_url", "")

        mid_match = re.search(r"space\.bilibili\.com/(\d+)", profile_url)
        if not mid_match:
            print(f"  [跳过] {name}: 无法从URL提取mid")
            continue
        mid = mid_match.group(1)
        space_url = f"https://space.bilibili.com/{mid}/video"

        print(f"  扫描 {name} 的视频列表...")

        try:
            # 1. 获取 BVID 列表（当日缓存）
            cached = _load_up主_cache(mid, cache_date)
            if cached is not None:
                bvid_list = cached
                print(f"    使用缓存: {len(bvid_list)} 个BVID")
            else:
                cmd = [
                    "yt-dlp", *_yt_dlp_cookie_args(), *_YT_DLP_EXTRA_ARGS,
                    "--flat-playlist", "--print", "%(id)s",
                    "--playlist-end", "20", space_url,
                ]
                result = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
                if result.returncode != 0:
                    print(f"    [错误] yt-dlp 失败: {result.stderr[:150]}")
                    delay = random.uniform(2, 5)
                    print(f"    等待 {delay:.1f}s...")
                    time.sleep(delay)
                    continue
                bvid_list = [line.strip() for line in result.stdout.strip().split("\n")
                             if line.strip().startswith("BV")]
                if not bvid_list:
                    print(f"    没有视频")
                    delay = random.uniform(2, 5)
                    print(f"    等待 {delay:.1f}s...")
                    time.sleep(delay)
                    continue
                _save_up主_cache(mid, cache_date, bvid_list)

            # 2. 批量查询上传日期（优先缓存，未命中则批量 yt-dlp）
            uncached_bvids = [b for b in bvid_list if b not in bvid_date_cache]
            cached_hits = len(bvid_list) - len(uncached_bvids)
            if cached_hits > 0:
                print(f"    BVID日期缓存命中: {cached_hits} 个")

            if uncached_bvids:
                urls = [f"https://www.bilibili.com/video/{bvid}" for bvid in uncached_bvids]
                date_cmd = [
                    "yt-dlp", *_yt_dlp_cookie_args(), *_YT_DLP_EXTRA_ARGS,
                    "--print", "%(upload_date)s\t%(title)s\t%(id)s",
                ] + urls
                date_result = subprocess.run(date_cmd, capture_output=True, text=True, timeout=120)
                if date_result.returncode != 0:
                    # 批量失败，降级逐个查询
                    print(f"    批量查询失败，降级逐个查询...")
                    for bvid in uncached_bvids:
                        try:
                            fallback_cmd = [
                                "yt-dlp", *_yt_dlp_cookie_args(), *_YT_DLP_EXTRA_ARGS,
                                "--print", "%(upload_date)s\t%(title)s",
                                f"https://www.bilibili.com/video/{bvid}",
                            ]
                            fb_result = subprocess.run(fallback_cmd, capture_output=True, text=True, timeout=30)
                            if fb_result.returncode == 0:
                                parts = fb_result.stdout.strip().split("\t", 1)
                                if len(parts) >= 2:
                                    bvid_date_cache[bvid] = {"date": parts[0], "title": parts[1]}
                        except Exception:
                            continue
                else:
                    for line in date_result.stdout.strip().split("\n"):
                        if not line or "\t" not in line:
                            continue
                        parts = line.split("\t")
                        if len(parts) < 3:
                            continue
                        upload_date, title, bvid = parts[0], parts[1], parts[2]
                        bvid_date_cache[bvid] = {"date": upload_date, "title": title}

            # 3. 筛选最近10天视频
            found_count = 0
            for bvid in bvid_list:
                info = bvid_date_cache.get(bvid)
                if not info:
                    continue
                upload_date = info.get("date", "")
                if upload_date == "NA" or not upload_date:
                    continue
                if upload_date in recent_dates:
                    video_info = get_video_info(bvid)
                    if video_info:
                        recent_videos.append({
                            "bvid": bvid,
                            "cid": video_info["cid"],
                            "title": info.get("title", ""),
                            "up主名": name,
                            "up主mid": mid,
                            "upload_date": upload_date,
                        })
                        print(f"    [最近10天] {info.get('title', '')[:40]}... ({bvid})")
                        found_count += 1

            if found_count == 0:
                print(f"    无最近10天视频")

            # 4. 保存 BVID 日期缓存
            _save_bvid_date_cache(bvid_date_cache)

        except subprocess.TimeoutExpired:
            print(f"    [超时] {name} 的视频列表获取超时")
        except Exception as e:
            print(f"    [错误] {name}: {e}")

        delay = random.uniform(2, 5)
        print(f"    等待 {delay:.1f}s...")
        time.sleep(delay)

    return recent_videos


def main():
    ensure_dirs()

    print("=" * 60)
    print("AI Forum Post Pipeline")
    print("=" * 60)

    # 0. 检查配置，首次使用走交互式向导
    config = load_config()
    if config.get("api_key"):
        print(f"[0/5] 配置已就绪: {config.get('llm_provider')} / {config.get('llm_model')}")
    elif os.environ.get("OPENAI_API_KEY") or os.environ.get("CLAUDE_API_KEY"):
        print(f"[0/5] 使用环境变量配置的 API Key")
    else:
        config = interactive_setup()

    # 1. 读取UP主列表
    if not UP主_LIST_PATH.exists():
        print(f"[错误] 未找到 {UP主_LIST_PATH}")
        sys.exit(1)

    up主_list = load_up主_list(UP主_LIST_PATH)
    print(f"[1/5] 加载UP主列表: {len(up主_list)} 个")

    # 2. 筛选最近10天视频
    recent_range = f"{(datetime.now() - timedelta(days=10)).strftime('%Y-%m-%d')} ~ {(datetime.now() - timedelta(days=1)).strftime('%Y-%m-%d')}"
    print(f"[2/5] 筛选最近10天视频 ({recent_range})...")
    recent_videos = collect_t1_videos(up主_list)
    print(f"  发现 {len(recent_videos)} 个最近10天视频")

    if not recent_videos:
        print("[提示] 最近10天没有新视频，无需生成帖子")
        return

    # 3. 提取口播内容
    print("[3/5] 提取口播内容...")
    processed_videos = []

    for vd in recent_videos:
        transcript = extract_transcript(vd["bvid"], vd["cid"], vd["title"])
        if transcript:
            processed_videos.append({
                **vd,
                "transcript": transcript,
            })

    if not processed_videos:
        print("[警告] 没有成功提取到任何口播内容，退出")
        return

    print(f"[4/5] 成功提取 {len(processed_videos)} 个视频的口播内容")

    # 4. 为每个视频单独生成论坛帖子
    print("[5/5] 为每个视频生成论坛帖子...")
    for i, vd in enumerate(processed_videos, 1):
        print(f"\n  [{i}/{len(processed_videos)}] 生成帖子: {vd['title'][:40]}...")
        post_content = generate_post_with_llm([vd], config)
        if not post_content.strip():
            print(f"    [跳过] 内容为空")
            continue
        # 文件名包含BV号和标题前缀
        safe_title = re.sub(r'[^\w一-鿿-]', '_', vd['title'][:20])
        post_path = POSTS_DIR / f"{vd['bvid']}_{safe_title}.md"
        post_path.write_text(post_content, encoding="utf-8")
        print(f"    帖子已保存至: {post_path}")

    print("\n" + "=" * 60)
    print(f"完成，共生成 {len(processed_videos)} 个帖子")
    print("=" * 60)


if __name__ == "__main__":
    main()
