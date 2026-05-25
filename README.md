# AI Forum Post · B站读书内容 → 论坛帖子

自动从B站读书类UP主视频提取口播内容，加工后生成原创论坛帖子。

## 前置依赖

- **Python 3.11+**
- **Chrome 浏览器**：需要登录B站账号
- **Clash/V2Ray 等代理**（用于访问 GitHub 和下载模型）

### 安装 Python 依赖

```bash
pip install yt-dlp funasr modelscope browser-cookie3 requests
```

或分别安装：

```bash
pip install yt-dlp
pip install funasr modelscope
pip install browser-cookie3
```

## 快速开始

### 1. 配置 B站 Cookies（必须）

B站 Space 页面有反爬机制，需要登录后的 Cookies 才能稳定访问。

**方式一：自动导出（推荐）**

确保 Chrome 已登录 B站，然后运行：

```bash
python3 -c "
import browser_cookie3

cj = browser_cookie3.chrome(domain_name='bilibili.com')
output = '# Netscape HTTP Cookie File\n'
for cookie in cj:
    domain = cookie.domain
    if not domain.startswith('.'):
        domain = '.' + domain
    output += f'{domain}\tTRUE\t{cookie.path}\tFALSE\t{cookie.expires or 0}\t{cookie.name}\t{cookie.value}\n'

import os
os.makedirs(os.path.expanduser('~/.ai-forum-post'), exist_ok=True)
with open(os.path.expanduser('~/.ai-forum-post/cookies.txt'), 'w') as f:
    f.write(output)
print('Cookies 已导出')
"
```

**方式二：手动导出**

安装 Chrome 扩展 [Get cookies.txt LOCALLY](https://chrome.google.com/webstore/detail/get-cookiestxt-locally/cclelndahbckofkjlaflpkgaepabmomo)，在 B站页面导出并保存到 `~/.ai-forum-post/cookies.txt`。

### 2. 配置 API Key

```bash
cd ~/.claude/skills/ai-forum-post
python scripts/forum-post-pipeline.py
```

首次运行会进入交互式配置向导：

```
首次使用 — 请配置LLM API信息

请选择LLM提供商:
  1) DeepSeek (推荐，中文强、性价比高)
  2) OpenAI
  3) Ollama (本地部署)
  4) Claude (Anthropic)
请选择 [1]: 1

可用模型:
  1) deepseek-v4-flash (⭐ 推荐，极速低成本)
  2) deepseek-chat
  3) deepseek-reasoner
请选择模型 [1]: 1

请输入 API Key: sk-xxxxx
配置已保存，下次自动读取。
```

配置保存到 `~/.ai-forum-post/config.json`。

### 3. 配置 UP主列表

编辑 `up主-list.json`，修改 `selected` 字段控制哪些 UP主参与抓取：

```json
{
  "up主": [
    {
      "name": "古必的精读书柜",
      "fans": "73.1万",
      "profile_url": "https://space.bilibili.com/72275943",
      "selected": true
    }
  ]
}
```

### 4. 运行流水线

```bash
cd ~/.claude/skills/ai-forum-post
python scripts/forum-post-pipeline.py
```

## 配置

### 环境变量

| 环境变量 | 默认值 | 说明 |
|---------|--------|------|
| `OPENAI_API_KEY` | 配置文件中的值 | DeepSeek/OpenAI API Key |
| `LLM_MODEL` | `deepseek-v4-flash` | 模型名 |
| `LLM_BASE_URL` | `https://api.deepseek.com/v1` | API 地址 |
| `ASR_ENGINE` | `funasr` | ASR 引擎 (`funasr` / `whisper`) |

配置优先级：环境变量 > `~/.ai-forum-post/config.json` > 默认值

### 修改抓取日期范围

默认抓取**最近10天**的视频。如需修改，编辑 `scripts/forum-post-pipeline.py`：

```python
# 第 ~570 行
recent_dates = get_recent_dates(days=10)  # 改为需要的天数
```

## 流程

```
UP主列表 → 筛选最近N天视频 → 智能字幕提取 → 每个视频单独生成帖子
              ↓                      ↓
         yt-dlp + Cookies      三级递进：
         伪装请求头             1. 上传字幕
                               2. AI字幕（内容校验）
                               3. FunASR 音频转录
```

**AI字幕内容校验**：提取标题中书名号《》内的书名，校验字幕是否包含该关键词。不匹配则自动降级到 FunASR 重新转录，避免识别到背景音乐或贴片广告。

## 输出目录

运行产出保存在 `~/.ai-forum-post/`：

```
~/.ai-forum-post/
├── config.json          # API 配置
├── cookies.txt          # B站 Cookies
├── audio/               # 下载的音频（FunASR 转录用）
├── transcripts/         # 每个视频的字幕/转录文本（BV号命名）
│   ├── BV1pELq6SEhB.txt
│   ├── BV1deG86yEpY.txt
│   └── ...
├── posts/               # 每个视频生成的论坛帖子（BV号+标题命名）
│   ├── BV1pELq6SEhB_主席的_又战又和_.md
│   ├── BV1deG86yEpY__人生是自己的_橘子.md
│   └── ...
└── cache/               # BVID 和日期缓存
```

**每个视频独立输出**：
- 字幕/转录文本：`transcripts/BVxxxx.txt`
- 论坛帖子：`posts/BVxxxx_标题前缀.md`

## 目录结构

```
├── SKILL.md                         # 技能定义（Claude Code 用）
├── up主-list.json                   # UP主列表
├── scripts/
│   └── forum-post-pipeline.py       # 主流水线脚本
├── references/
│   └── bili-api.md                  # B站 API 参考
├── README.md                        # 本文件
├── README.en.md                     # 英文说明
├── LICENSE                          # MIT 许可证
└── .gitignore
```

## 常见问题

**Q: yt-dlp 报错 412/352（请求被拦截）**

A: Cookies 未配置或已过期。重新运行 Cookies 导出步骤，确保 Chrome 已登录 B站。

**Q: FunASR 模型下载慢/失败**

A: 需要代理访问 modelscope.cn。确保 Clash/V2Ray 等代理工具已开启，并配置终端代理：

```bash
export https_proxy=http://127.0.0.1:7890
```

**Q: 某些视频字幕内容和标题不匹配（如识别出美食/汽车内容）**

A: 脚本已内置 AI字幕内容校验。如果 B站 AI字幕识别错误（如识别了背景音乐或贴片广告），会自动降级到 FunASR 音频转录。校验逻辑基于标题中书名号《》内的关键词匹配。

**Q: 生成的帖子是空的或内容不符**

A: 检查 `~/.ai-forum-post/transcripts/` 中对应 BV号的字幕文件，确认口播内容是否正确提取。
