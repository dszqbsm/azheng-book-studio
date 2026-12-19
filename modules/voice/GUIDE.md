# 讲书配音（v2.0 无报幕连读版）

新一期沿用《平凡的世界》确认的音色与语速设置，在同一个豆包 3.0 WebSocket 会话里连读。合成参数由 [configs/voice.json](../../configs/voice.json) 提供。凭据优先读取 `AZHENG_DOUBAO_API_KEY`，在历史人物视频工作区也可复用 Story Studio 已保存的本地凭据。

| 参数 | 默认值 |
|---|---|
| 模型 | 豆包语音合成大模型 3.0（`doubao-seed-tts-3.0`） |
| 音色 | 悠悠君子 3.0（`multi_male_youyoujunzi_v3_uranus_bigtts`） |
| 语言 | 中文（`zh`） |
| 语速、音量、音高偏移 | 1.12 倍、1.0 倍、0 |
| 是否朗读章标题（`speak_chapter_headings`） | **`false`（默认跳过 `##` 章标题与“结语”行）** |
| 豆包原声 | 24 kHz、单声道、64 kbps MP3 |
| 后期旁白母带 | 24 kHz、单声道、16 位 PCM WAV |

两条讲述指令按以下原文发送：
1. 亲切、有起伏，像给朋友讲故事
2. 句末留一点气口，转折和关键细节稍放慢。日常段落轻快一点，沉重情节自然收住。

## v2.3 送配时长

悠悠君子 3.0、1.12 倍速基准 **365 汉字/分钟**。默认 25 分钟，约 9,125 个纯汉字。只统计实际送配的汉字，标点不计，结尾 15 秒口播由上游原生写入 `script.md`，执行端不增删。按基准速度，22–28 分钟对应 8,030–10,220 字。

- `voice-plan PROJECT` 输出 `hanzi`、`estimated_minutes`、`guardrail_minutes`、`duration_status`。按未舍入估时判定，恰好 22 或 28 分钟均为 `ok`。横版可加 `--layout horizontal`。字幕登记后复跑，按区间核听人名与多音字。
- 默认读取本期 `voice_history.json`，外部样本可用 `--voice-history 文件.json` 同时传给预估与整稿送配。原 `voice-plan --input 样本.json` 继续支持。样本数组每项含 `voice_id`、`speed`、`hanzi`、`seconds`，仅取同声同速完整样本的字速中位数。无匹配时用 365。
- `voice` 在付费前复算。`too_short` 或 `too_long` 时退回上游调整到约 8,000–10,200 字并复检。只有用户确认保留特殊时长才加 `--allow-duration-override`。该选项不代替 `--paid-authorized` 或定稿核对。`--repair` 跳过整稿时长检查，仍须是定稿连续片段。

## 送配稿与合成规则

1. 先登记 `script.md` 并用 `check-creative` 入库交接包。每次执行 `voice` 都会在媒体依赖查询和豆包请求之前重新核对这两份文件，并将实际送配文字与定稿对照。冲突、缺项和开头分钟报题由上游确认修订后再送配。
2. **取消 0 秒口播报题与章标题刹车**：
   - 不再在首行添加「N分钟听完《书名》」口播报题，第 0 秒直接进正文第一句（反常动作或现实痛点）。
   - `narration_sections()` 默认根据 `speak_chapter_headings=false` 自动跳过 `##` 章节标题、独立「开场」及「第 X 章 / 结语」标题行，保持叙事自然连贯；视觉分章由画面顶部动态章节条承担。仅当 `creative_pack.json` 中显式设置 `"speak_chapter_headings": true` 时才朗读章标题。
   - **取消在报题和每章标题后硬插 0.500 秒静音的做法**，保留豆包连读的自然段落气口。
3. 参考 `narration_notes.pronunciation_hints` 核对读音。确有需要时在送配稿用已支持的方括号情感标签，例如 `[sad]`。脚本比较送配稿与定稿时忽略这些标签和空白，字幕与发布文案继续使用干净定稿。
4. **单次付费合成**：核对送配范围并取得本期付费授权后，运行：
   `PY scripts/studio.py voice PROJECT --input 完整送配稿.md --paid-authorized`
   脚本在同一 3.0 WebSocket 会话内依次提交各段，保存原声 MP3 与元数据 JSON（自动排除 `speak_chapter_headings` 等本地配置键，不透传给接口）。
5. **解码与母带保存**：将原声解码为 24 kHz 单声道 16 位 PCM WAV 作为纯旁白母带，核对全文完整覆盖与自然停顿。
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
