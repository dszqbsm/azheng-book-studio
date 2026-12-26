# azheng-book-studio（v2.3）

[制作手册与 JSON 示例](modules/production/GUIDE.md) · [执行入口](SKILL.md) · [运镜、片框和审读配置](configs/direction.json)

## 抖音数据采集与作品归档

说“使用项目数据采集流程，采集《甲》《乙》并打包”即可调用[采集手册](modules/data-collection/GUIDE.md)。Agent 在已登录的浏览器取得三页详情和四类原表，按作品 ID 匹配本地档案，再通过 [collect-data](references/douyin-collection.md) 核验、增量留档，交付完整包、AI 分析资料包和合并 JSON。采集与诊断分开，可单独指定合集、区间或刷新已有作品。

## 制作与接续

新项目先完成双文件入库。已有项目先运行 `PY scripts/studio.py dashboard PROJECT` 查看当前版本、过期依赖、配图验收进度、开场终点和下一步。已有图、已确认文本和已交付草稿应保留。

「阿正读人间」本地多媒体执行工坊。当前采用**“上游文案锁版（Gemini）+ 本地只读执行（ChatGPT/Codex）”**双脑单向流水线：

- **上游负责（Gemini + 用户）：** 确认口播定稿 `script.md` 与 `creative_pack.json`，交接包含四平台文案、封面、合集、章锚点、置顶评论和竖屏的三行 `screen_copy`。[creative_pack 规范](references/creative-pack-schema-v1.md)
- **本地工坊负责**入库校验、豆包 3.0 或小米 MiMo 配音、古琴混音、Coli 转录校字、章节与字幕对齐、16:9 分镜配图、动态开场、双比例封面、剪映草稿和发布包组装。成品采用用户确认的上游原文。

## 文学人间

[两次人工检查](modules/production/GUIDE.md#文学人间)分别安排在全量配图完成和剪映草稿、发布包交付时。中间阶段自动核验，默认关闭额外预览及对照文件。[工作区规则模板](examples/literary-workspace/AGENTS.md) 可复制到文学人间工作目录，按实际安装位置调整首段的工坊路径。

## v2.3 交接与时长

- 豆包 3.0 悠悠君子 1.12 倍速按 **365 汉字/分钟** 估算，默认 25 分钟，约 9,125 个纯汉字。优先用同音色、同倍速的实测中位数。整稿付费前执行 **22–28 分钟** 预检。超出范围交上游调整，用户明确确认的特殊期次才可加 `--allow-duration-override`，仍需费用授权。[估时与样本](modules/voice/GUIDE.md)
- 上游在 `script.md` 写好结尾 15 秒口播。竖版 `screen_copy.top_line1` 的作品名固定带《》，整行含标点 ≤15 字。执行端只读。抖音复制发布包首块**抖音发布文案（极简）**，仅用悬念标题及下一行 5 个标签，简介另列。
- 旧交接包仍用 schema 1，`init` 与 `book.target_minutes` 接受 20–30 分钟的历史目标。新建动态开场和重新登记均须符合 24 秒上限，已交付的旧工程保留原版。

## 生产规则

1. **去除助眠标签、收拢核心合集：** `configs/publishing.json` 禁用 `#听书助眠`、`#睡前听书` 等低转化标签，固定校验 5 个清醒标签（必含 `#读书分享`、`#精读名著`、`#书名`）；合集收敛为 `文学人间`、`正史权谋`、`处世古籍`。
2. **取消 0 秒口播报题与默认章标题朗读：** `configs/voice.json` 默认 `"speak_chapter_headings": false`，送配脚本自动跳过 `##` 章标题行，直接从正文第 1 句进入冲突/痛点，不再在报题或章标题后硬插 0.500 秒静音。`runtime-label` 仅用于封面与标题分钟档位。
3. **前置入库及付费校验：** `check-creative` 检查标题、标签、合集、置顶评论和各章锚点，`voice` 在付费前重新检查当前文件和实际送配稿。
4. **封面统一品牌，按故事独立构图。** Codex 从定稿和交接的场景意图中提炼情绪，分别设计 3:4 和 4:3。统一朱红笔刷时长标签、毛笔书名与清晰副字。主色、景别、文字位置和书名方向随作品调整。竖版仅避让左上角标，画面可以铺满。[封面流程](modules/cover-design/GUIDE.md) · [美术规范及《雷雨》v02 样张](references/cover-style-v4.md)
5. **章节与发布总装：** `chapter-timeline` 将校正后的真实词元对齐章锚点，剪映和发布包共用这份表。发布包继承锁定的上游文字并输出置顶评论。草稿的「阿正」竖印覆盖完整视频。
6. **由 Gemini 指定开场边界。** `creative_pack.json` 的 `opening_video.end_anchor` 锁定结束句，`opening-plan` 从真实字幕定位，建议 12–20 秒，硬上限 24 秒。按需生成最多 3 组 10 秒素材。上游选 `static` 时跳过开场制作。[动态开场流程与示例](modules/opening-video/GUIDE.md)
7. **剪映默认竖屏。** `configs/defaults.json` 的 `default_layout: "vertical"` 生成 1080×1920、30 fps 草稿，动态开场后恢复原 16:9 分镜和真实时间轴。画幅上下使用对称渐变，可按作品选择五种色调，默认暖棕，章节条上沿与视频下沿各有一条 4 px 暖金线，下置 8.5 号暖白字幕。竖屏章节条最多排两行，放不下时只精简屏幕章名，发布包沿用完整章名。底部按 `book.collection` 从 `assets/badges/` 加载文学人间、正史权谋或处世古籍的透明 PNG。竖屏交接必须有三行 `screen_copy`，两行标题各至多 15 字、栏目语至多 14 字，各行非空且首尾无空白。需要 1920×1080 原生横屏时，指定 `--layout horizontal`。[剪辑指南](modules/video-editing/GUIDE.md)
8. **按故事运镜，全程固定古琴。** 定下角色造型和光色，再按事件切镜。按参考依赖连续出图，整期出齐后做一次全片近似画面对照，用户集中看图。横移和偏移推进保留可编辑的 X、Y 关键帧，纵向中心固定。草稿验收逐镜核对位置和缩放。全程使用立体声《养心安神曲（古琴）》−32 dB，保留必要的环境音效和已确认的正文动态镜头。
9. **核验随版本走。** 拆字幕只认原音词元，用户验图结果绑定整版分镜，发布包保留双封面摘要。导出成片后可查黑帧、长静止、静音和音画偏移。复盘仅记录用户提供的实测数据。

## 选择本期配音

交稿时可以直接说“这期用小米配音”或“这期用豆包配音”。新书默认豆包悠悠君子 3.0，续作沿用本期记录。小米使用 MiMo VoiceClone 和本机配置的参考人声，分段合成，输出可直接混音的 WAV。两者共用校字、古琴混音和剪映流程。[本机配置和补录说明](modules/voice/GUIDE.md)

```bash
# 按本期选择执行其中一条，只登记，不发送文稿
PY scripts/studio.py voice-backend PROJECT --backend mimo
PY scripts/studio.py voice-backend PROJECT --backend doubao
# 查询当前选择
PY scripts/studio.py voice-backend PROJECT
```

## 常用命令

使用已配置媒体 Python（`PROJECT` 须位于本仓库之外）：

```bash
PY scripts/studio.py init PROJECT --title 人世间 --minutes 25
PY scripts/studio.py script PROJECT --input /path/to/script.md
PY scripts/studio.py check-creative PROJECT --input /path/to/creative_pack.json
PY scripts/studio.py voice-plan PROJECT
# 已授权向本期选定的平台发送正文、必要的参考音频和可能产生的费用后执行
PY scripts/studio.py voice PROJECT --input /path/to/送配稿.md --paid-authorized
PY scripts/studio.py mix-voice PROJECT --input 纯旁白.wav --music "养心安神曲（古琴）_立体声.wav" --output PROJECT/audio/完整版配音.wav
PY scripts/studio.py audio PROJECT --input PROJECT/audio/完整版配音.wav
PY scripts/studio.py asr PROJECT
PY scripts/studio.py caption-align PROJECT --input PROJECT/subtitles/raw_本期_evidence.json --output 初对.json
# 核实差异和起读词元后登记
PY scripts/studio.py caption-register PROJECT --input PROJECT/subtitles/复核_v01.json
PY scripts/studio.py caption-audit PROJECT --input PROJECT/subtitles/raw_本期_evidence.json
PY scripts/studio.py chapter-timeline PROJECT --input PROJECT/subtitles/reviewed_tokens.json
PY scripts/studio.py storyboard PROJECT --input cues.json --style historical-realism
PY scripts/studio.py direction PROJECT
PY scripts/studio.py queue PROJECT
# 持续生成，按参考依赖或存盘进度批量绑定。image-bind 会刷新工作清单
PY scripts/studio.py image-bind PROJECT --input 绑定.json
# 出齐后一次比对全片。将原图目录、镜数和有疑似项时的对照页交用户
PY scripts/studio.py image-audit PROJECT
# 仅动态开场需要 opening 系列命令，素材包可随分镜交接
PY scripts/studio.py opening-plan PROJECT --input PROJECT/opening/brief.json
# 用户看图后说继续时，助手填写本次 comparison.report 的实际路径
PY scripts/studio.py image-confirm PROJECT --input PROJECT/images/comparisons/本版摘要.json
PY scripts/studio.py opening-review PROJECT --input PROJECT/opening/回传.json
# Gemini 回传并剪辑验收后登记纯画面。没有独立环境声时省略 --ambience 及其路径
PY scripts/studio.py opening-video PROJECT --input PROJECT/opening/cut.mp4 --ambience PROJECT/opening/effects.wav
PY scripts/studio.py draft PROJECT
# 需要横屏时对 draft 命令加 --layout horizontal。安装命令自带源稿和安装稿核验
PY scripts/studio.py install-draft PROJECT --output 剪映草稿库下的新目录
PY scripts/studio.py runtime-label PROJECT
# 按封面指南独立出两张图，将路径写入发布包配置。先查看缩略图及角标，再交付
PY scripts/publishing.py PROJECT/publishing/package_v01.json --cover-review --output PROJECT/cover/review_v01.png
PY scripts/studio.py publish-kit PROJECT --input PROJECT/publishing/package_v01.json --output PROJECT/publishing/发布包_v01
```

上游选择 `static` 时，用户看图确认后直接执行 `draft PROJECT`。旧包未提供 `opening_video` 时沿用项目配置和手写 `end_cue`。用户明确要求只导出静帧时可以使用 `draft PROJECT --static-opening`，保留原开场文件。命令行负责本地打包、校验和草稿总装，不直接请求 Gemini 服务。

## 测试与依赖

- 运行全部单元测试：`PY -m unittest discover -s tests -v`
- 媒体处理需要 `ffmpeg` 和 `ffprobe`，图片需要 `Pillow`，草稿需要 `pyJianYingDraft==0.3.1` 与 `MediaInfo`，转录需要 `coli`（sensevoice）。豆包配音使用 `websockets`，小米接口使用 Python 标准库。
- 上游可使用 [Gemini 双文件交接模板](references/gemini-writing-prompt-v1.md)。词元证据格式见 [对齐指南](modules/audio-alignment/GUIDE.md)。
