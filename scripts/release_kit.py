"""Produce an offline, copy-ready publication folder from validated, unchanged text."""
from datetime import datetime
from html import escape
from pathlib import Path
import hashlib
import json
import math
import re
import shutil
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZIP_DEFLATED

from core import read, digest, save
from publishing import render_package, validate_package


def offline_page(title, items, covers):
    def block(i, label, text):
        return (f'<section><h2>{escape(label)}<button data-key="f{i}">复制</button></h2>'
                f'<p id="f{i}">{escape(text)}</p></section>')
    fields = "".join(block(i,k,v) for i,(k,v) in enumerate(items))
    pictures = "".join(f'<figure><a href="{file}" download><img alt="{ratio} 封面" src="{file}">'
                       f'保存 {ratio} 封面</a></figure>' for ratio,file in covers.items())
    return ("""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>发布文案 · """
        + escape(title) + """</title><style>
body{margin:0 auto;max-width:1080px;padding:2rem;background:#faf7f0;color:#182e33;font:16px/1.8 "Microsoft YaHei",sans-serif}
h1,h2{font-family:KaiTi,serif;margin:0}h1{font-size:3rem;border-bottom:2px solid}
h2{font-size:1.25rem;color:#81271b}main{display:grid;grid-template-columns:1.75fr 1fr;gap:3rem}
section{border-bottom:1px solid #ded3bf;padding:1rem 0}p{white-space:pre-wrap;overflow-wrap:anywhere;margin:.35rem 0}
button{float:right;padding:.4rem .9rem;background:#82271b;color:white;border:0;border-radius:5px;cursor:pointer}
figure{margin:1.5rem 0}img{display:block;width:100%}a{color:#81271b}
@media(max-width:750px){body{padding:1rem}main{display:block}}
</style><body><header>阿正读人间　/　发布文案</header><h1>""" + escape(title)
        + '</h1><main><article>' + fields + '</article><aside>' + pictures + """</aside></main>
<script>
for(const b of document.querySelectorAll("button")){
 b.onclick=async()=>{
  const text=document.getElementById(b.dataset.key)
  try {await navigator.clipboard.writeText(text.textContent);b.textContent="已复制"}
  catch(e){const r=document.createRange();r.selectNodeContents(text)
   const s=getSelection();s.removeAllRanges();s.addRange(r);b.textContent="请复制选中文字"}
  setTimeout(()=>{b.textContent="复制"},1800)
 }
}
</script></body></html>""")


def kit(project, manifest, target):
    if manifest.resolve().parent.parent != project.resolve():
        raise ValueError("Use the current project's publication manifest")
    data, titles, timeline, covers = validate_package(manifest)
    title = read(project/"creative_pack.json")["book"]["title"]
    chapters = "\n".join(c["timestamp"]+" "+c["title"] for c in timeline["chapters"])
    tags = " ".join(data["tags"])
    items = [("抖音发布文案（极简）", data["titles"]["douyin"] + "\n" + tags)]
    items.extend((t["platform"], t["title"]) for t in titles)
    items += [("简介",data["description"]), ("标签",tags),
              ("简介和标签",data["description"] + "\n\n" + tags), ("章节时间",chapters),
              ("置顶评论",data["pinned_comment"]), ("合集",data["collection"]["name"])]
    literary = data["collection"]["name"] == "文学人间"
    if literary:
        collection = data["collection"]
        action = {"existing":"建议归入已有合集", "create":"建议新建合集",
                  "suggest_create":"建议新建（尚未核对已有合集）"}[collection["action"]]
        items.append(("合集建议", "\n".join((action, collection["description"], collection["reason"]))))
    archive = target.parent/(target.name+".zip")
    if archive.exists() or target.exists() or not target.parent.is_dir():
        raise ValueError("Choose a new folder and ZIP name under an existing parent")
    with TemporaryDirectory(dir=target.parent) as temp:
        folder = Path(temp)/"files"
        folder.mkdir()
        md = None if literary else render_package(manifest)
        names = {}
        for ratio, src in covers.items():
            file = "cover_"+ratio.replace(":","x")+src.suffix.lower()
            if not re.fullmatch(r"cover_\dx\d\.(png|jpe?g|webp)",file):
                raise ValueError("Use a PNG, JPEG or WebP cover")
            shutil.copyfile(src,folder/file)
            names[ratio] = file
            if md is not None:
                md = md.replace(src.as_posix(),file)
        if md is not None:
            (folder/"发布包.md").write_text(md,encoding="utf8")
        (folder/"复制文案.txt").write_text("\n\n".join(k+"\n"+v for k,v in items),encoding="utf-8-sig",newline="\n")
        (folder/"发布文案.html").write_text(offline_page(title,items,names),encoding="utf8",newline="\n")
        staged = Path(temp)/"kit.zip"
        with ZipFile(staged,"x",compression=ZIP_DEFLATED) as z:
            for file in sorted(folder.iterdir()):
                z.write(file,file.name)
        with ZipFile(staged) as z:
            if z.testzip() is not None or any(z.read(f.name)!=f.read_bytes() for f in folder.iterdir()):
                raise ValueError("ZIP integrity error")
        folder.rename(target)
        staged.rename(archive)
    report = {"folder":str(target),"archive":str(archive),"sha256":digest(archive),"published":False,
              "package":manifest.relative_to(project).as_posix(),"manifest_sha256":digest(manifest),
              "covers":{k:digest(src) for k,src in covers.items()},
              "inputs":{name:digest(project/name) for name in
                        ("creative_pack.json","script.md","subtitles/chapter_timeline.json","audio/final.json")},
              "files":{f.name:digest(f) for f in target.iterdir()}}
    save(project/"publishing/latest-kit.json", report)
    return report


def performance(project, source=None):
    """Record user-supplied snapshots. No network, no automatic publishing."""
    folder = project/"publishing/metrics"
    if source:
        row = read(source)
        platforms = read(project/"creative_pack.json")["titles"]
        if row.get("platform") not in platforms:
            raise ValueError("Unknown platform")
        for key in ("release","window","cover","opening","topic"):
            if not isinstance(row.get(key),str) or not row[key].strip():
                raise ValueError(f"Missing {key}")
        datetime.fromisoformat(row["observed_at"])
        measures = ("cover_ctr","retention_3s","retention_30s","completion","save_rate")
        numbers = measures+("watch_seconds","views","follower_delta")
        if not any(row.get(k) is not None for k in numbers):
            raise ValueError("Provide at least one observed value")
        for k in numbers:
            v=row.get(k)
            if v is None:
                continue
            if (type(v) not in (float,int) or not math.isfinite(v) or
                    (k in measures and not 0<=v<=100) or (k!="follower_delta" and v<0)):
                raise ValueError(f"Invalid {k}, rates use percentages 0 to 100")
        key = hashlib.sha256(json.dumps(row,sort_keys=True).encode()).hexdigest()
        folder.mkdir(exist_ok=True,parents=True)
        file = folder/(key+".json")
        if not file.exists():
            with file.open("x",encoding="utf8") as out:
                json.dump(row,out,ensure_ascii=False,indent=2)
    groups = {}
    for file in sorted(folder.glob("*.json")):
        row = read(file)
        groups.setdefault((row["platform"],row["window"]),[]).append(row)
    return [{"platform":name,"window":period,"snapshots":sorted(rows,key=lambda r:r["observed_at"])}
            for (name,period),rows in sorted(groups.items())]
