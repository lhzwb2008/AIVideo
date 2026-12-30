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

## 动画稳定性复查

`motion.py` 在原配音时间轴上把每个物件的关键帧转成可随机读取的运动轨迹。悬浮、平移和摆动按镜内秒数计时。过密的关键帧借用附近的停留时间，连续同向的段落共享速度，停顿与换向时速度归零。旧稿的 `shake` 变成一次柔和强调。模型可选择 `hold`，只走给出的轨迹。封面和口播起点保持不变。

在工程根目录运行 `.venv/Scripts/python.exe scripts/kinetic/stability.py`，用最近一份已有的分镜、封面和音轨重渲染到 `logs/zh/kinetic-proof/stability/`。不会调用模型、修改原片、登记视频或发布。也可在命令后指定某一期的 `kinetic/board.json`。加 `--seconds 12` 只检查前 12 秒，加 `--show` 看分镜缩图。

如果还有原 MP4，程序会对比新旧视频。它逐帧解码，避开封面及切镜，统计插画区域连续三帧中间变化大、前后又很像的位置。正常动作也可能命中，缓慢抖动也可能漏检。根据报告，在同一命令后加 `--watch 6.5` 从第 6.5 秒并排循环播放 3 秒的静音片段，下方显示两排连续六帧，窗口自动关闭。这个参数只查看已有的对照片。
