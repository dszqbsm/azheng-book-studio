# azheng-book-studio

选定书目或选篇后，按 [Gemini 文稿生成模板（DNA 1.0）](references/gemini-writing-prompt-v1.md) 交付带口播风格卡、逐章预算和情绪提示的首轮提示词。用户粘贴到 Gemini，长稿在同一对话中用续写口令接力。可对照 [《活着》三轮示例](examples/gemini-writing-huozhe.md)。发布封面使用 [《淮阴侯列传》系列封面规范](references/cover-style-v3.md)。研究证据见 [68 条视频研究](references/competitor-research-68/README.md)。

## 发布前一次性交付

准备发布时按 [发布指南](modules/publishing/GUIDE.md#按竞品研究制作发布内容) 组织整套交付。小红书和抖音沿用本期 Gemini 给出的标题，两张封面采用同一句 Gemini 封面副字。交付前对照定稿和最终时长检查四平台标题与两张封面。

发布阶段统一交付：小红书≤20字、抖音≤30字、视频号≤16字、快手不限字数的四平台标题，简介、推荐标签、≤12字章名及真实时间、合集建议，以及系列听书风格的两张封面（3:4为1080×1440，4:3为1440×1080）。不默认生成其他比例，不自动发布。完整规范见 modules/publishing/GUIDE.md，封面规范见 references/cover-style-v3.md。

Agent准备完整发布内容与成图后，用已配置Python执行 `PY /技能绝对路径/scripts/publishing.py /项目绝对路径/publishing/package_v01.json --package --output /项目绝对路径/publishing/发布包_v01.md`。校验通过后一次性提供发布包与两张封面。脚本负责校验和组装，不代写文案、不调用生图服务；输入及模板字段见发布指南。
独立源码，不依赖已安装 Story Studio。明确指定读取本目录 SKILL.md 即可在当前聊天使用；本次未安装到全局技能目录，因此不保证自动发现。

新稿首句默认用分钟报题。整本用「N分钟听完《书名》」，合集选篇用「N分钟听完《合集书名》——《篇名》」。送配前填入分钟档位，配音后按实际时长核对。 [报题与配音流程](modules/voice/GUIDE.md#送配稿和合成)

执行：使用现有媒体Python运行 `scripts/studio.py --help`。init PROJECT --title 增广贤文；script PROJECT --input script.md；doctor PROJECT；其余见SKILL.md。PROJECT使用独立创作目录，不能放在技能源码中。

核心仅 Python 标准库。媒体需要 FFmpeg/ffprobe，图片需要 Pillow，草稿需要 pyJianYingDraft==0.3.1 和 MediaInfo，配音需要 websockets，ASR 需要 Coli 和 sensevoice 模型。利用已有环境，通过 PATH 提供工具。配音默认使用悠悠君子 3.0、1.12 倍语速、讲述指令和少量情感标签，全稿在同一个豆包 WebSocket 会话里连读。使用 `voice PROJECT --input 完整送配稿 --paid-authorized`。优先读取 AZHENG_DOUBAO_API_KEY，在历史人物视频工作区也可复用 Story Studio 已保存的本地凭据。见 [配音指南](modules/voice/GUIDE.md)。
测试：`PY -m unittest discover -s tests -v`（在本目录执行）。测试产物置系统临时目录，明确为模拟。
当前限制包括自动精确音文对齐、SRT、配置全量贯通和智能场景分类。详见交付报告。

报题和每章标题及结语标题读完后，在单声道旁白母带中各留 0.500 秒静音。交付配音前，用 `mix-voice` 将居中旁白 +3 dB 和立体声《养心安神曲（古琴）》−32 dB 混成一条完整 WAV。剪映草稿直接使用同一份立体声混音。 [配音和混音流程](modules/voice/GUIDE.md#剪映混音)

## 生图

开始实际生图前选择 Codex 内置生图或 DevPoolAi · gpt-image-2.6。选择后可接续已有队列，按镜生成并登记。DevPoolAi 调用支持上传角色参考图。只生成分镜或提示词时直接运行队列流程。[生图指南](modules/image-generation/GUIDE.md)


## Codex 逐章写作

现有写作计划及 A–H 编码继续适用。运行 `scripts/writing.py prepare PROJECT` 生成校验后的方案、大纲与写作任务，逐章写稿后运行 `review PROJECT` 统稿。数据格式见 [写作工作流](references/writing-workflow-v1.md)，示例见 `examples/caigentan-v1` 的前两章。人工审稿按本期写作要求检查开头、正文递进和结尾回应，再核对语义、事实与 V2 十维评分。
