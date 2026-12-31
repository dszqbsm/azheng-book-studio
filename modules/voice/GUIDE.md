# 讲书配音 · 豆包与小米

## 选择平台

用户交稿时说“这期用小米”或“这期用豆包”即可。按用户选择执行对应的一条命令。需要确认本期发送范围和费用时，把平台选择合并进去。已有明确选择与有效授权时直接沿用。

```bash
PY scripts/studio.py voice-backend PROJECT --backend mimo
PY scripts/studio.py voice-backend PROJECT --backend doubao
```

选择只写入本期 `audio/voice_backend.json`，不触发合成，不修改已有音频。用 `voice-backend PROJECT` 或 `dashboard PROJECT` 查询。未指定且无记录时使用豆包。`voice-plan` 和 `voice` 也可加 `--backend mimo` 或 `--backend doubao` 临时覆盖，此时估时、合成和补录都要显式传同一选择。平台不可用时保留进度，不自动改用另一家。

## 豆包 3.0

新一期沿用四篇《资治通鉴》实测的悠悠君子 3.0 常速设置，在同一个豆包 3.0 WebSocket 会话里连读。合成参数由 [configs/voice.json](../../configs/voice.json) 提供。凭据优先读取 `AZHENG_DOUBAO_API_KEY`，在历史人物视频工作区也可复用 Story Studio 已保存的本地凭据。

| 参数 | 默认值 |
|---|---|
| 模型 | 豆包语音合成大模型 3.0（`doubao-seed-tts-3.0`） |
| 音色 | 悠悠君子 3.0（`multi_male_youyoujunzi_v3_uranus_bigtts`） |
| 语言 | 中文（`zh`） |
| 语速、音量、音高偏移 | 1.0 倍常速、1.0 倍、0 |
| 是否朗读章标题（`speak_chapter_headings`） | **`false`（默认跳过 `##` 章标题与“结语”行）** |
| 豆包原声 | 24 kHz、单声道、64 kbps MP3 |
| 后期旁白母带 | 24 kHz、单声道、16 位 PCM WAV |

两条讲述指令按以下原文发送：
1. 亲切、有起伏，像给朋友讲故事
2. 句末留一点气口，转折和关键细节稍放慢。日常段落轻快一点，沉重情节自然收住。

## 小米 MiMo VoiceClone

小米采用 [MiMo-V2.5-TTS-VoiceClone](https://mimo.mi.com/docs/zh-CN/quick-start/usage-guide/audio/speech-synthesis-v2.5)。发送范围包括每一段口播、对应读音提示、讲述指令和同一份参考人声。用已获复刻授权的单人干声，建议约 10–15 秒，无底乐和环境杂音。核对本期[计费规则](https://mimo.mi.com/docs/zh-CN/price/pay-as-you-go)，不假定长期免费。更换服务商时不要沿用另一平台的发送或扣费授权。

### 本机准备

- 使用普通 API Key，优先读取 `AZHENG_MIMO_API_KEY`，其次 `MIMO_API_KEY`。Windows 用户可复用 `%LOCALAPPDATA%/WenxueRenjian/MiMo/voicedesign.dpapi` 的本机加密凭据。不要把密钥放在参数、送配稿、Git 或发布包里。
- 设置 `AZHENG_MIMO_REFERENCE` 为本机 WAV 或 MP3 的绝对路径，大小不超过 7.5 MB。也可在忽略提交的 `configs/mimo.local.json` 中配置 `reference`（绝对路径）与 `sha256`（小写文件摘要）。环境变量优先。参考文件存放在仓库外。换机需重新配置。
- [小米配置](../../configs/mimo.json)仅含通用参数。沿用豆包的两条讲述指令，匹配交接包的读音提示。默认按章、自然段、句末分段，每段上限 240 个字符。小米不发送豆包专用的情感标签。

### 制作和恢复

1. 用 `voice-plan PROJECT` 核对 `voice_backend`、`voice_id` 和估时。小米按样本摘要区分音色，历史字速与豆包分开。小米按目标字速与每段实测时长，用 FFmpeg 保持音高调速，范围 0.95–1.20，少于 30 个汉字保持原速。压缩过长静音并校准人声电平。新稿无需先跑豆包，具体时长以合成结果为准。
2. 授权后按下文的共用命令合成。小米输出 `audio/<批次>.wav`（24 kHz 单声道 16 位）和同名 JSON。JSON 记录原声路径、送配文字、各段起始采样帧、长度和实际调速倍率。以合成 WAV 直接进入 `mix-voice`。
3. 整稿分段原声保存在 `audio/mimo/takes/`，根据请求内容和样本区分。中断后先核对最后一次请求的状态与费用，重新执行相同命令会校验并复用已完成的分段。失败请求不会自动重试。校验异常先检查对应分段。指定 `--repair` 会创建独立补录批次，保留原声。
4. 核听人名、多音字、漏字和拼接点。新混音登记后重跑 ASR、字幕、章节锚点与开场切点，不能套用旧时间轴。

## 共用送配时长

悠悠君子 3.0 常速实测每分钟 312–321 字。工坊按 [configs/defaults.json](../../configs/defaults.json) 的 **315 汉字/分钟** 估时。新项目目标为 21–24 分钟，默认 22 分钟，约 6,930 个纯汉字。交接包省略 `book.target_minutes` 时沿用初始化设置。旧交接包可保留 25–28 分钟，`voice-plan` 会给出 `target_minutes_warning`。只统计实际送配的汉字，标点不计。结尾 15 秒口播由上游写入 `script.md`，执行端不增删。

- `voice-plan PROJECT` 默认按原生横屏检查，竖屏回退加 `--layout vertical`。先核对 `speed`、`hanzi`、`recommended_hanzi` 与 `hanzi_status`。推荐 **6,500–7,400 字**，超出推荐带只作提示。
- 查看 `estimated_minutes`、`guardrail_minutes` 与 `duration_status`。付费前按未舍入估时判定，**20–25 分钟**含两端均为 `ok`。按每分钟 315 字计算，6,300–7,875 字均在护栏内，6,700–7,200 字约需 21.3–22.9 分钟。
- 默认读取本期 `voice_history.json`，外部样本可用 `--voice-history 文件.json` 同时传给预估与整稿送配。原 `voice-plan --input 样本.json` 继续支持。样本数组每项含 `voice_id`、`speed`、`hanzi`、`seconds`，仅取同声同速完整样本的字速中位数。旧加速样本不会参与常速估算。无匹配时用 315。
- `voice` 在付费前复算。`too_short` 或 `too_long` 时按本期字速核对正文长度并交回上游。只有用户确认保留特殊时长才加 `--allow-duration-override`，仍须有 `--paid-authorized` 并核对定稿。`--repair` 跳过整稿时长检查，仍须是定稿连续片段。
- 登记混音后复跑 `voice-plan` 查看实测时长 `actual_minutes` 与 `actual_duration_status`。字幕登记后按区间核听人名与多音字。

## 送配稿与合成规则

1. 先登记 `script.md` 并用 `check-creative` 入库交接包。每次执行 `voice` 都会在媒体依赖查询和平台请求之前重新核对这两份文件，并将实际送配文字与定稿对照。冲突、缺项和开头分钟报题由上游确认修订后再送配。
2. **取消 0 秒口播报题与章标题刹车**：
   - 不再在首行添加「N分钟听完《书名》」口播报题，第 0 秒直接进正文第一句（反常动作或现实痛点）。
   - `narration_sections()` 默认根据 `speak_chapter_headings=false` 自动跳过 `##` 章节标题、独立「开场」及「第 X 章 / 结语」标题行，保持叙事自然连贯；视觉分章由画面顶部动态章节条承担。仅当 `creative_pack.json` 中显式设置 `"speak_chapter_headings": true` 时才朗读章标题。
   - **取消在报题和每章标题后硬插 0.500 秒静音的做法**，保留豆包连读的自然段落气口。
3. 参考 `narration_notes.pronunciation_hints` 核对读音。确有需要时在送配稿用已支持的方括号情感标签，例如 `[sad]`。脚本比较送配稿与定稿时忽略这些标签和空白，字幕与发布文案继续使用干净定稿。
4. 两个平台均需核对本期发送范围和费用，即使当前有免费额度也要通过共用的调用开关。确认后运行
   `PY scripts/studio.py voice PROJECT --input 完整送配稿.md --paid-authorized`
   豆包在同一 3.0 WebSocket 会话中连读，保存原声 MP3 与元数据 JSON。小米按上文分段合成。
5. 豆包将 MP3 解码为 24 kHz 单声道 16 位 PCM WAV，小米直接使用合并 WAV。核对全文完整覆盖与自然停顿。
6. **实测分钟档位（仅用于封面与标题）**：混音登记完成后运行 `studio.py runtime-label PROJECT` 读取最终时长对应的 `display_minutes` 供封面使用；因 0 秒无口播报题，跨分钟档位不再需要补录音频。

## 剪映混音

| 轨道 | 声道与增益 |
|---|---|
| 旁白 | 纯旁白 WAV 单声道居中，混音增益 **+3 dB** |
| 配乐 | 《养心安神曲（古琴）》保留原音源立体声，混音增益 **−32 dB** |
| 交付 | **48 kHz、16 位双声道 PCM WAV**，与纯旁白母带等长 |

运行 `PY scripts/studio.py mix-voice PROJECT --input 纯旁白.wav --music "养心安神曲（古琴）_立体声.wav" --output PROJECT/audio/完整版配音.wav` 生成试听与剪映共用的完整混音。音源保存在本地，路径可按本机调整。

1. 每个题材都用同一首《养心安神曲（古琴）》。全程固定 −32 dB，保留立体声和整期首尾淡入淡出，长度不足时同曲交叉淡化循环。章节和情绪变化不触发换曲、降音或静音。
2. 可用 `--score` 叠加有来源记录的短音效，例如雨声、窗扣或瓷碗声。仅接受 `effect`。音效只调整自身增益，避免与开场独立环境声重复。见[音效表示例](../production/GUIDE.md#固定配乐与局部音效)。
3. 混音报告的 `music_reference_match` 比较输入文件与[参考音源摘要](../../configs/direction.json)。文件改名不影响匹配。若为 `false`，先核对是否为同曲的另一份立体声编码，不能仅凭文件名判断。音源不符时换回已确认音源重混。
4. 确认声道、增益、峰值、时长与循环接点后，用 `studio.py audio PROJECT --input PROJECT/audio/完整版配音.wav` 登记。保留纯旁白母带和音效来源记录。

## 局部补录

仅在音频存在读错、吞字或语调跳变时，选定定稿中连续的语义段落，核对付费授权后通过 `voice PROJECT --input 补录稿.md --repair --paid-authorized` 补录。保存旧版和切点记录，再重新登记最终音频并生成 ASR、字幕与章节时间轴。
