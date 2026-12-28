# Windows 服务器部署指南（make-and-publish 中文流水线）

在 Windows Server 上每日自动制作并发布「AI财知道」视频。本文是**拉代码后的完整 TODO**。

---

## 一、前置条件

| 项目 | 要求 |
|------|------|
| 系统 | Windows Server 2019+ 或 Windows 10/11 |
| 权限 | 管理员（安装依赖、注册计划任务） |
| 网络 | 可访问 GitHub、Kiro、百炼、火山 TTS、各创作者平台 |
| 桌面 | **首次登录 cookie 必须 RDP 进桌面会话**（扫码/有头 Chrome） |
| 账号 | Cursor API、Kiro API、百炼 API、火山 TTS 已开通 |

---

## 二、一键安装

```powershell
cd C:\path\to\AIVideo
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
.\setup-windows.ps1 -UseWinget
```

脚本会安装/检测：Git、Python 3.10–3.12、ffmpeg、Chrome、主 `.venv`、`vendor/social-auto-upload`。**已装 Google Chrome 时无需 `patchright install chromium`**（项目用 `channel=chrome` 调系统 Chrome）。

---

## 三、部署 TODO 清单

按顺序勾选：

### 1. 拉代码

**国内服务器若 `github.com` 连不上**，用镜像（仅适用于**公开仓库**；私有库见下文「私有仓库」）：

```powershell
# 方式 A：域名替换（优先试，一般最稳）
git clone https://kkgithub.com/lhzwb2008/AIVideo.git

# 方式 B：URL 前缀代理（镜像失效时换 ghproxy.net / gh.llkk.cc）
git clone https://ghproxy.net/https://github.com/lhzwb2008/AIVideo.git

# 方式 C：gitclone
git clone https://gitclone.com/github.com/lhzwb2008/AIVideo.git
```

装好后可设**全局镜像**，以后 `git pull` 也走代理（仅 HTTPS 公开库）：

```powershell
git config --global url."https://ghproxy.net/https://github.com/".insteadOf "https://github.com/"
cd AIVideo
git pull
```

`setup-windows.ps1` 里克隆 `social-auto-upload` 若同样失败，可手动：

```powershell
git clone https://kkgithub.com/dreammis/social-auto-upload.git vendor\social-auto-upload
.\setup-windows.ps1 -SkipSau
```

**私有仓库**镜像站无法代登录，只能三选一：
1. 在服务器生成 SSH 密钥并加到 GitHub → `git clone git@github.com:lhzwb2008/AIVideo.git`
2. 本机打包 zip/scp 上传到服务器
3. 在 Gitee 导入 GitHub 仓库，从 Gitee 克隆

- [ ] 代码已在 `C:\AIVideo`（或你选的路径）
- [ ] 确认 `assets/`、`assets/bgm/`、字体文件存在

### 2. 运行安装脚本

- [ ] `.\setup-windows.ps1 -UseWinget`
- [ ] 确认输出末尾 `冒烟测试 OK`

### 3. 填写 `.env`

从 `.env.example` 复制（安装脚本已自动复制则跳过）。`.env` 只填密钥和账号，其余默认值在 `config/defaults.env`，随 `git pull` 更新：

- [ ] `CURSOR_API_KEY`
- [ ] `CURSOR_SANDBOX_REPO_URL`（Cloud Agent 沙箱仓库）
- [ ] `KIRO_API_KEY`
- [ ] `VOLCENGINE_TTS_API_KEY`
- [ ] `DASHSCOPE_API_KEY`、`EXA_API_KEY`
- [ ] `SAU_BIN`
- [ ] `WECHAT_APP_ID` / `WECHAT_APP_SECRET`（若开公众号）

**发布开关**默认只开抖音。要开其他平台，在 `.env` 里加对应行覆盖默认值：

```ini
# 视频平台
AIVIDEO_PUBLISH_BILIBILI=1
AIVIDEO_PUBLISH_DOUYIN=1
AIVIDEO_PUBLISH_XHS=1
AIVIDEO_PUBLISH_SHIPINHAO=1

# 论坛图文
AIVIDEO_PUBLISH_EASTMONEY=1
AIVIDEO_PUBLISH_XUEQIU=1
AIVIDEO_PUBLISH_ZHIHU=1
ZHIHU_AUTO_PUBLISH=1

# 公众号（默认仅存草稿，需手动点发表）
AIVIDEO_PUBLISH_WECHAT=1
WECHAT_DRAFT_ONLY=1
```

- [ ] 根据实际上线渠道调整开关（未开的渠道不会发布）
- [ ] 确认 `LLM_BROWSER_MODEL`（抖音/小红书/视频号 LLM 填表）
- [ ] 确认 `AIVIDEO_MAX_VIDEOS_PER_RUN`（工作日默认 1 条）和 `AIVIDEO_WEEKEND_MAX_VIDEOS`（周末默认 1 条）

### 4. 登录各平台 Cookie（RDP 桌面内执行）

> 计划任务在 Session 0 无桌面时，**浏览器扫码登录必须在交互式 RDP 中完成一次**。Cookie/Profile 持久化后可 headless 发布。

| 平台 | 命令 | 说明 |
|------|------|------|
| B站 | `.\scripts\login-cn.ps1 bilibili` | biliup 扫码 |
| 抖音 | `.\scripts\login-cn.ps1 douyin` | Chrome 扫码 |
| 小红书 | `.\scripts\login-cn.ps1 xiaohongshu` | Chrome 扫码 |
| 视频号 | `.\scripts\login-cn.ps1 shipinhao` | 微信扫码 |
| 东方财富 | `.\scripts\login-cn.ps1 eastmoney` | 创作平台登录 |
| 雪球 | `.\scripts\login-cn.ps1 xueqiu` | 登录态 |
| 知乎 | `.\scripts\login-cn.ps1 zhihu` | 若 `AIVIDEO_PUBLISH_ZHIHU=1` |

校验（不打开浏览器）：

```powershell
.\scripts\login-cn.ps1 douyin --check
.\scripts\login-cn.ps1 xiaohongshu --check
.\scripts\login-cn.ps1 shipinhao --check
```

- [ ] 所有已开启渠道的 `--check` 均通过
- [ ] Cookie 位于 `vendor\social-auto-upload\cookies\`
- [ ] LLM 平台 Profile 位于 `vendor\social-auto-upload\cookies\browser_profiles\`

### 5. 试跑流水线

```powershell
# 只跑 1 条，验证制作+发布全链路
.\make-and-publish.ps1 1

# 只制作不发布
.\make-and-publish.ps1 1 --no-publish
```

- [ ] 生图、TTS、ffmpeg 合成成功 → `output\zh\*.mp4`
- [ ] 各平台发布日志 → `logs\zh\last_*_publish.json`
- [ ] 归档 → `archive\published\YYYYMMDD\zh\`

### 6. 注册每日计划任务

```powershell
# 每天 08:00 跑默认条数（工作日 4 槽 / 周末 3）
.\register-daily-publish.ps1 -At 08:00

# 或固定 3 条
.\register-daily-publish.ps1 -At 07:30 -Count 3

# 只检查是否已注册（不需要管理员）
.\register-daily-publish.ps1 -Check
```

- [ ] 任务名 `AIVideoMakeAndPublish` 已创建
- [ ] 手动触发一次：`Start-ScheduledTask -TaskName AIVideoMakeAndPublish`
- [ ] 确认任务以**同一用户**运行（该用户已 RDP 登录过并完成 cookie）

### 7. 运维

- [ ] 日志目录 `logs\zh\` 定期备份
- [ ] Cookie 过期时 RDP 重登：`.\scripts\login-cn.ps1 <platform> --force`
- [ ] 代码更新后：`git pull` → `.\setup-windows.ps1 -SkipChromium`（仅更新依赖）
- [ ] 磁盘空间：`archive\published\` 与 `output\zh\` 监控

---

## 四、make-and-publish 渠道对照

| 渠道 | .env 开关 | 登录方式 | 发布方式 |
|------|-----------|----------|----------|
| B站视频 | `AIVIDEO_PUBLISH_BILIBILI=1` | biliup 扫码 | API 自动 |
| 抖音 | `AIVIDEO_PUBLISH_DOUYIN=1` | Chrome Profile | LLM 浏览器 |
| 小红书 | `AIVIDEO_PUBLISH_XHS=1` | Chrome Profile | LLM 浏览器 |
| 视频号 | `AIVIDEO_PUBLISH_SHIPINHAO=1` | Chrome Profile | LLM 浏览器 |
| 东方财富 | `AIVIDEO_PUBLISH_EASTMONEY=1` | Playwright 登录 | 图文自动 |
| 雪球 | `AIVIDEO_PUBLISH_XUEQIU=1` | Playwright 登录 | 图文自动 |
| 知乎专栏 | `AIVIDEO_PUBLISH_ZHIHU=1` + `ZHIHU_AUTO_PUBLISH=1` | Playwright 登录 | 自动点发布 |
| 微信公众号 | `AIVIDEO_PUBLISH_WECHAT=1` | API（AppId/Secret） | 默认草稿箱 |

**不上传自定义封面**（各平台用视频首帧）。

---

## 五、常见问题

**Q: B站发布报「未找到 sau 命令」？**  
A: Windows 上 sau 位于 `vendor\social-auto-upload\.venv\Scripts\sau.exe`。拉最新代码后重试；或在 `.env` 设：

```ini
SAU_BIN=C:/Users/Administrator/AIVideo/vendor/social-auto-upload/.venv/Scripts/sau.exe
```

**Q: PowerShell 里 `&&` 报错？**  
A: Windows PowerShell 5.1 不支持 `&&`，请分两行或用分号：

```powershell
git fetch origin; git reset --hard origin/main
```

**Q: `login-cn.ps1` 不认识 `--force`？**  
A: 已兼容 `--force` / `--check`；也可写 PowerShell 原生形式 `-Force` / `-Check`。

**Q: greenlet / patchright `DLL load failed`？**  
A: Windows Server 精简镜像常缺 **VC++ 2015–2022 运行库**。依次尝试：

```powershell
winget install --id Microsoft.VCRedist.2015+.x64 -e --accept-source-agreements --accept-package-agreements
.\scripts\repair-sau-venv.ps1
# 仍失败则重建 SAU venv
.\scripts\repair-sau-venv.ps1 -RecreateVenv
```

**Q: patchright install chromium 404 或极慢？**  
A: 可跳过。安装 **Google Chrome** 并设 `LOCAL_CHROME_PATH` 即可；登录/发布走 `channel=chrome`，不依赖 patchright 下载的 Chromium。冒烟测试通过即可继续部署。

**Q: 计划任务跑了但浏览器发布失败？**  
A: 确认 cookie/profile 存在；LLM 发布需 headless Chromium，首次必须在 RDP 桌面完成登录。

**Q: ffmpeg 找不到？**  
A: `winget install Gyan.FFmpeg`，重开 PowerShell，或把 `ffmpeg.exe` 目录加入系统 PATH。

**Q: Python 3.13 报错？**  
A: SAU 仅支持 3.10–3.12，用 `py -3.12` 或安装 3.12 后重跑 `setup-windows.ps1`。

**Q: 和 macOS 脚本区别？**  
A: Windows 用 `make-and-publish.ps1` / `setup-windows.ps1`；`publish_pipeline` 在 Windows 下自动直调 Python，无需 Git Bash。

---

## 六、快速命令索引

```powershell
.\setup-windows.ps1 -UseWinget          # 安装依赖
.\scripts\repair-sau-venv.ps1         # 修复 greenlet DLL 失败
.\make-and-publish.ps1                  # 默认条数全流水线
.\make-and-publish.ps1 1 --no-publish   # 试制不发布
.\scripts\login-cn.ps1 douyin --check   # 校验登录
.\register-daily-publish.ps1 -At 08:00
```

## 接口配置和自检

在项目根目录运行以下 PowerShell 命令。Kiro CLI 如果尚未安装，会下载并校验官方安装包，在本项目的 `vendor/kiro` 解包。第二步在隐藏输入提示中粘贴 Kiro 密钥，更新本机 `.env` 并移除旧服务配置。

```powershell
.\.venv\Scripts\python.exe scripts/install-kiro.py
.\.venv\Scripts\python.exe scripts/configure-kiro.py
.\.venv\Scripts\python.exe scripts/check-kiro.py
```

自检会消耗接口额度，验证中文 JSON、合成图片识别和一张真实配图。可选 `--text`、`--vision`、`--image`，不会发布。用 `--draft` 可单独测试虚构素材写稿和解析。文本和截图识别使用 Kiro CLI 的 ACP，禁用工具，每次在独立临时目录运行。ACP 的长度由提示词约束，不能直接设置采样温度。

日更文案、分镜和截图识别优先选择 Kiro 会话中可用的 `claude-opus-5.6`。若目录未列出它，或服务明确拒绝使用该模型，按 `KIRO_MODEL_FALLBACKS` 使用 `grok-4.7`。自检和用量日志输出实际完成请求的模型。每天新进程重新检查可用性。网络故障、鉴权或额度错误不会触发模型切换。

在实际部署环境中用 `--cursor-opus` 测试 Cursor Opus 5.6 的中文与识图，用 `--opus-image` 单独验证它调用生图工具的能力。用 `--kiro-opus`、`--cursor-sonnet`、`--kiro-sonnet` 检查对应模型。以上指定型号的测试均关闭回退，只使用合成样例。

配图优先用 `CURSOR_API_KEY` 创建无仓库的 Grok 云端任务并下载内置生图工具的产物。服务故障时用 `DASHSCOPE_API_KEY` 调用北京地域的万相 2.7，审核拒绝时不切换服务。可设置 `IMAGE_PROVIDER=wan` 直接用万相。
