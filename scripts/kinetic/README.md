# AI财知道的手账动画

日更仍由 Windows 任务 `AIVideoMakeAndPublish` 进入 `src/explainer_compose.py`。保持 `AIVIDEO_VISUAL_MODE=explainer` 和 `AIVIDEO_KINETIC=1`。临时切回旧的整片 HTML 可设 `AIVIDEO_KINETIC=0`。缺少封面、模型失败或编码不完整会报错，避免把错误版本交给发布程序。

## 从稿件到成片

- 原有版式导演、豆包配音及开场引子的口播时序保留。第一页和图文定格仍用原手写模板。封面取自本稿的 `cover.png`，完整显示至少 3 秒。若切入点离下一镜不足 0.7 秒，封面直接保持至换镜。音轨不延长。发布仍沿用平台自动选帧。
- `ingest.py` 只读时间轴 JSON。Kiro Kimi K3 先规划整片，再为各镜编排位置、动作、图层、转场和强调词。只有 Grok 4.7 备用。字幕时间以原配音的分句估时为准。
- `director.py` 校验财务数字及单位、文字出处和关键帧范围。图形仅供解释，不能代替原始数据或事实核查。模型只给结构化数据，具体绘制由本地 `market.js`、`market_art.js` 执行。成片沿用米黄纸、四种荧光笔、栏目徽标和免责声明，规格为 1080×1920、30 fps。
- 每稿的 `logs/zh/compose/<稿名>/kinetic/` 保留分镜、模型缓存和动作音效时间。静态封面期间不添加动作拟音。检查图位于同级 `explainer/explainer_voice.jpg`。正式成片清单标注 `renderer=kinetic`。

## 验证和复看

从项目根目录执行。下列命令不会触发发布。

- `.venv/Scripts/python.exe -m unittest discover -s scripts/kinetic` 跑离线测试。
- `.venv/Scripts/python.exe scripts/kinetic/proof.py` 用固定样例和静音渲染 8 秒，解码第 0、45、89、120、180 帧并检查封面和正文切换。加 `--kiro` 使用真实分镜模型。样片仅存于 `logs/zh/kinetic-proof/`。
- `.venv/Scripts/python.exe scripts/check-kiro.py --render` 在独立临时目录用真实 Kiro、配音及日更合成流程验证一条短稿，结束时清理样片。
- `.venv/Scripts/python.exe scripts/kinetic/run.py --preview` 使用最近一期已合成的 explainer 素材做对照。可加 `--out` 指定独立目录。去掉 `--preview` 生成完整对照视频，`--offline` 仅使用相同输入对应的已有模型缓存。
- `.venv/Scripts/python.exe scripts/kinetic/status.py` 查看最新生产日志和对应的投稿记录。
