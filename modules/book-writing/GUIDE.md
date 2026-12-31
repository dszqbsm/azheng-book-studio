# 讲书文稿与上游交接

## 默认模式（v2.4）：接收外部定稿与交接包

当前流程中，**选书、原创口播定稿与全部文字包装（标题、简介、标签、封面副字、章名、置顶评论）统一在外部由 Gemini 与用户定稿**，一次性交付两份文件进入本项目：
1. `script.md`：纯口播定稿（首句直接进入反常动作或现实痛点，不写“N分钟听完《书名》”口播报幕；不插二次频道报幕；保留 `##` 分章标记供结构参考，配音默认不朗读）。
2. `creative_pack.json` 是按 [交接规范](../../references/creative-pack-schema-v1.md) 填写的只读文案包。默认 16:9 原生横屏，常速 1.0，建议 6,500–7,400 个纯汉字。显式回退 9:16 时必须提供 `screen_copy`，两行标题各不超过 15 字，栏目语不超过 14 字，每项均为去除首尾空白后的非空单行原文。

入库步骤：
1. `PY scripts/studio.py script PROJECT --input script.md`
2. `PY scripts/studio.py check-creative PROJECT --input creative_pack.json`

若校验失败（如标题超字数、误带 `#听书助眠` 等黑名单标签、章名超 12 字或 `anchor_sentence` 与 `script.md` 不匹配），**直接向用户报告具体错误条目，由上游修正后重新入库，严禁执行端私自代改文案**。

## 上游提示词

需要上游提示词时使用 [Gemini 双文件交接模板](../../references/gemini-writing-prompt-v1.md)。长稿可以分轮，待用户确认全稿后再填写整期的 `creative_pack.json`。如果用户显式要求 Codex 辅助写稿，可参考 [逐章写作计划](../../references/writing-workflow-v1.md)，成品仍按新版双文件交接。
