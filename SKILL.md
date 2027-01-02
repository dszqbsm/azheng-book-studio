---
name: azheng-book-studio
description: 阿正读人间多媒体执行工坊（v2.4），接收外部定稿与只读文案包，执行配音、转录、分镜配图、动态开场、封面和发布包，默认生成原生 16:9 剪映草稿，可回退竖屏，支持独立采集抖音后台数据、归档和打包。
---

# 阿正讲书工坊（v2.4 文案只读执行模式）

执行时使用 [制作手册](modules/production/GUIDE.md) 的命令和数据格式。接续旧项目先读本期记录并运行 `dashboard PROJECT`，检查变动、待审项、已确认的选择和本次范围，再从未完成处恢复。旧期交付版留档。

## 制作交付边界（所有合集）

只制作当前授权范围内的工序必需文件和明确要求的交付物。“继续”“下一步”“按流程”只推进原范围内的下一道工序。旧项目有过的附加文件不自动沿用。

分镜表用于配图。未明确要求时，禁止制作分镜试听台本、预览网页、样片、额外字幕版本或附加导出包，也不为它们写脚本、跑测试或增加审阅环节。按[制作手册](modules/production/GUIDE.md#制作交付边界)保留必要核验和规定交付。

## 独立入口 · 抖音数据采集与作品归档

收到采集后台数据、按书名或合集整理作品档案、更新快照和打包的请求，优先用[数据采集手册](modules/data-collection/GUIDE.md)与[字段和交付规范](references/douyin-collection.md)。Agent 负责操作已登录浏览器、准备清单和运行 collect-data。只读已发布内容，无需重新入库、配音、生成或发布。默认仅目标作品，用户明确要求才含账号或诊断。

## 核心铁律：上游文案只读（Read-Only Copy）

本技能已升级为**双脑单向流水线的本地执行引擎**：
- **上游创意与全部文字由外部（Gemini + 用户）定稿后一次性输入**，标准交接物为两份文件：`script.md`（纯口播定稿）与 `creative_pack.json`（四平台标题、简介、5 个清醒标签、封面副字与画面意图、≤12 字章节名及锚点句、合集归属、置顶导流评论）。Schema 见 [creative_pack 交接规范](references/creative-pack-schema-v1.md)。
- **严禁擅自改写文字**：Codex/Agent 不得私自修改 `script.md` 正文，也不得改写 `creative_pack.json` 中的标题、简介、标签、封面副字、章名或置顶评论。若前置校验发现超字数、黑名单标签、合集不合规或锚点句缺失，**立刻报错打回给用户/Gemini 修正，禁止替用户重写**。
- 上游需要提示词时使用 [Gemini 双文件交接模板](references/gemini-writing-prompt-v1.md)。按 [写作指南](modules/book-writing/GUIDE.md) 入库确认稿件。

## 文学人间的两个检查点

交接包的 `book.collection` 为「文学人间」时优先执行[精简流程](modules/production/GUIDE.md#文学人间)。用户第一次看全部分镜原图，第二次看已安装的剪映草稿和发布包。需要用户在 Gemini 生成开场时并入第一次交接。助手负责混音、字幕、封面和开场核验。各合集均采用下面的集中验图流程。缺少必要输入或费用授权才单独提出。其他合集沿用原有流程。

## 端到端标准执行流

所有命令使用本技能 `scripts/studio.py` 的绝对路径；工作目录 `PROJECT` 必须在源码目录外；使用已配置媒体 Python。

1. **初始化与文稿入库（零费用前置校验）**
   - `PY scripts/studio.py init PROJECT --title 书名 --minutes 22`
   - `PY scripts/studio.py script PROJECT --input script.md`
   - `PY scripts/studio.py check-creative PROJECT --input creative_pack.json`
   - 必须在调用付费配音前通过 `check-creative`，一次性校验四平台标题字数、5 个清醒标签（禁止 `#听书助眠` `#睡前听书` 等黑名单标签）、3 个核心合集（`文学人间` / `正史权谋` / `处世古籍`）、≤12 字章节名、置顶评论，以及每一章 `anchor_sentence` 是否按顺序真实存在于 `script.md` 中。
2. **配音与立体声混音**
   - “这期用小米配音”选 `mimo`，“这期用豆包配音”选 `doubao`。估时前用 `voice-backend PROJECT --backend mimo` 或 `--backend doubao` 记录本期选择。续作先查 `dashboard` 的 `voice_backend`，未指定且未登记默认豆包。需要核对发送范围和费用时一并说明两种选择，已明确的无需重复询问。不自动切换服务商。
   - 先运行 `voice-plan PROJECT` 核对读音与估时。豆包悠悠君子常速 1.0，优先同音色同速历史中位数，缺样本按 315 汉字/分钟。新建目标 21–24 分钟，默认 22，旧交接包 25–28 分钟仅兼容并提示。推荐 6,500–7,400 个纯汉字。付费前预估须在 20–25 分钟内，特例经确认才加 `--allow-duration-override`，仍需费用授权。计划与送配共享 `--voice-history`。结尾 15 秒口播由上游写进正文。
   - 所有题材全程固定使用《养心安神曲（古琴）》，不按章节或情绪换曲、压低或撤掉底乐。`--score` 只编排有来源记录的环境声和器物声。核对混音报告的 `music_reference_match`，如有差异先查明音源。
   - **取消 0 秒口播报题与默认章标题朗读**：口播从正文第 1 句直接进入核心动作或现实处境，不再在 00:00 念“N分钟听完《书名》”，也不再在章间强制念“第 X 章”并插 0.500 秒静音（`configs/voice.json` 默认 `"speak_chapter_headings": false`）。`studio.py runtime-label` 仅用于封面分钟档与标题核对，彻底避免跨档位补录开头。
   - 见[配音指南](modules/voice/GUIDE.md)。确认本期服务商、发送范围和费用后使用 `voice PROJECT --input 完整送配稿 --paid-authorized`。豆包 3.0 悠悠君子以 1.0 倍速连读。小米 MiMo VoiceClone 每段随文发送本机获准使用的参考人声，沿用两条讲述指令，自动调速并合成 24 kHz 单声道 WAV。核听多音字、拼接点和漏读，按需局部补录。所有下游阶段用实际混音时间。
   - 混音：`mix-voice` 将居中旁白 `+3 dB` 与立体声《养心安神曲（古琴）》`−32 dB` 渲染为等长 48 kHz 16 位双声道 WAV；登记为 `audio PROJECT --input 完整版配音.wav`。详见 [配音指南](modules/voice/GUIDE.md)。
3. **本地转录、短句字幕与章节锚点对齐**
   - 文学人间由助手核验最终混音后直接转录，其他合集等用户试听通过。随后执行 `asr` 调用本地 Coli（sensevoice）保存原始 JSON。
   - Agent 对照同版本 `script.md` 校字（不改文稿措辞），使用 `scripts/subtitles.py` 的 `caption_boundaries` 按句末、逗号、分号、冒号、顿号和破折号拆分短句，用 `caption-align` 查差异和待核听的断点，用 `caption-register` 登记复核结果。再跑 `caption-audit` 和 `voice-plan` 查手机可读性和读音位置，只用 `caption-apply` 采用已核实的建议。
   - Agent 复核真实词元并保存证据，使用 `chapter-timeline PROJECT --input PROJECT/subtitles/reviewed_tokens.json` 定位 `anchor_sentence`。剪映和发布包共用生成的 `subtitles/chapter_timeline.json`，开场固定 `00:00`，其余从各章实际起读词元取时。详见 [对齐指南](modules/audio-alignment/GUIDE.md)。
4. **分镜与配图**
   - 先确定本期画风，在 direction.json 写下色彩、光线、意象和首尾动作，在角色表记录年龄、造型与参考镜。先写每镜新增事件，再用 cut_after 标记真实切点。用 `direction PROJECT` 查景别、长镜和运镜。以动作为主，穿插反应、物件和空镜。
   - `storyboard PROJECT --input cues.json --style 画风` 按真实 cue 边界动态聚合；每镜必须带来可辨认的新画面信息，禁止跨镜复用同一成图；记录 `research/visual-bible.json`。
   - 文学人间新项目默认 Codex 内置生图，其他合集实际生图前请用户选择 `codex` 或 `devpool`（已确认或续跑时直接复用），用 `image-backend PROJECT --backend codex|devpool` 登记。分镜默认 16:9 横图。见 [生图指南](modules/image-generation/GUIDE.md)。
   - 执行 `queue PROJECT`，按人物参考依赖连续完成全部缺图。逐张保存，用 `image-bind` 批量登记，直接使用刷新的工作清单。没有默认试片停点，不逐张验图、逐批出缩略图或主动重画。用户限定范围时按指定数量执行。
   - 全片齐备后执行一次 `image-audit PROJECT`。保留跨段近似图片视觉对比，只并排复看候选对。交付原图目录、镜数和有候选时的对照页，由用户统一验图。只按反馈镜号换版。用户确认本版或说继续后，助手用 `image-confirm PROJECT --input 本版对照报告.json` 登记。未经确认不得代填检查通过。详见[制作手册](modules/production/GUIDE.md)。
5. **动态开场与双比例封面**
   - `opening_video.mode` 默认 `dynamic`，显式 `static` 跳过动态制作。按 `scene_intent` 编排，用 `opening-plan PROJECT --input PROJECT/opening/brief.json` 定位结束句末字所在字幕。建议锚点在正文第 120–155 个汉字，归一化后上限 180。三组 16:9 动态推荐 24–28 秒，22–30 秒均可验收。兼容无开场字段旧包的手写字幕序号和较短开场。[开场指南](modules/opening-video/GUIDE.md)
   - Gemini 每次按 10 秒素材规划，最多 3 组，同一人物的连续表演尽量放在一次生成中。交付给用户分组生成，回传后 Agent 用 `opening-review` 核对来源、可用区间和切点，复看前三秒和跨组表演，验片剪辑并核对原混音和静帧衔接。文学人间省去预览文件。以 `opening-video PROJECT --input 纯画面.mp4 [--ambience 独立环境声.wav]` 登记成片。待回传时可先完成封面。
   - **双比例封面**。按[封面指南](modules/cover-design/GUIDE.md)和[美术规范](references/cover-style-v4.md)，由 Codex 承担美术指导和出图。原样使用 `creative_pack.json` 的 `cover` 书名与副字，落实 `scene_intent`，按 `studio.py runtime-label PROJECT` 取分钟档。统一朱红笔刷时长标签、毛笔书名、暖金色中粗宋体或楷体双行副字，第二行下缘距底 8%–10%。3:4 与 4:3 独立设计，景别、色彩、光影与文字位置依故事决定。竖版左上 42% × 14% 避让角标，场景可铺满。文学人间以《雷雨》v02 为品质参照。原尺寸和 156 px 缩略图复核后入包。
6. **剪映草稿与发布包总装**
   - `draft PROJECT` 默认生成 1920×1080、30 fps 原生 16:9 草稿。开场后按原时间轴接回静帧。保留推拉、横移、偏向主体或静止等选择。临时跳过动态开场加 `--static-opening`。横屏不渲染顶部大字，`screen_copy` 可省略，提供时照常校验。回退 9:16 时给 `draft` 和 `voice-plan` 加 `--layout vertical`。竖屏的两行标题和栏目语均必填，各限 15、15、14 字，须单行且首尾无空白。[剪辑指南](modules/video-editing/GUIDE.md)
   - 竖屏章节条按各章实际宽度排一至两行。需要第三行时优先省去「结语：」等前缀。仍然放不下时，Agent 在本期 `book.json` 的 `vertical_chapter_labels` 中补充短名并重新导出，核验最窄章和末章。保留原章名、时间轴和发布文案。
   - 保留横移和偏移推进的原生运镜。静态位置归零，起点和终点同步写 X、Y，固定画面纵向中心。发现抖动时检查相邻帧和坐标，修复后保留原方向、幅度和时长。
   - 用 `install-draft PROJECT --output 草稿库下的新目录` 一次完成源稿核验、安装与复核，核对返回的 `pan_focus_checked` 与运镜方案。仅单独验稿或排错时另跑 `draft-audit`。不覆盖旧版，文件校验与剪映内预览分开说明。
   - 准备发布包 `PROJECT/publishing/package_v01.json`，用 `"creative_pack": "creative_pack.json"` 继承只读文案。文学人间直接核对两张封面，其他合集用 `publishing.py --cover-review` 核对后再组装。
     `PY /技能绝对路径/scripts/studio.py publish-kit PROJECT --input PROJECT/publishing/package_v01.json --output PROJECT/publishing/发布包_v01`
   - 抖音首块只复制一行，依次为 `titles.douyin` 和 5 个标签，半角空格分隔。首枚 `#读书`，必含 `#精读名著`。仅发布输出将旧首签 `#读书分享` 转为 `#读书`，保留源包。简介、章节、置顶评论和合集单列。不自动上传或发布。见[发布指南](modules/publishing/GUIDE.md)。

7. **成片与复盘**
   - 有实际整片导出文件时运行 `video-qc PROJECT --input 成片.mp4`，复看提示区间和章节切点。仅有草稿时注明未做成片核验。
   - 文学人间交付含离线 HTML、TXT、两张封面的 ZIP，其他合集另含 Markdown。用户提供真实数据时用 `performance` 按平台和统计周期复盘，包括 72h、96h。采集包可分别查看抖音与抖音精选的播放、涨粉和千播涨粉。选一个变量供下一期验证。

## 核心命令速查

`PY scripts/studio.py COMMAND PROJECT [OPTIONS]`
- `init --title 书名 --minutes 22`：创建独立一期项目。
- `script --input script.md`：检查字数、重复句并登记定稿。
- `check-creative --input creative_pack.json`：校验上游交接包（标题、5 清醒标签、合集、章名、置顶评论及锚点句存在性）并落盘同步 `book.json`。
- `voice-backend PROJECT [--backend mimo|doubao]` 查询或记录本期配音平台。
- `voice PROJECT --input 完整送配稿 --paid-authorized` 按本期选择合成，默认剥离章标题。
- `mix-voice --input 纯旁白.wav --music "养心安神曲（古琴）_立体声.wav" --output PROJECT/audio/完整版配音.wav` 渲染双声道完整混音。
- `audio --input 完整版配音.wav`：完整解码校验并登记最终音频。
- `chapter-timeline --input reviewed_tokens.json` 依据复核词元生成剪映与发布共用的章节表。
- `runtime-label [--seconds 秒数]`：按实测时长计算封面与标题分钟档位。
- `opening-plan --input 方案.json` 校验语义切点对应的字幕，生成 Gemini 分组素材包。
- `opening-video --input 纯画面.mp4 [--ambience 环境声.wav]` 验证并登记剪辑完成的动态开场。
- `asr` / `storyboard` / `queue` / `image-backend` / `images` / `draft` / `status` / `doctor`：下游执行与校验。

## 字幕切分硬规则

中英文冒号「：」「:」、顿号「、」和破折号「——」均为短句字幕必切点（引用内部同样适用），连续破折号合为一个切点；单卡引用保留成对引号，跨卡引用仅在显示层去掉外引号；卡尾停顿标点在显示层省略，保留完整文字覆盖。
