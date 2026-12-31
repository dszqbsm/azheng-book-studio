项目schema=1。book.json记录书名作者出版社版本ISBN商品链接推荐理由主题时长模式。project_state.json各artifact记录file、sha256及inputs路径哈希；status动态校验直接输入。

v2.4 新建项目默认 22 分钟、原生 16:9 横屏。`book.json` 默认 `dynamic_opening: true`。新交接包的 `opening_video.mode` 默认为 `dynamic`，静帧显式填 `static`。旧项目在登记方案后启用。详见[动态开场](../modules/opening-video/GUIDE.md)。

- `opening/brief.json` 由 Agent 按文稿语义编写。`end_cue` 是从 1 开始的短字幕序号，新包按 `end_anchor` 的末字定位，旧包可手填。三组开场推荐 24–28 秒，22–30 秒均可验收。分组 `end` 是原配音时间轴上的累计秒数。
- `opening_plan` 登记 `opening/plan.json`，含语义理由、末句和下一句、字幕结束秒数、首张恢复静帧的 ID、分组与素材目录。文稿、音频元数据、短字幕、分镜与参考图均参与校验。
- `opening_video` 登记 `opening/video.json`，含同一结束时间、版本化无声视频和可选的独立环境声路径。重新规划会使旧成片登记失效，旧素材仍保留。草稿将方案、成片及引用素材纳入输入哈希。

文学人间由助手核验最终混音，其他合集由用户试听确认。随后由助手对照同版本定稿校正转录文字，不再要求用户逐条人工核对。原始ASR、校正文字与修改记录分开保留；真实时间映射和异常处理遵循modules/audio-alignment/GUIDE.md。文字校正不得冒充音频修复或逐字试听。
cues.json结构：{"audio_sha256":"最终音频哈希","script_sha256":"全文哈希","cues":[{"start":0,"end":16,"text":"真实识别且核对文字","type":"knowledge","chapter":"001"}]}。cue必须来自真实ASR，助手核对全文及时间后进入分镜；当前不自动强制对齐。storyboard每镜id/start/end/narration/type/prompt/image/status；时间单位秒。所有素材相对项目根目录。项目JSON覆盖前保留.history；音频、草稿使用唯一名称。
