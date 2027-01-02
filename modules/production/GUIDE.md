# 从定稿到复盘 · 制作手册 v2.4

收到“继续”时，先读本期 STORY_PROJECT.json（如有），运行 `PY scripts/studio.py dashboard PROJECT`，再按本次授权范围处理第一项未完成的工作。已完成的旧期保留交付版，试验和重剪使用副本。只要试片、封面或单环节核验时，到指定范围为止。

`PY` 指已配置的媒体 Python，`PROJECT` 指仓库外的一期项目。以下省略命令前缀 `PY scripts/studio.py`。命令行中的文件路径从当前工作目录解析，实际运行时推荐绝对路径。报告默认输出 JSON，可用 `--output 新文件.json` 保存。安装草稿与发布打包的输出是新目录。

## 制作交付边界

适用于所有合集。只生成当前工序必需、流程规定交付或用户明确要求的文件。其余跳过，无需询问。用户说“继续”或旧期目录中有同类文件，都不扩大范围。

- 保留正式素材、工程依赖、必要的校对证据和异常记录。依各合集要求交付混音、验图素材、开场素材包、剪映草稿和发布包。正常质检直接看命令结果。
- 仅在用户明确要求时制作分镜试听台本、HTML 播放页、分镜 CSV 或 Markdown、逐镜提示词文档、额外字幕版本、对看样片及附加压缩包。不要为未要求的交付物写导出脚本、做截图或跑浏览器测试。只要求混音试听时直接交音频。
- 分镜核对通过后，已授权配图就按范围进入 `queue`，不增加台本审阅点。指定镜头完成后只交该范围的成果，简述必要的缺口，避免重复输出整张表和提示词。

## 只采集已发布作品

直接执行[抖音数据采集与作品归档](../data-collection/GUIDE.md)。采用独立命令 `collect-data DATA_ROOT --input BATCH.json --output NEW_FOLDER`。先由 Agent 在本地浏览器取数，按抖音 ID 与本地档案核对，形成两份压缩包和独立合并 JSON。独立采集不启动制作、复盘或发布。与下方 performance 的复盘表分开，2 秒跳出和 5 秒完播不能换算成 3 秒留存。

## 文学人间

交接包的 `book.collection` 为「文学人间」时以下规则优先于各模块的通用示例。其他合集不变。

1. 从双文件入库自动做到全部分镜图。原稿只读，使用现有配音与音效配置，沿用有效授权。助手核验混音后直接转录，完成字幕、章节、分镜、配图。新项目默认登记 `image-backend PROJECT --backend codex`。按第 4 节连续生图，出齐后集中比对全片近似图片。额度中断时保留进度。
2. **第一次检查**。全镜完成 `image-audit PROJECT` 后一次给采用图目录、镜数和有疑似项时的近似画面对照页。新项目将采用图按镜号存放，未采用的候选图单独留档。需要 Gemini 回传时同次给素材包，未变化的包和回传片复用。等待用户看图。反馈只改涉及的镜头，复查后只报镜号。用户说继续或回传视频即可推进，不重复要求确认。收到确认时执行第 4 节的 `image-confirm` 登记整版摘要。缺片只说明缺哪组，不要求额外审片。
3. 原混音和切点直接对照源素材、字幕与时间线检查。两张正式封面直接核原图与缩小显示。完成草稿核验、安装复核和发布包。在本期记录保存 `draft`（项目内 draft_content.json 相对路径）和 `installed_draft`（安装目录）。**第二次检查**只交草稿名称和位置、发布包。用户在剪映检查、导出和发布。
4. 默认跳过试听片段、横竖版预览、抽帧展示、全量拼图、额外对照网页、封面对照图、分镜 CSV、逐镜提示词文档和发布包 Markdown。单项质检正常时用命令返回值，省去示例中的报告 `--output`。保留必要输入、对齐证据、验图记录、工程依赖及异常信息。旧版本留档，未核听不标记为已试听。
5. `studio.py` 默认精简大批量输出，按需从工作文件读本批任务。调试时用 `--full`，显式指定的报告仍保留完整数据。只在必要素材、权限或无法自行处理的问题上中断。费用授权与素材回传按实际需要处理。

## 1. 入库与声音

1. 先按 [交接规范](../../references/creative-pack-schema-v1.md) 完成 `script` 和 `check-creative`。定稿、标题、章名、置顶评论、封面副字和屏幕文案保持上游原文。结尾 15 秒由上游写入正文。竖版 `screen_copy.top_line1` 作品名带《》，含标点 ≤15 字。
2. 估时前按用户选择执行 `voice-backend PROJECT --backend mimo`（小米复刻）或 `voice-backend PROJECT --backend doubao`（豆包连读）。未指定沿用本期记录，未登记默认豆包。选择并入送配授权，不增设试听检查点。再用 `voice-plan PROJECT [--input 本地语速样本.json]` 按原生横屏估时。竖屏用 `--layout vertical` 检查屏幕文案。读音清单取自 `narration_notes.pronunciation_hints`，另核对人名、地名、多音字、古字和数字。字幕落盘后再跑一次，根据 listen 区间抽听。纠音在送配副本中按已确认方式处理。付费补录需在授权内。
3. 样本文件是数组，每项含 voice_id、speed、hanzi、seconds。只选同音色同语速的实测值，按每分钟汉字数的中位数估计，无匹配值按 315 汉字/分钟。豆包常速 1.0，目标 21–24 分钟，默认 22，推荐 6,500–7,400 纯汉字。旧目标 25–28 分钟兼容并提示。整稿付费前以 20–25 分钟为限，超出时请上游调整，用户确认特例后方可加 `--allow-duration-override`。本期 `voice_history.json` 自动复用，外部样本请在估时和送配时均传 `--voice-history`。已核对的完整送配元数据可在 STORY_PROJECT.json 的 voice_metadata 指向，生成 actual_sample 后确认无补录、截短或加速再加入本地样本。封面档位始终用 `runtime-label` 实测。
4. 核对本期平台、发送范围和费用后执行[配音](../voice/GUIDE.md)。小米每段都会上传参考人声，使用前核对复刻授权。豆包原声 MP3 先解码，小米返回的合并 WAV 可直接混音。核对错读和分段接缝，必要时补录。切换平台只影响后续请求，保留旧版，换用新混音后重新转录和对齐。

### 固定配乐与局部音效

`direction PROJECT` 的 `score` 列出各合集共用的配乐设置。全程使用立体声《养心安神曲（古琴）》−32 dB，旁白居中 +3 dB。长度不足时对同曲做交叉淡化循环。保留整期首尾的短淡入淡出，章节、冲突、高潮和结尾都不换曲、不压低或撤掉底乐。

用 `mix-voice PROJECT --input 旁白.wav --music "养心安神曲（古琴）_立体声.wav" --output PROJECT/audio/混音_v02.wav` 混音。需要环境声或器物声时加 `--score PROJECT/audio/score.json`。下例使用一段雨声，制作时填入实际文件和来源记录。

```json
{"cues":[
  {"kind":"effect","file":"rain.wav","rights":"自录素材编号","start":7,"end":9,"fade":0.2,"offset":0,"gain_db":-32}
]}
```

时间单位为秒，文件相对 score.json。`offset`、淡入淡出和 −96 至 −12 dB 增益只作用于该音效。避免与开场独立声轨重复。旧表含 `music` 或 `duck` 时，混音会报出条目索引。保留旧版，在副本中仅保留 `effect`，检查其来源及听感后再混音。

对照[配音指南](../voice/GUIDE.md)核验音源、峰值及母带等长，抽听循环接点和音效前后。登记最终混音，文学人间内部核验后直接转录，其他合集等用户试听通过。

## 2. 对齐、手机阅读与章节

- `asr PROJECT` 保留原始 Coli JSON 和带音频、文稿哈希的 `raw_*_evidence.json`。对齐要求 chunks 内有等长 tokens、timestamps 数组，时间为相对秒，可用 offset 加回全片偏移。重叠分块用 central_start 至 central_end 的半开区间取舍。只有整句时间时先补取真实词元。
- `caption-align PROJECT --input 证据.json --output 初对.json` 对照送配正文输出 candidates、differences 和 unresolved。按 [分句规则](../audio-alignment/GUIDE.md) 复查差异和可疑断点，区分识别错误与实际漏读。严禁按字数插值。第 1 卡从 0 秒显示，末卡止于原配音末尾。
- `caption-register PROJECT --input PROJECT/subtitles/复核_v01.json` 只在复核完成后使用。复核表中的 evidence 相对项目根，asr_sha256 从初对结果取得。fixes 的键是从 1 起的字幕序号，chunk 和 token_index 从 0 起。命令从真实词元重新取时，缺少切点时停止。首次落盘与后续调整均使用版本化 SRT，旧 captions.json 进入 .history。

```json
{"evidence":"subtitles/raw_本期_evidence.json","asr_sha256":"初对报告中的摘要","reviewed":true,
 "fixes":{"12":{"chunk":0,"token_index":73,"reason":"已听辨同音人名，按定稿显示"}}}
```

- `caption-audit PROJECT --input 证据.json --output 手机审读.json` 标记超过 20 字、短于 0.6 秒、高于每秒 7.5 字或预计占屏宽超过 72% 的卡片。宽度按 1080 像素竖屏估算，最终以实际字号和手机预览为准。无输入时只检查阅读风险。保护人名、数字和成对引用，候选拆分需同时满足语义和词元证据。仅有闪现或语速快时先核听，禁止随意拉长或合并必切卡。
- 逐条选定建议后才运行 `caption-apply PROJECT --input 已选.json`。已选表形如 `{"evidence":"subtitles/raw_本期_evidence.json","cues_sha256":"审读报告中的值","evidence_sha256":"审读报告中的值","accept":[12]}`。程序复算切点，拒绝过期建议，保持文字及首尾时间。复跑审读，更新受影响的下游版本。
- `chapter-timeline PROJECT --input PROJECT/subtitles/reviewed_tokens.json` 使用核实过的章锚点词元。章节、剪映和发布包共用一份时间表。章节证据与逐卡复核表分开。

## 3. 先定画面，再切镜头

Agent 读全稿，为本书选一个核心情绪、一组主色、一种主光和一到两个反复出现的意象。把开场、高潮、片尾各写成一个能拍出来的动作。结合已选画风写进项目根目录的 direction.json，先运行 `direction PROJECT` 查看。以下是可选字段的示例，镜号依本期实际分镜填写。

```json
{
  "theme":"burgundy",
  "art":{"emotion":"体面下的压迫","palette":"暗红与冷青","light":"窗外阴天侧光",
         "motifs":["药碗","雨窗"],"opening":"瓷匙停在碗边","ending":"天亮后雨水流过空椅"},
  "shots":{"s0007":{"motion":"hold"},"s0008":{"focus":"left"},"s0011":{"travel":"right"}}
}
```

- 框架提供 warm 暖棕、burgundy 暗红、earth 赭土、jade 墨绿、indigo 靛蓝。默认暖棕。保留字号、金线、栏目徽章和章条布局。对照 [封面美术规范](../../references/cover-style-v4.md) 统一情绪，封面独立构图。
- 在 research/visual-bible.json 建立角色和场景记录。roles 数组每项用 id、name、appearance、reference_shot，补充年龄阶段、脸型、发型、衣饰及正侧背面辨识点。少年与成年分开建卡。用 continuity_notes 记录空间轴线、服装变化、道具左右手、天气和光源。首次出现先出参考镜，后续按镜号引用。
- 把正式 captions.json 复制为本期的分镜输入，保留两个哈希、每句原文和真实时段。**每个镜头最后一条 cue** 增加下列信息。全表出现任一 cut_after 后，按显式切点和末句分镜。没有指定切点时按旧时长规则生成草案，须再复核。

```json
{"cut_after":true,"type":"conflict","scene":"周公馆客厅","shot_size":"双人中景",
 "event":"父亲放下茶杯，儿子收回看向母亲的目光","role_ids":["Z","P"],
 "planned_reference_shots":["s0003"],"focus":"right"}
```

- `storyboard PROJECT --input PROJECT/subtitles/分镜输入.json --style 本期画风` 后再跑 `direction PROJECT`。按可见动作、反应、关系变化或物件落切点。连续四镜同景别、单镜达到 12 秒和缺少事件会提示复核。允许有意义的长镜头。已出图的项目先留好原版，换一张图用 image-bind，避免重新建表清空绑定。
- 静帧运镜根据景别、动作、时长、运动方向和前镜决定。可按镜指定 slow_push_in、slow_pull_out、quiet_push、pan_left、pan_right、focus_left、focus_right、hold、ending。明确的 motion 优先。短镜与情绪停顿宜静止，反应镜头可轻推，远景可横移。片尾回扣开场意象，尾镜默认缓退，最后最多 1.2 秒停住并轻微淡暗。极短尾镜静止，保留原旁白和章节时长。

## 4. 连续出图与集中验图

适用于全部合集。用户明确要求试片、指定镜号或数量时按该范围执行。

1. 依照[生图指南](../image-generation/GUIDE.md)登记本期后端。运行 `queue PROJECT`，读取 `images/worklist.json` 的 `jobs`。按依赖先生成参考镜，其他可生成镜头连续执行。旧字段 `pilot` 只供指定试片时选镜，默认没有 6 镜上限。保留每镜的 prompt、art、roles、references 和 reason。把人物外貌、动作和视线写进提示词。
2. 每张原图返回即按镜号和版本保存。一次可绑定多张，参考图需要解锁后续任务时及时绑定。执行 `image-bind PROJECT --input 绑定.json`，如 `{"files":{"s0001":"images/采用图/s0001_v01.png"}}`。程序检查文件、画幅、路径和重复内容，状态 `generated` 表示已生成，可作参考。直接读取自动刷新的 jobs，继续补齐缺图。省去逐批验图、缩略图、局部放大、主动重画和重复运行 queue 或 dashboard。
3. 全部出齐后运行一次 `image-audit PROJECT`。对全片所有镜号两两比较，包含跨段镜头。差值哈希和亮度相近的 `similar_image`、事件相似的 `similar_event` 一起列入对照报告，相同镜号对合并展示。助手只并排看这些候选，提示相似之处，由用户决定是否替换。无候选时不生成对照网页。相同文件、内容重复或摘要失配仍阻止通过。技术检查不会写入目视合格。
4. **一次交给用户看图。** 给出全套原图目录、镜数和存在时的 `comparison.preview` 对照页。保存对应的 `comparison.report` 路径。需要 Gemini 素材时可先执行 opening-plan，一起交接。未要求时省去逐镜台本网页和反复的浏览器回归测试，用户要求台本时正常检查一次，修正后只复测受影响功能。
5. 用户看图后确认或说继续，助手执行 `image-confirm PROJECT --input PROJECT/images/comparisons/本版摘要.json`，以本次报告的真实路径为准。无需用户操作命令或提供哈希。确认仅对该版有效。已有 STORY_PROJECT.json 时命令同步写入 `images_checked_by_user`。下一步按上游开场模式执行，草稿会检查当前素材。旧版已验收记录和原文件一致时继续有效。
6. **只重画用户点名的镜头。** 读取 worklist 中对应镜号的 sha256，用 `image-audit PROJECT --input 反馈.json` 登记反馈，例如 `{"reviews":{"s0012":{"state":"redo","sha256":"原图摘要","reason":"用户指定，调整右手"}}}`。只为这些镜头生成新文件，保留旧图。重新绑定、更新全片比对，交付改动镜号和相关候选，用户确认新版即可。不得对整批补填旧版逐镜验收表。
7. 中断时先绑定已保存的文件，使用同一反馈命令写入 `{"paused":true}`。恢复时传 `{"paused":false}`，按已刷新的 jobs 续跑。若生成成功但未绑定，先核对本期已落盘结果再继续，避免重复请求。

## 5. 开场、正文动态镜头与封面

- 前三秒让观众看见故事中的异常动作。Gemini 用 `opening_video.end_anchor` 指定结束句，按末字所在字幕落切点，建议末字在正文第 120–155 个汉字，归一化上限 180 字。默认三组 16:9 动态，推荐 24–28 秒，22–30 秒可验收。纯静帧模式跳过开场流程。动态模式按[开场指南](../opening-video/GUIDE.md) 执行 opening-plan。回传后运行 `opening-review PROJECT --input PROJECT/opening/回传.json --output 验片.json`。按组顺序填写 clips 数组，每项如 `{"group":1,"file":"raw/01.mp4","in":0.4,"out":8.8,"notes":"落杯后切反应"}`，路径相对回传表，in 和 out 可省略。
- 核对素材摘要、分辨率、音轨、可用区间和目标时长。报告中的倍速只作剪辑参考。逐组看完，检查手、表演方向、服装、切点、重复动作和原声。核对原混音直到接回静帧后的第一句，再用 opening-video 登记纯画面和可选独立环境声。
- 仅在本期需要且有可用素材时，对高潮或尾镜加动态画面。在 direction.json 添加 `"inserts":{"s0123":"opening/inserts/s0123.mp4"}`。查看 direction 报告的 insert_seconds，按剩余帧长剪成 16:9 无声 MP4。主轨原位替换，保留原图绑定，不叠加静帧运镜或第二份配音。额外生成费用另按授权处理。
- 双比例封面按 [封面指南](../cover-design/GUIDE.md) 独立出图。核对暖金色双行副字及 8%–10% 底部留白、满幅张力、文字遮挡、156 像素缩略图、角标和分钟档。保存本期提示词、版本、采用文件摘要和复核结论。

## 6. 总装、发布与复盘

横移及偏移推进的静态位置归零，起止两端同步写入 X、Y 位置和缩放。Y 固定在本版式的故事窗口中心。发现跳动时检查同类镜头，保留原来的可编辑运镜。详见[横移和偏移验收](../video-editing/GUIDE.md#横移和偏移验收)。

| 操作 | 交付前检查 |
| --- | --- |
| `draft PROJECT` | 默认原生 16:9 横屏 1920×1080。竖屏回退加 `--layout vertical`，须有完整 screen_copy。帧边界一致，动态开场后接回正确镜头。上游指定 static 自动跳过动态开场，临时纯静帧用 --static-opening。 |
| `draft-audit PROJECT [--input 草稿目录]` | 单独验稿或排错时核对素材、轨道连续性、开场回接、章条、字幕与唯一旁白。核对 `pan_focus_checked` 与 `direction` 中横移和偏移镜头的总数。 |
| `install-draft PROJECT --output 剪映草稿库下的新目录` | 一次执行源稿核验、复制、生成独立 ID、修正路径和安装复核。核对返回的 pan_focus_checked，正常交付无需另跑 draft-audit。不覆盖旧草稿、不改库索引。文件核验与剪映内可见性和实际播放分开报告。 |
| `video-qc PROJECT --input 实际导出.mp4 --output 成片核验.json` | 有实际整片导出文件时执行。全片解码，检查长度、音画起点、音轨、真峰值、黑帧、长静止和静音。对照记录抽看片头、章节切换、尾镜和可疑区间。叙事停顿须人工判断。没有成片时标注未验。 |
| `publish-kit PROJECT --input PROJECT/publishing/package_v02.json --output 新目录` | 按[发布指南](../publishing/GUIDE.md)完成封面目视检查，命令一次校验文案、章节、封面及压缩包。抖音仅复制「抖音发布文案（极简）」的单行标题与 5 个标签，首枚为 #读书。输出离线 HTML、TXT、两张原封面和同名 ZIP，其他合集另含 Markdown。校验压缩包，保留发布包来源、封面与 ZIP 摘要，不上传。 |
| `performance PROJECT [--input 一条观测.json]` | 只记录用户提供的本地观测。按平台和统计窗口（如 24h、72h、96h）分组，保留版本与时间。缺失数据留空，不补零。 |

复盘表每条记录含 platform（与交接包 titles 的平台键一致）、release、window、observed_at（ISO 日期时间）、cover、opening、topic。至少填写一项实测指标。cover_ctr、retention_3s、retention_30s、completion、save_rate 用 0 至 100 百分数，watch_seconds 用秒，views 为播放量，follower_delta 可为负。可另记评论主题。对照同一平台同一窗口的封面点击、前三秒与三十秒留存、平均观看、完播和收藏，提出下一期一个可检验的变化。单期数据只作线索。

对比 v2.4 与历史作品时，用逐小时新增量对齐发布后相同观察窗口，保留实际截止整点。采集包按抖音和抖音精选拆分，分别计算同一窗口内涨粉量 × 1000 ÷ 播放量，缺值或零播放时留空。对照动态切点前后的原始留存采样点和同类差值，注明采样秒数。曲线缺少逐秒值时不插值补数。用真实字幕确认切点，分别核查开场动作、回接静帧与发布时间，避免仅凭单期数据判断因果。

## 7. 续跑与版本判断

dashboard 的 ready 表示已登记的文件和依赖摘要一致，present 表示只发现文件，validated 表示发布包通过当前结构校验。stale 时先看 changed 列出的变化，沿上游到下游复核，保留可复用素材。paused 时优先恢复本次已确认的队列。用 `status PROJECT` 查全部摘要，用 `image-audit PROJECT` 查图像细节。面板给出的下一步是建议，不能代替试听、目视验收、费用确认或发布授权。

通用阈值、片框颜色和固定配乐设置见 [direction.json](../../configs/direction.json)。每期方案、证据、采用记录和运营指标保存在本期目录。
