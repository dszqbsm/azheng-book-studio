"""Read the creator centre's visible page records and native exports, offline."""

import csv
import hashlib
import re
from datetime import datetime, timedelta, timezone
from io import BytesIO

from core import read

CST = timezone(timedelta(hours=8))
KINDS = {"流量": "播放量-新增-每小时趋势数据", "粉丝": "涨粉量-新增-每小时趋势数据",
         "留存": "留存分析", "跳出": "跳出分析"}
WINDOWS = (1, 3, 6, 12, 24, 48, 72, 96, 168, 336, 720)
CHANNELS = ("抖音", "抖音精选")


def clock(value):
    time = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    return time.astimezone(CST).replace(tzinfo=None) if time.tzinfo else time


def seconds(label):
    result = 0
    for segment in str(label).split(":"):
        result = 60 * result + int(segment)
    return result


def child(base, relative):
    path = (base / relative).resolve()
    if not path.is_relative_to(base.resolve()):
        raise ValueError(f"文件超出输入目录 {relative}")
    return path


def compact(text):
    return "".join(text.split())


def sheets(blob):
    try:
        from openpyxl import load_workbook
    except ImportError as exc:
        raise ValueError("采集工具需要已装 openpyxl 的 Python") from exc
    book = load_workbook(BytesIO(blob), read_only=True, data_only=True)
    try:
        result = {}
        for sheet in book:
            rows = iter(sheet.values)
            headers = next(rows, ())
            result[sheet.title] = [dict(zip(headers, row)) for row in rows if any(v is not None for v in row)]
        return result
    finally:
        book.close()


def page_sources(folder):
    """Each work is selected by its string ID, never by a download suffix."""
    pages = {}
    for name in ("后台页面记录.txt", "三页原始文字.json"):
        if (folder / name).is_file():
            for page in read(folder / name)["works"].values():
                key = str(page["id"])
                if key in pages:
                    raise ValueError(f"重复页面 ID {key}")
                pages[key] = page
            break
    rows = read(folder / "作品数据.json") if (folder / "作品数据.json").is_file() else []
    lookup = {}
    for row in rows:
        key = str(row["作品ID"])
        if key in lookup:
            raise ValueError(f"重复作品 ID {key}")
        lookup[key] = row
    xlsx = folder / "原始导出" / "作品列表导出.xlsx"
    listing = next(iter(sheets(xlsx.read_bytes()).values())) if xlsx.is_file() else []
    return pages, lookup, listing


def extract_page(page):
    """Conservative fallback for tokenised visible text. Keep source text separately."""
    def section(lines, start, end=None):
        if start not in lines:
            return []
        values = lines[lines.index(start)+1:]
        return values[:values.index(end)] if end in values else values

    def fields(lines, labels):
        values = {}
        for label in labels.split():
            tokens = section(lines, label)
            if tokens and re.fullmatch(r"\d[\d,.万亿分秒%]*", tokens[0]):
                value = tokens[0]
                for token in tokens[1:5]:
                    if token in ("分", "秒", "%", "万", "亿") or (value.endswith("分") and token.isdigit()):
                        value += token
                    else:
                        break
                values[label] = value
        return values

    def shares(tokens):
        return {s: percent for s, percent in zip(tokens, tokens[1:])
                if re.fullmatch(r"[\d.]+%", percent)}

    def keywords(tokens):
        results = []
        for i, s in enumerate(tokens[:-2]):
            pct = tokens[i+1] + tokens[i+2]
            prefix = str(len(results)+1)
            if re.fullmatch(r"[\d.]+%", pct) and s.startswith(prefix) and s.endswith(pct):
                results.append({"关键词": s[len(prefix):-len(pct)], "占比": pct})
        return results

    overview, traffic, audience = (page.get(k, []) for k in ("overview", "traffic", "audience"))
    if not all(isinstance(lines, list) and all(isinstance(s, str) for s in lines)
               for lines in (overview, traffic, audience)):
        return {}
    chapters = section(traffic, "章节点击率", "观众参与度")
    sources = section(traffic, "流量来源", "搜索关键词")
    app, channels = "", []
    for i, name in enumerate(sources[:-2]):
        if name in ("抖音 App", "其他 App"):
            app = name
        elif re.fullmatch(r"[\d.]+%", sources[i+1]) and not name.endswith("%"):
            channels.append({"平台": app, "来源": name, "来源占比": sources[i+1], "对比7日": sources[i+2]})
    after = "用户看完作品后常搜的词"
    return {
        "总览": fields(overview, "播放量 点赞量 评论量 分享量 收藏量 弹幕量 封面点击率 平均播放占比 涨粉量 脱粉量 粉丝播放占比"),
        "作品诊断": "".join(section(overview, "作品诊断")),
        "流量分析": fields(traffic, "封面点击率 平均播放时长 完播率 2s跳出率 平均播放占比 5s完播率 点赞率 评论率 分享率 收藏率 弹幕量 不感兴趣率"),
        "观众分析": fields(audience, "涨粉量 涨粉率 脱粉量 脱粉率 不感兴趣量 不感兴趣率"),
        "流量来源": channels,
        "章节点击率": [dict(zip(["名次", "时间", "章节", "点击率"], chapters[i:i+4]))
                    for i in range(0, len(chapters)-3, 4) if re.fullmatch(r"\d+:\d\d", chapters[i+1])],
        "搜索进入": keywords(section(traffic, "用户通过这些词看到作品", after)),
        "看后搜索": keywords(section(traffic, after)),
        "地域分布": shares(section(audience, "地域分布", "受众兴趣分布")),
        "受众兴趣分布": shares(section(audience, "受众兴趣分布", "受众关注热词")),
        "受众关注热词": "".join(section(audience, "受众关注热词", "活跃分布")),
    }


def select_work(spec, sources, warnings):
    key = spec["id"]
    pages, lookup, listing = sources
    page = pages.get(key, {})
    record = lookup.get(key, {})
    if not record and not page:
        raise ValueError(f"缺少作品记录 {key}")
    published = clock(record.get("发布时间") or spec["published_at"])
    if spec.get("published_at") and clock(spec["published_at"]) != published:
        raise ValueError(f"{key} 发布时间不符")
    title = record.get("列表导出", {}).get("作品名称") or page.get("title")
    if not title or (page.get("title") and compact(page["title"]) != compact(title)):
        raise ValueError(f"{key} 页面与列表文案不符")
    if page:
        for name, value in extract_page(page).items():
            record.setdefault(name, value)
        for name in ("at", "traffic_at", "audience_at"):
            if page.get(name):
                record.setdefault(name, str(clock(page[name])))
    if listing:
        rows = [r for r in listing if clock(r["发布时间"]) == published
                and compact(r["作品名称"]) == compact(title)]
        if len(rows) != 1:
            raise ValueError(f"{key} 发布时间和完整文案未唯一匹配列表")
        record.setdefault("列表导出", rows[0])
    if not record.get("列表导出"):
        warnings.append("未取得作品列表，主页访问等字段可能缺失")
    if record.get("列表导出", {}).get("发布时间") and clock(record["列表导出"]["发布时间"]) != published:
        raise ValueError(f"{key} 详情与列表发布时间不一致")
    if record.get("列表导出", {}).get("审核状态") in ("定时发布", "待发布", "草稿"):
        raise ValueError(f"{key} 尚未发布")
    for label, field in (("总览", "overview"), ("流量分析", "traffic"), ("观众分析", "audience")):
        if not record.get(label) and not page.get(field):
            warnings.append("缺少" + label)
    if not record.get("流量来源"):
        warnings.append("未获取流量来源明细")
    if not page:
        warnings.append("缺少页面原始文字")
    record.update(作品ID=key, 作品=spec.get("name") or record.get("作品") or title[:25],
                  发布时间=str(published))
    return record, page


def export_map(folder):
    file = folder / "文件清单.csv"
    rows = {}
    if file.is_file():
        with file.open(encoding="utf-8-sig", newline="") as f:
            for item in csv.DictReader(f):
                idx = (item["作品编号"].removeprefix("DY-"), item["类别"])
                if idx in rows:
                    raise ValueError(f"重复的导出登记 {idx}")
                rows[idx] = item
    return rows


def read_exports(folder, mapping, record, observed, seen, warnings):
    key = record["作品ID"]
    published = clock(record["发布时间"])
    sources, originals = {}, {}
    for kind, required in KINDS.items():
        entry = mapping.get((key, kind), {})
        filename = entry.get("归档路径") or f"{key}/{kind}.xlsx"
        file = child(folder, filename)
        if not file.is_file():
            warnings.append(f"缺少{kind}原表")
            continue
        if file.suffix.lower() != ".xlsx":
            raise ValueError(f"{key} {kind} 需要 XLSX 文件")
        if entry.get("发布时间") and clock(entry["发布时间"]) != published:
            raise ValueError(f"{key} {kind} 登记时间不符")
        raw = file.read_bytes()
        sha = hashlib.sha256(raw).hexdigest()
        if entry.get("SHA256") and entry["SHA256"].lower() != sha:
            raise ValueError(f"{key} {kind} 原表摘要不符")
        if file in seen:
            raise ValueError(f"{key} 重复绑定同一份原表 {kind}")
        seen.add(file)
        obj = sheets(raw)
        if required not in obj or len(obj.get("指标数据", [])) != 1:
            raise ValueError(f"{key} {kind} 表签不符，检查下载映射或页面版本")
        curve = obj[required]
        if entry.get("趋势行数") and int(entry["趋势行数"]) != len(curve):
            raise ValueError(f"{key} {kind} 趋势行数不符")
        if not curve:
            warnings.append(kind + "原表无趋势记录")
        if kind in ("流量", "粉丝") and curve:
            first = clock(curve[0]["日期"])
            if first < published.replace(minute=0, second=0) or first > observed:
                raise ValueError(f"{key} {kind} 小时数据在发布与采集时段之外")
        saved = entry.get("文件修改时间_北京") or str(datetime.fromtimestamp(file.stat().st_mtime, CST).replace(tzinfo=None, microsecond=0))
        sources[kind] = {"文件时间": saved, "SHA256": sha, "指标": obj["指标数据"][0], "趋势": curve}
        originals[kind + ".xlsx"] = raw
    extra = child(folder, key + "/补充")
    if extra.is_dir():
        for file in extra.iterdir():
            if file.is_file() and file.suffix.lower() in (".csv", ".xlsx", ".png", ".jpg", ".json"):
                originals["补充/" + file.name] = child(extra, file.name).read_bytes()
    return sources, originals


def add_efficiency(row, prefix):
    """Use the same period and channel on both sides, never a mean of hourly rates."""
    for channel in ("", *CHANNELS):
        key = prefix + channel
        views, follows = row.get(key + "播放量"), row.get(key + "涨粉量")
        if views is not None and int(views) > 0 and follows is not None:
            row[key + "千播涨粉"] = round(int(follows) * 1000 / int(views), 3)


def hour_series(exports, published, observed, warnings):
    """Only build a comparable window from an uninterrupted prefix of closed hours."""
    first = published.replace(minute=0, second=0, microsecond=0)
    timeline, windows, cutoffs = {}, {}, {}
    for kind, field in (("流量", "播放量"), ("粉丝", "涨粉量")):
        source = exports.get(kind, {})
        curve = source.get("趋势")
        if not curve:
            continue
        # Native workbooks repeat the same channel headings for two different measures.
        columns = {field: field, **{c: c + field for c in CHANNELS if any(c in r for r in curve)}}
        cutoff = min(observed, clock(source.get("文件时间") or observed))
        cutoffs.update({"累计" + name: cutoff for name in columns.values()})
        totals = dict.fromkeys(columns, 0)
        prev = None
        for n, rec in enumerate(curve):
            hour = clock(rec["日期"])
            if (prev and hour <= prev) or hour > observed or hour.minute or hour.second or hour.microsecond:
                raise ValueError(f"{kind} 小时重复、倒序或超出采集时间")
            prev = hour
            if totals and hour != first + timedelta(hours=n):
                warnings.append(f"{kind} 小时数据不完整，停止该表累计")
                totals.clear()
            row = timeline.setdefault(hour, {"小时起点": str(hour)})
            counts = {}
            for key, label in columns.items():
                value = rec.get(key)
                if value in (None, "", "-", "--", "—"):
                    if key in totals:
                        warnings.append(f"{hour} {label} 缺值，停止该列累计")
                        del totals[key]
                    continue
                counts[key] = int(value)
                row["新增" + label] = value
                if key in totals:
                    totals[key] += counts[key]
                    row["累计" + label] = totals[key]
            if (field in counts and all(c in counts for c in CHANNELS)
                    and counts[field] != sum(counts[c] for c in CHANNELS)):
                warnings.append(f"{hour} {field} 与抖音、抖音精选之和有差异，均保留")
        if field in totals and totals[field] != int(source["指标"][field]):
            warnings.append(f"{kind} 小时合计 {totals[field]} 与卡片 {source['指标'][field]} 有差异，均保留")
    for row in timeline.values():
        add_efficiency(row, "新增")
        add_efficiency(row, "累计")
    for h in WINDOWS:
        target = published + timedelta(hours=h)
        end = (target + timedelta(minutes=30)).replace(minute=0, second=0, microsecond=0)
        row = timeline.get(end - timedelta(hours=1), {})
        # A later batch timestamp must not promote a partially exported hour.
        values = {k: row[k] for k, cutoff in cutoffs.items() if k in row and max(end, target) <= cutoff}
        if values:
            add_efficiency(values, "累计")
            windows[h] = {"目标小时": h, "截止整点_不含": str(end),
                          "实际分钟": round((end - published).total_seconds()/60, 2), **values}
    return [timeline[t] for t in sorted(timeline)], list(windows.values())


def metrics(record, exports):
    """The list, detail page and workbooks are separate snapshots."""
    listing = record.get("列表导出", {})
    values = {}
    for kind in ("流量", "粉丝", "留存"):
        values.update(exports.get(kind, {}).get("指标", {}))
    views = listing.get("播放量")
    if views and int(views):
        for key in ("点赞量", "评论量", "收藏量", "分享量", "主页访问量", "粉丝增量"):
            if listing.get(key) not in (None, ""):
                values["列表_千播" + key] = round(float(listing[key]) * 1000 / int(views), 3)
    for key in ("点赞", "评论", "收藏", "分享"):
        if values.get("播放量") and int(values["播放量"]) and values.get(key + "量") not in (None, ""):
            values[key + "率"] = f"{int(values[key+'量']) / int(values['播放量']):.2%}"
    samples = exports.get("留存", {}).get("趋势", [])
    times = [seconds(r["时间"]) for r in samples]
    if any(a >= b for a, b in zip(times, times[1:])):
        raise ValueError("留存时间点重复或倒序")
    for minutes in (1, 2, 5, 10):
        t = 60 * minutes
        if not times or not times[0] <= t <= times[-1]:
            continue
        nearest = min(samples, key=lambda row: abs(seconds(row["时间"]) - t))
        prefix = f"近{minutes}分"
        values.update({prefix + name: nearest.get(name) for name in ("时间", "留存", "同类作品")})
    return values
