# azheng-book-studio（v2.1）

「阿正读人间」本地多媒体执行工坊。当前采用**“上游文案锁版（Gemini）+ 本地只读执行（ChatGPT/Codex）”**双脑单向流水线：

- **上游负责（Gemini + 用户）：** 确认口播定稿 `script.md` 与 `creative_pack.json`，交接包含四平台文案、封面、合集、章锚点、置顶评论和竖屏的三行 `screen_copy`。[creative_pack 规范](references/creative-pack-schema-v1.md)
- **本地工坊负责（Codex/Python）：** 入库校验、豆包 3.0 连读配音、古琴混音、Coli 转录校字、章节与字幕对齐、16:9 分镜配图、动态开场、双比例封面、剪映草稿和发布包组装。成品采用用户确认的上游原文。

## 生产规则

1. **去除助眠标签、收拢核心合集：** `configs/publishing.json` 禁用 `#听书助眠`、`#睡前听书` 等低转化标签，固定校验 5 个清醒标签（必含 `#读书分享`、`#精读名著`、`#书名`）；合集收敛为 `文学人间`、`正史权谋`、`处世古籍`。
2. **取消 0 秒口播报题与默认章标题朗读：** `configs/voice.json` 默认 `"speak_chapter_headings": false`，送配脚本自动跳过 `##` 章标题行，直接从正文第 1 句进入冲突/痛点，不再在报题或章标题后硬插 0.500 秒静音。`runtime-label` 仅用于封面与标题分钟档位。
3. **前置入库及付费校验：** `check-creative` 检查标题、标签、合集、置顶评论和各章锚点，`voice` 在付费前重新检查当前文件和实际送配稿。
4. **封面统一品牌，按故事独立构图。** Codex 从定稿和交接的场景意图中提炼情绪，分别设计 3:4 和 4:3。统一朱红笔刷时长标签、毛笔书名与清晰副字。主色、景别、文字位置和书名方向随作品调整。竖版仅避让左上角标，画面可以铺满。[封面流程](modules/cover-design/GUIDE.md) · [美术规范及《雷雨》v02 样张](references/cover-style-v4.md)
5. **章节与发布总装：** `chapter-timeline` 将校正后的真实词元对齐章锚点，剪映和发布包共用这份表。发布包继承锁定的上游文字并输出置顶评论。草稿的「阿正」竖印覆盖完整视频。
6. **分镜图片验收后默认制作动态开场。** Agent 根据第一场戏的语义和已校正字幕确定结束位置，通常为十几秒或二十几秒。每组按 10 秒准备 Gemini 参考图及逐秒提示词。用户生成回传，Agent 验片、剪辑并登记成片。完整动作优先放在同一组，跨片用物件或环境衔接。[动态开场流程与方案示例](modules/opening-video/GUIDE.md)
7. **剪映默认竖屏。** `configs/defaults.json` 的 `default_layout: "vertical"` 生成 1080×1920、30 fps 草稿，动态开场后恢复原 16:9 分镜和真实时间轴。画幅上下使用对称暖棕渐变，章节条上沿与视频下沿各有一条 4 px 暖金线，下置 8.5 号暖白字幕。竖屏章节条最多排两行，放不下时只精简屏幕章名，发布包沿用完整章名。底部按 `book.collection` 从 `assets/badges/` 加载文学人间、正史权谋或处世古籍的透明 PNG。竖屏交接必须有三行 `screen_copy`，两行标题各至多 15 字、栏目语至多 14 字，各行非空且首尾无空白。需要 1920×1080 原生横屏时，指定 `--layout horizontal`。[剪辑指南](modules/video-editing/GUIDE.md)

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
# 分镜回填图片后，按指南选择末句并编写逐秒方案
PY scripts/studio.py images PROJECT
PY scripts/studio.py opening-plan PROJECT --input PROJECT/opening/brief.json
# Gemini 回传并剪辑验收后登记纯画面。没有独立环境声时省略 --ambience 及其路径
PY scripts/studio.py opening-video PROJECT --input PROJECT/opening/cut.mp4 --ambience PROJECT/opening/effects.wav
PY scripts/studio.py draft PROJECT
PY scripts/studio.py draft PROJECT --layout horizontal
PY scripts/studio.py runtime-label PROJECT
# 按封面指南独立出两张图，将路径写入发布包配置。先查看缩略图及角标，再交付
PY scripts/publishing.py PROJECT/publishing/package_v01.json --cover-review --output PROJECT/cover/review_v01.png
PY scripts/publishing.py PROJECT/publishing/package_v01.json --package --output PROJECT/publishing/发布包_v01.md
```

新项目默认启用动态开场。已有项目在登记方案前保留原有静帧导出行为。用户明确要求这次只用静帧时运行 `draft PROJECT --static-opening`，不会删除已登记的开场。命令行负责本地打包、校验和草稿总装，不直接请求 Gemini 服务。

## 测试与依赖

- 运行全部单元测试：`PY -m unittest discover -s tests -v`
- 核心仅依赖 Python 标准库；媒体处理需 `ffmpeg`/`ffprobe`、图片需 `Pillow`、草稿需 `pyJianYingDraft==0.3.1` 与 `MediaInfo`、配音需 `websockets`、转录需 `coli`（sensevoice）。
- 上游可使用 [Gemini 双文件交接模板](references/gemini-writing-prompt-v1.md)。词元证据格式见 [对齐指南](modules/audio-alignment/GUIDE.md)。
