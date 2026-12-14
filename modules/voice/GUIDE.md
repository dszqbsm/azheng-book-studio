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

送配前先运行 `voice-plan`。用同音色同语速以往的实测时长估算本期，列出人名和多音字。字幕登记后再运行一次，按时间段核听。按 [制作手册](../production/GUIDE.md) 记录样本和处理异常。估时不触发裁稿。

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

运行 `PY scripts/studio.py mix-voice PROJECT --input 纯旁白.wav --music 古琴立体声素材.wav --output PROJECT/audio/完整版配音.wav` 生成试听与剪映共用的完整混音，并用 `studio.py audio PROJECT --input PROJECT/audio/完整版配音.wav` 登记。

古琴是默认底乐。需要时按本书情绪选用有授权记录的素材，用 `mix-voice --score` 安排底乐压低、局部换曲或短环境声，核对声源、衔接、等长和峰值。保留纯旁白，避免与开场独立环境声重复。

## 局部补录

仅在音频存在读错、吞字或语调跳变时，选定定稿中连续的语义段落，核对付费授权后通过 `voice PROJECT --input 补录稿.md --repair --paid-authorized` 补录。保存旧版和切点记录，再重新登记最终音频并生成 ASR、字幕与章节时间轴。
