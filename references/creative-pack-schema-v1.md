# creative_pack.json 上游交接规范（schema 1 · 工坊 v2.4）

`creative_pack.json` 是上游创意端（Gemini + 用户）交付给本地执行工坊（Codex/Python）的**唯一只读文案合同**。执行端在调用付费配音前，必须先通过 `studio.py check-creative PROJECT --input creative_pack.json` 校验；校验失败只能打回修改，禁止执行端擅自改写文案。

## 字段定义

| 字段路径 | 必填 | 校验规则 | 用途 |
| :--- | :---: | :--- | :--- |
| `schema` | 是 | 固定整数 `1` | 版本标识 |
| `book.title` | 是 | 单行非空字符串（不含书名号） | 同步写入 `book.json` 并校验 `#书名` 标签 |
| `book.author` | 否 | 字符串 | 同步写入 `book.json` |
| `book.target_minutes` | 否 | 新建为整数 21–24，未指定时沿用项目目标，默认 22。旧交接包 25–28 兼容并提示 | 付费整稿按实际估时检查 20–25 分钟，封面按实测时长 |
| `book.collection` | 是 | 必须属于 `configs/publishing.json` 的 `collections`（`文学人间` / `正史权谋` / `处世古籍`） | 发布包合集归属 |
| `book.collection_action` | 否 | 确认已有用 `existing`，确认需新建用 `create`，待核对用 `suggest_create`（默认） | 发布包标明归档建议的确认状态 |
| `book.collection_reason` | 否 | 一句话说明 | 写入发布包合集理由 |
| `titles` | 是 | 四平台全量单行标题：小红书 ≤20 字、抖音 ≤30 字、视频号 ≤16 字、快手不限 | 发布包四平台标题（只读照搬） |
| `description` | 是 | 单行一句话简介，不含 `#`，可用一句话内的正常标点 | 发布包简介（只读照搬） |
| `tags` | 是 | 5 个不同标签，首枚 `#读书`，必含 `#精读名著` 及书名或篇名。禁用助眠标签 | 旧首签 `#读书分享` 仅在新发布包中转为 `#读书`，二者不得同时出现 |
| `cover.display_title` | 是 | 单行主书名或篇名，不含书名号。选篇推荐四字典故或主角名，如「苏秦合纵」 | 两版封面主字 |
| `cover.subtitle` | 是 | 一行原文，选篇建议用全角竖线标出处，如「资治通鉴｜落魄遭冷眼如何佩六国相印？」 | 3:4 与 4:3 排为暖金双行，第二行字底距下缘 8%–10% |
| `cover.scene_intent` | 是 | 人物动作、场景与情绪焦点说明 | Codex 据此为两个比例[独立设计构图和排字](cover-style-v4.md) |
| `screen_copy` | 仅竖屏必填 | 原生横屏可省略。提供时必须包含以下三项并按原规则校验 | `--layout vertical` 的标题和栏目语 |
| `screen_copy.top_line1` | 随对象必填 | 作品名固定带《》，整行含标点 ≤15 字，单行无首尾空白 | 顶部暖金第一行，历史包保留旧文案 |
| `screen_copy.top_line2` | 随对象必填 | 单行非空，最多 15 字，首尾无空白 | 顶部浅米金第二行 |
| `screen_copy.bottom_tagline` | 随对象必填 | 单行非空，最多 14 字，首尾无空白 | 底部栏目语 |
| `chapters` | 是 | 至少两项。每项有 `display_title`（≤12 字）和 `anchor_sentence`（至少 4 个可匹配字符）。锚点取各段正文开头唯一的连续文字，并按稿件顺序列出。开场锚点从正文首字起。 | ASR 词元时间定位、顶部动态章节条与平台章节时间表 |
| `pinned_comment` | 是 | 1–2 行。用《》标记一条已确认的相关旧作，并说明推荐理由。 | 发布后置顶评论导流 |
| `narration_notes.speak_chapter_headings` | 否 | 布尔值，默认 `false` | 控制豆包送配时是否朗读 `##` 章标题 |
| `narration_notes.pronunciation_hints` | 否 | 字符串列表 | 供配音前复核生僻字/人名读音 |
| `opening_video` | 旧包可省略 | 对象，缺省 `mode` 为 `dynamic`，纯静帧显式填 `static` | 新项目按三组 16:9 编排 |
| `opening_video.end_anchor` | 动态必填 | 单行，取结束句中连续原文，归一化后至少 4 字符，全文唯一，末字在正文前 180 字符内 | 用末字所在短字幕的结束时间切回静帧 |
| `opening_video.scene_intent` | 动态必填 | 单行非空，说明可见动作和静帧衔接点 | 分组素材依据 |

标点、数字、字母和内部空格各计一个 Unicode 字符。上游分别确认三行原文。本地草稿原样排字，长行在固定宽度内调整字宽。`draft PROJECT --layout vertical` 会在三行文案缺失或不合规时报错。底部按 `book.collection` 匹配 `assets/badges/<collection>.png`，素材缺失时才按已确认的 `bottom_tagline` 绘制。竖屏使用静态徽章时也须交接完整的 `screen_copy`。

## 开场和口播

`chapters[0].anchor_sentence` 标记正文开始，`opening_video.end_anchor` 标记动态画面结束。正文去掉章标题，归一化只保留汉字、字母和数字，支持跨字幕。建议末字在第 120–155 个汉字，最迟第 180 个归一化字符。按该字幕末尾的真实时间切回。推荐 24–28 秒，22–30 秒均可验收。静帧写 `{"mode":"static"}`。旧包缺整个对象时手写 `end_cue` 和 `reason`，保留较短开场，硬上限 30 秒。

豆包常速 1.0 默认 315 汉字/分钟，22 分钟约 6,930 字，推荐 6,500–7,400 个纯汉字。结尾 15 秒由上游写入正文。抖音极简块由 `titles.douyin` 与 5 个标签在同一行用半角空格连接，简介单列。

## 标准示例

以下同时保留可选的竖版三行文案。仅制作原生横屏时可省去整个 `screen_copy` 对象。

```json
{
  "schema": 1,
  "book": {
    "title": "人世间",
    "author": "梁晓声",
    "target_minutes": 22,
    "collection": "文学人间",
    "collection_reason": "拆解普通人家庭里的责任分配与代际隐忍"
  },
  "titles": {
    "douyin": "《人世间》哥哥姐姐都走了，周秉昆替一家人扛下了什么？",
    "xiaohongshu": "《人世间》最懂事的老小，往往最委屈",
    "weixin_channels": "《人世间》周秉昆扛下了什么？",
    "kuaishou": "读透《人世间》：家里最没出息的老小，为什么往往扛下了最重的生活？"
  },
  "description": "《人世间》：哥哥姐姐奔赴远方，留在家里的周秉昆，替全家人扛下了最沉的日子。",
  "tags": ["#读书", "#精读名著", "#成年人的清醒", "#人性博弈", "#人世间"],
  "cover": {
    "display_title": "人世间",
    "subtitle": "最懂事的孩子，往往最委屈",
    "scene_intent": "冬夜东北老屋煤油灯下，年轻周秉昆端着热粥照顾病床上的母亲，窗外大雪纷飞，屋里暖光微弱却稳重"
  },
  "screen_copy": {
    "top_line1": "《人世间》最懂事的孩子",
    "top_line2": "为什么总是他留下？",
    "bottom_tagline": "阿正读人间 · 文学人间"
  },
  "opening_video": {
    "mode": "dynamic",
    "end_anchor": "他把那碗热粥端到了母亲床边",
    "scene_intent": "周秉昆端粥走到床前，碗停稳后接母亲床边的静帧"
  },
  "chapters": [
    { "display_title": "开场", "anchor_sentence": "家里三个孩子，最先被留下的那一个" },
    { "display_title": "最懂事的老小", "anchor_sentence": "周秉义下了乡，周蓉追去了贵州" },
    { "display_title": "结语：谁在兜底", "anchor_sentence": "回过头再看那个冬夜" }
  ],
  "pinned_comment": "听完周秉昆的忍，建议接着听《茶馆》——同样是守着一摊家业硬扛半辈子，王利发为什么最后还是守不住？",
  "narration_notes": {
    "speak_chapter_headings": false,
    "pronunciation_hints": ["周秉昆（bǐng）"]
  }
}
```
