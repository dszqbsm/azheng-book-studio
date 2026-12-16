# 混音核验后的转录、校字与章节锚点对齐

文学人间由助手完成混音核验，其他合集由用户试听确认 → `studio.py asr` 本地 Coli 转录 → Agent 对照同版本 `script.md` 校字（不改文稿措辞） → 输出短句 `subtitles/captions.json` 与基于锚点句的真实章节时间表 → 进入分镜。

按 [制作手册](../production/GUIDE.md) 运行 `caption-align`、复核起读词元、`caption-register`、`caption-audit`。Agent 先排查过长、闪现、过快与可能折行的卡片，确有语义和词元依据时用 `caption-apply` 采用选定的拆分。导出新版本后重查相关分镜和开场切点。

## 校字与证据保留

- 原始 ASR JSON 不可覆盖；记录最终音频哈希与 `script.md` 哈希，防止对错版本。
- 同音字、人名、古文、数字和标点差异按 `script.md` 修正；字数变化时不把旧 token 时间逐字硬套给新文字，仅在可靠词元边界建 cue，绝不按字数平均分配伪精确时间。
- 发现整句缺失或长段错位时，核查音频本身，必要时按配音指南局部修补。

## 通过 anchor_sentence 生成真实章节时间轴（v2.0 新增）

因配音默认不再口播「第 X 章」标题，章节起始时间通过以下规则从真实词元时间轴精确获取：
1. 读取项目 `creative_pack.json` 的 `chapters` 列表（每项包含上游锁定的 `display_title` 与 `anchor_sentence`）。
2. 将人工核对过的词元另存为本期 `subtitles/reviewed_tokens.json`。保留原始 Coli 输出。证据 JSON 的顶层字段是 `audio_sha256`、`script_sha256` 和 `tokens`。每个词元形如 `{"text":"回过头","time":82.64}`，时间用最终混音上的真实起读秒数。多个字共享同一词元时使用该词元的起读时间。
3. 执行 `PY scripts/studio.py chapter-timeline PROJECT --input PROJECT/subtitles/reviewed_tokens.json`。命令唯一匹配每章锚点。开场固定 `00:00`，其余章节取锚点首字所在词元的时间。遇到缺失、重复或顺序冲突，先复核词元证据，必要时由上游确认更明确的锚点。
4. 剪映动态章节条和发布包共同读取 `subtitles/chapter_timeline.json`，原样使用上游核定的显示章名。命令记录文稿、交接包、最终音频和词元证据的哈希，保留小数秒。发布 Markdown 由同一时间表渲染。修订后重新生成受影响的时间表和下游文件。

## 字幕分句与引用排版

使用 `scripts/subtitles.py` 的 `caption_boundaries` 选择切点。普通正文在句末、中英文逗号、分号和冒号、中文顿号和破折号处分卡，每卡显示一个短句。单卡引用保留成对引号，跨卡引用仅在显示层去掉外引号。中英文冒号「：」「:」、顿号「、」和破折号「——」均为必切点（连续破折号合为一个切点），卡尾停顿标点在显示层省略，保留完整文字覆盖。
