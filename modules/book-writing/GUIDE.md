# 讲书写作

## 第一步是交付 Gemini 写作提示词

选定书目或选篇后，按 [Gemini 文稿生成模板（DNA 1.0）](../../references/gemini-writing-prompt-v1.md) 填好本期内容，交付一份可直接复制给 Gemini 的完整提示词。先定一个观众关心、原著足以回答的问题，再写清本期的开头、主要素材、情绪变化和结尾方向。收到稿件后接着审稿和定稿。已有文稿的期次从审稿或用户指定的阶段接续。

用户先把模板列出的三份写作资料分别上传到 Gemini，再粘贴提示词。每期提示词原样保留模板开头的阅读要求与三行文件名。

## 审稿

先读开头几句话，确认已经进入具体场景或矛盾。再沿正文核对各章怎样用人物行动、选择、原著观点或例证推进本期问题，结尾能否给听众一个清楚的回答。核对引文、事实、叙事和 [V2 十维量表](../../references/script-quality-rubric-v2.md)。缺章或未满预算的样稿标明实际范围。

## Codex 逐章写作

用户指定由 Codex 写稿时，按 [叙事结构](../../references/narrative-structures-v2.md) 和 [计划格式](../../references/writing-workflow-v1.md) 准备 3 至 5 个选题、章节卡和来源表。运行 `writing.py prepare`，写入 `chapters/编号.md`，再运行 `review` 生成纯口播 `script.md` 和报告。重写单章后重新统稿。脚本检查结构、显式衔接、重复段落和预算。
