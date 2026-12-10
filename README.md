# azheng-book-studio（v2.0）

「阿正读人间」本地多媒体执行工坊。当前采用**“上游文案锁版（Gemini）+ 本地只读执行（ChatGPT/Codex）”**双脑单向流水线：

- **上游负责（Gemini + 用户）：** 选书排期、原创口播定稿 `script.md`、以及统一交接合同 `creative_pack.json`（四平台标题、一句话简介、5 个清醒标签、封面副字与场景意图、≤12 字章节名及锚点句、核心合集归属、置顶导流评论）。Schema 见 [creative_pack 规范](references/creative-pack-schema-v1.md)。
- **本地工坊负责（Codex/Python）：** 前置校验、豆包 3.0 连读配音与古琴混音、本地 Coli ASR 转录与词元级短句字幕、章节锚点对齐、16:9 分镜配图、带安全区的 3:4 与 4:3 双比例封面、`1920×1080` 剪映草稿及发布包总装。**执行阶段严禁私自改写上游文案。**

## 核心改动（v2.0）

1. **去除助眠标签、收拢核心合集：** `configs/publishing.json` 禁用 `#听书助眠`、`#睡前听书` 等低转化标签，固定校验 5 个清醒标签（必含 `#读书分享`、`#精读名著`、`#书名`）；合集收敛为 `文学人间`、`正史权谋`、`处世古籍`。
2. **取消 0 秒口播报题与默认章标题朗读：** `configs/voice.json` 默认 `"speak_chapter_headings": false`，送配脚本自动跳过 `##` 章标题行，直接从正文第 1 句进入冲突/痛点，不再在报题或章标题后硬插 0.500 秒静音。`runtime-label` 仅用于封面与标题分钟档位。
3. **前置入库及付费校验：** `check-creative` 检查标题、标签、合集、置顶评论和各章锚点，`voice` 在付费前重新检查当前文件和实际送配稿。
4. **3:4 竖版封面避让左上角系统角标：** `references/cover-style-v3.md` 与 `configs/publishing.json` 将 3:4 文字区下移至 `y: 14%–54%`，避开抖音他人视角的 `置顶 / 未看 / X小时前` 标签。
5. **章节与发布总装：** `chapter-timeline` 将校正后的真实词元对齐章锚点，剪映和发布包共用这份表。发布包继承锁定的上游文字并输出置顶评论。横屏草稿的「阿正」竖印覆盖完整视频。

## 常用命令

使用已配置媒体 Python（`PROJECT` 须位于本仓库之外）：

```bash
PY scripts/studio.py init PROJECT --title 人世间 --minutes 25
PY scripts/studio.py script PROJECT --input /path/to/script.md
PY scripts/studio.py check-creative PROJECT --input /path/to/creative_pack.json
PY scripts/studio.py voice PROJECT --input /path/to/送配稿.md --paid-authorized
PY scripts/studio.py mix-voice PROJECT --input 纯旁白.wav --music 古琴.wav --output PROJECT/audio/完整版配音.wav
PY scripts/studio.py audio PROJECT --input PROJECT/audio/完整版配音.wav
PY scripts/studio.py asr PROJECT
PY scripts/studio.py chapter-timeline PROJECT --input PROJECT/subtitles/reviewed_tokens.json
PY scripts/studio.py storyboard PROJECT --input cues.json --style historical-realism
PY scripts/studio.py draft PROJECT
PY scripts/publishing.py PROJECT/publishing/package_v01.json --package --output PROJECT/publishing/发布包_v01.md
```

## 测试与依赖

- 运行全部单元测试：`PY -m unittest discover -s tests -v`
- 核心仅依赖 Python 标准库；媒体处理需 `ffmpeg`/`ffprobe`、图片需 `Pillow`、草稿需 `pyJianYingDraft==0.3.1` 与 `MediaInfo`、配音需 `websockets`、转录需 `coli`（sensevoice）。
- 上游可使用 [Gemini 双文件交接模板](references/gemini-writing-prompt-v1.md)。词元证据格式见 [对齐指南](modules/audio-alignment/GUIDE.md)。
