# AI Forum Post · B站读书内容 → 论坛帖子

自动从B站读书类UP主视频提取口播内容，加工后生成原创论坛帖子。

## 前置依赖

- **Python 3.11+**（FunASR 需要 conda 环境 Python 3.11）
- **yt-dlp**：`pip install yt-dlp` 或 `brew install yt-dlp`
- **FunASR**（推荐中文ASR）：在 conda 环境安装 `pip install funasr modelscope`
- **Chrome 浏览器**：需要登录B站账号，用于绕过Space页面限流

## 快速开始

```bash
cd ~/.claude/skills/ai-forum-post

# 首次运行（交互式配置API Key）
python scripts/forum-post-pipeline.py

# 后续直接运行（自动读取配置）
python scripts/forum-post-pipeline.py
```

首次运行会引导你选择LLM提供商（推荐 DeepSeek）并输入 API Key，配置自动保存。

## 配置

| 环境变量 | 默认值 | 说明 |
|---------|--------|------|
| `OPENAI_API_KEY` | 配置文件中的值 | DeepSeek/OpenAI API Key |
| `LLM_MODEL` | `deepseek-v4-flash` | 模型名 |
| `LLM_BASE_URL` | `https://api.deepseek.com/v1` | API 地址 |
| `ASR_ENGINE` | `funasr` | ASR 引擎 (funasr / whisper) |

配置优先级：环境变量 > `output/config.json` > 默认值

## 流程

```
up主-list.json → T-1视频筛选 → 三级转录(字幕→AI字幕→ASR) → LLM生成帖子
```

## 目录结构

```
├── SKILL.md                         # 技能定义
├── up主-list.json                   # UP主列表（编辑此文件增删UP主）
├── scripts/
│   └── forum-post-pipeline.py       # 主流水线脚本
├── output/                          # 运行产出（不提交git）
│   ├── config.json                  # API配置
│   ├── audio/                       # 下载的音频
│   ├── transcripts/                 # ASR转录文本
│   └── posts/                       # 生成的论坛帖子
├── references/                      # 参考文档
└── assets/                          # 资源文件
```
