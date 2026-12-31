"""Validate one explicitly selected Douyin batch and produce two ZIPs and JSON."""
import csv
import hashlib
import io
import re
import tempfile
import zipfile
from pathlib import Path

from core import read
from douyin_archive import encode, local_paths, work_archive
from douyin_exports import (CHANNELS, WINDOWS, clock, export_map, hour_series, metrics, page_sources,
                            read_exports, select_work)


def csv_data(rows, columns=()):
    stream = io.StringIO(newline="")
    keys = list(dict.fromkeys([*columns, *(k for row in rows for k in row)]))
    writer = csv.DictWriter(stream, fieldnames=keys)
    writer.writeheader()
    for row in rows:
        # Do not treat a title, keyword or caption as a spreadsheet formula.
        writer.writerow({k: "'" + v if isinstance(v, str) and v.lstrip().startswith(("=", "+", "-", "@"))
                         and not re.fullmatch(r"[+-]\d+(\.\d+)?%?", v) else v for k, v in row.items()})
    return stream.getvalue().encode("utf-8-sig")


def sha(blob):
    return hashlib.sha256(blob).hexdigest()


def write_zip(path, files, light):
    entries = {k: v for k, v in files.items()
               if not (light and k.lower().endswith((".png", ".jpeg", ".jpg", ".xlsx", ".webp")))}
    entries["00_采集说明/文件校验.csv"] = csv_data(
        [{"路径": k, "字节": len(v), "SHA256": sha(v)} for k, v in sorted(entries.items())])
    with zipfile.ZipFile(path, "x", zipfile.ZIP_DEFLATED, compresslevel=5) as z:
        for key, blob in entries.items():
            z.writestr(key, blob)
    with zipfile.ZipFile(path) as z:
        if set(z.namelist()) != set(entries) or z.testzip() or any(z.read(k) != b for k, b in entries.items()):
            raise ValueError("交付压缩包校验失败")
    return len(entries)


def select_index(root):
    file = root / "作品档案索引.json"
    result = {}
    for item in read(file) if file.is_file() else []:
        key = str(item.get("douyin_id") or "")
        if key:
            if key in result:
                raise ValueError(f"档案索引中作品 ID 重复 {key}")
            result[key] = item
    return result


def report(work):
    data = work["后台"]
    lines = [f"# {data['作品']} · {data['作品ID']}", f"发布时间　{data['发布时间']}",
             data.get("列表导出", {}).get("作品名称", ""), "## 采集核对",
             "、".join(work["待核"]) or "已通过文件和对应关系检查"]
    for key, values in [("本次单篇导出与换算", work["指标"]), *data.items()]:
        if not isinstance(values, (list, dict)):
            continue
        lines.append("## " + key)
        if isinstance(values, dict):
            lines.extend(f"- {k}　{v}" for k, v in values.items())
        else:
            lines.extend("- " + "　".join(str(v) for v in row.values()) if isinstance(row, dict)
                         else str(row) for row in values)
        if not values:
            lines.append("未取得明细")
    return "\n\n".join(lines) + "\n"


def add_rows(tables, work):
    data = work["后台"]
    prefix = {"作品": data["作品"], "作品编号": "DY-" + data["作品ID"], "发布时间": data["发布时间"]}
    def extend(key, rows):
        tables.setdefault(key, []).extend({**prefix, **row} for row in rows)
    extend("作品指标总表", [{**work["指标"], **{"列表_" + k: v for k,v in data.get("列表导出", {}).items()}}])
    for label in ("逐小时播放与涨粉", "同周期数据对照", "留存与字幕对照", "前90秒镜头"):
        extend(label, work[label])
    extend("跳出原始区间", work["导出"].get("跳出", {}).get("趋势", []))
    for field in ("流量来源", "章节点击率", "搜索进入", "看后搜索"):
        extend(field, data.get(field, []))
    extend("观众分析", [data.get("观众分析", {})])
    for field in ("地域分布", "受众兴趣分布", "年龄分布", "性别分布", "活跃分布"):
        extend("观众画像", [{"类别": field, "名称": k, "占比": v} for k, v in (data.get(field) or {}).items()])
    extend("导出核验", [{"类别": name, "文件时间": s["文件时间"], "趋势行数": len(s["趋势"]),
                         "SHA256": s["SHA256"]} for name, s in work["导出"].items()])


def collect_work(root, folder, spec, sources, index, exports, mapping, observed, seen):
    problems = []
    record, page = select_work(spec, sources, problems)
    published = clock(record["发布时间"])
    if published > observed:
        raise ValueError(f"{spec['id']} 尚未到发布时间")
    raw, originals = read_exports(exports, mapping, record, observed, seen, problems)
    hourly, windows = hour_series(raw, published, observed, problems)
    samples = raw.get("留存", {}).get("趋势", [])
    docs, check, opening, aligned = work_archive(*local_paths(root, folder, index, spec),
                                                record, samples, problems)
    if check.get("发布文案核对") == "有差异":
        problems.append("发布文案与本地候选有差异")
    if check.get("后台另有章起点"):
        problems.append("部分后台章节在本地未匹配")
    if record.get("性别年龄活跃度说明"):
        problems.append(record["性别年龄活跃度说明"])
    if spec.get("missing"):
        problems.append(str(spec["missing"]))
    work = {"后台": record, "发布后小时": round((observed-published).total_seconds()/3600, 2),
            "指标": metrics(record, raw), "导出": raw, "逐小时播放与涨粉": hourly,
            "同周期数据对照": windows, "留存与字幕对照": aligned, "前90秒镜头": opening,
            "发布核对": check, "待核": problems}
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", record["作品"])[:40].strip(". ")
    slug = f"{published:%Y-%m-%d}_{name}_{spec['id']}"
    files = {f"02_作品档案/{slug}/{k}": v for k, v in docs.items()}
    originals["详情与原始页面.json"] = encode({"详情": record, "页面": page})
    originals["作品明细.md"] = report(work).encode()
    files.update({f"01_抖音后台数据/{slug}/{k}": v for k, v in originals.items()})
    return work, files


def history(root, work, stamp):
    did = work["后台"]["作品ID"]
    path = root / "采集快照" / did
    row = {"采集时间": stamp, "作品编号": "DY-" + did, "作品": work["后台"]["作品"],
           "发布时间": work["后台"]["发布时间"], **work["指标"]}
    prior = {}
    for file in path.glob("*/指标.json"):
        item = read(file)
        if item["作品编号"] != row["作品编号"]:
            raise ValueError(f"{did} 历史 ID 不匹配")
        prior[item["采集时间"]] = item
    if stamp in prior and prior[stamp] != row:
        raise ValueError(f"{did} 同一时点指标不同，请核对快照时间")
    prior[stamp] = row
    return row, csv_data([prior[k] for k in sorted(prior) if k <= stamp])


def remember(root, key, stamp, row, files):
    dest = root / "采集快照" / key / stamp
    items = {**files, "指标.json": encode(row)}
    hashes = {k: sha(v) for k, v in items.items()}
    if dest.exists():
        if read(dest / "文件摘要.json") != hashes:
            raise ValueError(f"{key} 已有同名快照且内容不同，保留原快照")
    else:
        dest.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
            staging = Path(tmp) / stamp
            for k, blob in {**items, "文件摘要.json": encode(hashes)}.items():
                p = staging / k
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(blob)
            staging.rename(dest)


def account_files(folder):
    # The account scope is an explicit opt-in. Never include the account-wide works list.
    files = {}
    for name in ("账号数据.json", "账号数据.md", "账号逐日_短视频.csv", "账号逐日_粉丝.csv", "账号逐日_合集.csv"):
        if (folder / name).is_file():
            files["01_抖音后台数据/账号/" + name] = (folder / name).read_bytes()
    for f in (folder / "原始导出").glob("账号_*.xlsx"):
        files["01_抖音后台数据/账号/原始导出/" + f.name] = f.read_bytes()
    return files


def collect(root, request, output):
    """Browser activity is performed by the agent before this local-only command."""
    cfg = read(request)
    specs = cfg["作品"]
    ids = [s["id"] for s in specs]
    if not ids or any(not isinstance(i, str) or not re.fullmatch(r"[0-9]+", i) for i in ids) or len(set(ids)) != len(ids):
        raise ValueError("必须指定非空、唯一、数字文本格式的抖音作品 ID")
    repo = Path(__file__).resolve().parents[1]
    if output.exists() or any(p.resolve().is_relative_to(repo) for p in (root, output)):
        raise ValueError("采集档案与交付目录须在工坊源码外，交付目录必须为新目录")
    observed = clock(cfg["采集时间"])
    stamp = observed.strftime("%Y%m%d_%H%M%S")
    folder = request.parent
    batch = (folder / cfg.get("后台目录", ".")).resolve()
    exports = (folder / cfg.get("导出目录", "原始导出")).resolve()
    sources = page_sources(batch)
    mapping = export_map(exports)
    index = select_index(root)
    tables, files, seen, snapshots = {}, {}, set(), []
    data = {"采集时间": str(observed), "时区": "北京时间", "同周期小时": WINDOWS, "作品": []}
    if cfg.get("列表时间"):
        data["列表时间"] = cfg["列表时间"]
    for spec in specs:
        work, items = collect_work(root, folder, spec, sources, index, exports, mapping, observed, seen)
        data["作品"].append(work)
        files.update(items)
        add_rows(tables, work)
        row, changes = history(root, work, str(observed))
        snapshots.append((spec["id"], row, items))
        files[f"03_汇总数据/历史变化/{spec['id']}.csv"] = changes
    if cfg.get("范围说明"):
        files["00_采集说明/范围说明.txt"] = str(cfg["范围说明"]).encode()
    if cfg.get("包含账号") is True:
        files.update(account_files(batch))
        data["账号"] = read(batch / "账号数据.json")
    for name, rows in tables.items():
        columns = ["作品", "作品编号", "发布时间"]
        if name in ("逐小时播放与涨粉", "同周期数据对照"):
            hourly = name == "逐小时播放与涨粉"
            columns += ["小时起点"] if hourly else ["目标小时", "截止整点_不含", "实际分钟"]
            for prefix in (("新增", "累计") if hourly else ("累计",)):
                columns.extend(prefix + c + k for c in ("", *CHANNELS)
                               for k in ("播放量", "涨粉量", "千播涨粉"))
        files[f"03_汇总数据/{name}.csv"] = csv_data(rows, columns)
    records = [{"作品": w["后台"]["作品"], "作品编号": "DY-" + w["后台"]["作品ID"],
                "发布时间": w["后台"]["发布时间"], "原表数": len(w["导出"]),
                "待核": "；".join(w["待核"])} for w in data["作品"]]
    files["00_采集说明/采集清单与核验.csv"] = csv_data(records)
    assets = repo / "modules" / "data-collection"
    files["00_采集说明/先读我.md"] = (assets / "package.md").read_bytes()
    merged = encode(data)
    files["03_汇总数据/完整数据合并.json"] = merged
    template = (assets / "viewer.html").read_text(encoding="utf-8")
    # Embedded JSON is untrusted UI copy. Keep it out of the HTML parser.
    files["04_交互式图表/作品数据对照.html"] = template.replace(
        "__BATCH__", merged.decode().replace("<", "\\u003c")).encode()
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        staging = Path(tmp) / "delivery"
        staging.mkdir()
        counts = {name: write_zip(staging / name, files, light) for name, light in
                  (("完整数据包.zip", False), ("AI分析资料包.zip", True))}
        (staging / "完整数据合并.json").write_bytes(merged)
        for key, row, items in snapshots:
            remember(root, key, stamp, row, items)
        staging.rename(output)
    return {"交付目录": str(output), "包内文件数": counts, "作品": records,
            "采集时间": str(observed), "原始单篇表数": len(seen)}
