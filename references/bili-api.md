# B站 API 参考

## 视频信息

```
GET https://api.bilibili.com/x/web-interface/view?bvid={bvid}
```

返回: `data.cid`, `data.title`, `data.pubdate`

## 字幕列表

```
GET https://api.bilibili.com/x/player/v2?cid={cid}&bvid={bvid}
```

返回: `data.subtitle.subtitles[]` — `lan`, `subtitle_url`

## 字幕内容

```
GET https:{subtitle_url}
```

返回: `body[]` — `{content, start, end}`

## UP主视频列表（需 Chrome cookies）

```
yt-dlp --cookies-from-browser chrome --flat-playlist \
  --print "%(upload_date)s\t%(title)s\t%(id)s" \
  --playlist-end 20 \
  "https://space.bilibili.com/{mid}/video"
```

## 音频下载

```bash
yt-dlp -f "bestaudio" --extract-audio --audio-format mp3 \
  --audio-quality 128K "https://www.bilibili.com/video/{bvid}"
```
