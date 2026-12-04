# 音渡 SoundFerry

把视频链接丢进去，把声音"渡"出来 —— 不损失一个采样点。

视频音频提取 + 格式转换工具，本地运行，链接不上传。

---

## 快速开始

1. 双击 `启动.bat`
2. 首次运行会自动安装 Python 依赖（约 20MB），之后秒开
3. 浏览器自动打开 `http://127.0.0.1:8765`
4. 粘贴视频链接 → 解析 → 选格式 → 提取音频

> 启动后会有一个黑色命令行窗口，**它就是服务本体，关掉窗口服务就停**。
> 用到一半页面提示"127.0.0.1 已拒绝连接"，说明服务被关了，重新双击 `启动.bat` 再刷新页面即可。

命令行运行：

```bat
py -m app.main                 :: 自动选端口并打开浏览器
py -m app.main --port 8765     :: 固定端口
py -m app.main --no-browser    :: 不自动开浏览器
```

---

## 功能

- 支持链接：B站、抖音、YouTube、小红书、微博、以及 mp4 / m4a / webm / m3u8 直链，覆盖 yt-dlp 的全部站点
- 输出格式：M4A、MP3、WAV、FLAC、AAC、OGG、MKA
- 多音轨视频（如多语言）可指定音轨
- 批量粘贴多行链接（`POST /api/tasks/batch`）
- 实时进度：下载速度、剩余时间、提取进度
- 历史记录（SQLite），可试听、下载、打开所在文件夹
- 封面与元数据自动写入成品
- 需要登录的视频：设置里选一个已登录的浏览器，只读调用其 Cookie

---

## 抖音 / 小红书这类站点的 Cookie

抖音连公开视频也要求带 Cookie，而且详情接口还要求请求签名，纯 HTTP 一律 403。工具做了两层方案：

**第一层：浏览器桥接（默认开启，推荐）**
粘贴抖音链接后，音渡会让本机浏览器（自动查找 联想 / Chrome / Edge）打开这条视频，从播放产生的媒体请求里取出真实音轨地址，再下载、直拷成 M4A。实测 4 分半的视频 2.2MB，MD5 逐包一致。
要求：浏览器允许以调试端口启动；若浏览器已经在运行，工具会新开一个标签页，不影响你现有窗口。首次会占用几秒，之后同一条链接秒出。

**第二层：cookies.txt（桥接不可用时）**

- Chrome / Edge 装扩展 `Get cookies.txt LOCALLY` → 打开 douyin.com 让视频正常加载 → 导出该站点 cookies.txt → 设置里「Cookie 文件」选中，或直接放成 `SoundFerry\cookies.txt`
- 也可以把「Cookie 来源」选成 FireFox / 旧版 Chromium；新版 Chrome 的 App-Bound 加密会导致读取失败

> 分享口令 ≠ 链接。抖音 App 的"复制链接"有时给的是纯口令文本，里面没有可访问的地址，工具会明确提示；此时请点【分享 → 复制链接】拿到 `https://v.douyin.com/xxxx/` 这类地址。

---

## "无损"是怎么保证的

工具不会无脑转码，而是先探测源音轨编码，再决定处理路径：

| 路径 | 命令本质 | 何时使用 | 损失 |
|---|---|---|---|
| **直拷 copy** | `-map 0:a:0 -c:a copy` | 目标容器能装源编码（AAC→M4A、MP3→MP3、Opus→OGG…） | **0**，未解码未重编码 |
| **无损封装 wrap** | `-c:a pcm_s16le` / `-c:a flac` | 源是有损编码，用户要 WAV / FLAC | 无二次损失（无法造出源里没有的信息） |
| **有损转码 encode** | `libmp3lame` / `aac` | 用户明确要不同编码 | 有二次压缩，界面会显式提示并推荐替代 |

直拷完成后会自动做 **音频包 MD5 比对**（`-c copy -f md5`），逐包一致才显示"确认 0 损失"。AAC → ADTS 因要加封装头，改用帧参数比对。

---

## 目录结构

```
SoundFerry/
├─ app/
│  ├─ main.py            启动入口（选端口 + 开浏览器）
│  ├─ api.py             REST 接口
│  ├─ manager.py         任务调度（解析→下载→提取→校验）
│  ├─ store.py           配置 + SQLite 历史
│  ├─ core/
│  │  ├─ resolver.py     链接解析 / ffmpeg 探测
│  │  ├─ downloader.py   只下音轨的下载器
│  │  ├─ extractor.py    ffmpeg 提取 + MD5 无损校验
│  │  ├─ formats.py      格式决策矩阵
│  │  └─ errors.py       错误分类
│  └─ web/               前端（纯静态，无构建）
├─ bin/ffmpeg.exe        内置 ffmpeg
├─ output/               成品音频
├─ cache/                临时下载（完成即清理）
├─ data/                 配置与 history.db
├─ 启动.bat
└─ build.ps1             打包成 exe
```

---

## 界面主题（清新绿，可延展）

前端不带构建，样式全部在 `app/web/style.css`，主题通过 `:root` 里的设计令牌控制，换肤只需覆盖变量，不用动组件：

- 色板：`--green-50/100/200/400/500/600/700`、`--teal-500`
- 背景与表面：`--bg`、`--bg-grad-1/2`、`--surface`、`--surface-solid`、`--surface-soft`
- 线与文字：`--line`、`--line-strong`、`--text`、`--text-soft`、`--muted`、`--dim`
- 状态：`--warn/--warn-bg`、`--bad/--bad-bg`
- 主渐变与阴影：`--grad`、`--grad-soft`、`--shadow-sm/--shadow/--shadow-lg`
- 圆角与缓动：`--radius`、`--radius-sm`、`--ease`

要再出一套主题（例如深色或品牌色），复制一份 `:root` 变量块改成 `body[data-theme="xxx"] { … }` 即可，页面结构、任务卡 DOM 契约（`article.task[data-id]` / `.task-title` / `.status-pill` / `.bar > .bar-fill` / `.task-sub` / `.task-actions`）与 `data-act` 分发逻辑都不需要改。

任务卡操作区：主操作是实心渐变胶囊「试听」（`.play-btn`），次级操作为线性图标按钮（`.act-btn`，`folder / download / remove`），运行中与失败态分别是 `.ghost-act` 的「取消 / 移除」。新增操作只需在 `iconBtn()` 里加一条 `data-act` 并在 `onTaskAction()` 里补分支。

---

## 接口（前端 / 未来小程序共用）

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/api/probe` | `{url}` → 标题、时长、封面、音轨列表、推荐格式 |
| POST | `/api/tasks` | `{url, format, format_id?, meta?}` → 创建任务 |
| POST | `/api/tasks/batch` | `{urls[], format}` → 批量创建 |
| GET | `/api/tasks` | 任务列表（进度、状态、校验结果） |
| POST | `/api/tasks/{id}/cancel` | 取消 |
| GET | `/api/file/{id}?download=1` | 试听 / 下载成品 |
| GET/POST | `/api/settings` | 输出目录、Cookie 来源、并发数 |
| POST | `/api/update-ytdlp` | 升级解析器 |

服务只监听 `127.0.0.1`，外网不可达。

---

## ffmpeg 从哪来

这个工具依赖 ffmpeg，但仓库里没有 `bin/ffmpeg.exe`（太大 + 跨平台）。三层兜底：

1. **普通用户** 什么都不用管。`pip install -r requirements.txt` 时会装 `imageio-ffmpeg`，它首次运行会自动下载一份 ffmpeg 二进制（跨平台，约 70MB），路径在 `app/core/resolver.py` 里的 `ffmpeg_exe()` 会自动 fallback 到它。
2. **开发者打包 exe**（跑 `build.ps1`）需要 `bin/ffmpeg.exe`。两种获取方式：
   - `启动.bat --download-ffmpeg`（自动从 gyan.dev 下载 Windows build 到 bin/）
   - 手动去 https://www.gyan.dev/ffmpeg/builds/ 下载 `ffmpeg-release-essentials.zip`，解压后把 `ffmpeg.exe` 丢进 `bin/` 即可

## 常见问题

**解析报"链接无法识别"**
站点不支持或链接不是视频页地址。复制视频页面的原始链接，而不是分享短链。

**"需要登录或会员权限"**
在设置里选一个已登录该网站的浏览器（Chrome / Edge / Firefox），工具只读取 Cookie，不上传。

**提取出来没声音 / 报无音轨**
该视频本身就是无声视频，或音轨被封在 DRM 里（如 Netflix），后者不做支持。

**站点改版后失效**
点设置里的"检查更新解析器"升级 yt-dlp，绝大多数站点问题能自愈。

**想要更小体积**
M4A 直拷是体积与音质的平衡点；FLAC 是归档用的无损，体积大 3–8 倍。

---

## 后续规划

- 桌面端：托盘常驻、右键"粘贴即提取"、拖拽本地视频
- 微信小程序：后端 API 已与前端解耦，小程序复用同一套接口（需部署到云服务器）
- 付费能力：会员额度、批量队列优先级、云端转码（放在小程序阶段再做）

---

## 合规

仅用于处理你本人有权使用的素材。遇到 DRM 保护内容会直接报错，不做任何绕过。
