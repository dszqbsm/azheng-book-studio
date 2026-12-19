import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from douyin_archive import align, encode
from douyin_collection import collect, csv_data
from douyin_exports import KINDS, clock, extract_page, hour_series, select_work

try:
    from openpyxl import Workbook
except ImportError:
    Workbook = None


class CollectionRules(unittest.TestCase):
    def test_text_and_missing(self):
        result = extract_page({
            "overview": ["流量", "播放量", "1.08", "万", "作品诊断", "内容提示"],
            "traffic": ["平均播放时长", "2", "分", "3", "秒", "流量来源",
                        "抖音 App", "来源占比", "对比7日", "搜索", "12%", "+2%", "搜索关键词",
                        "用户通过这些词看到作品", "1例子100%", "100", "%"],
            "audience": ["地域分布", "地区", "占比", "示例省", "30%", "受众兴趣分布", "暂无数据"]})
        self.assertEqual(result["总览"], {"播放量": "1.08万"})
        self.assertEqual(result["流量分析"]["平均播放时长"], "2分3秒")
        self.assertEqual(result["流量来源"][0]["来源占比"], "12%")
        self.assertEqual(result["搜索进入"], [{"关键词": "例子", "占比": "100%"}])
        self.assertEqual(result["地域分布"], {"示例省": "30%"})
        self.assertEqual(result["受众兴趣分布"], {})

    def test_unfinished_hour_and_gap(self):
        exports = {"流量": {"指标": {"播放量": "8"}, "趋势": [
            {"日期": "2026-01-01 13:00", "播放量": "5"},
            {"日期": "2026-01-01 15:00", "播放量": "3"}]}}
        issues = []
        timeline, windows = hour_series(exports, clock("2026-01-01 13:20"), clock("2026-01-01 17:00"), issues)
        self.assertTrue(issues)
        self.assertNotIn("累计播放量", timeline[1])
        self.assertEqual([r["目标小时"] for r in windows], [1])
        self.assertNotIn("累计涨粉量", windows[0])
        self.assertFalse(hour_series({"流量": {"指标": {"播放量": 5}, "趋势": exports["流量"]["趋势"][:1]}},
                                    clock("2026-01-01 13:20"), clock("2026-01-01 14:10"), [])[1])

    def test_caption_and_track_switch(self):
        r = align([{"时间": "00:10", "留存": "23%", "同类作品": "25.5%"}],
                  [{"start": 9, "end": 11, "text": "字幕"}],
                  [{"开始秒": 0, "结束秒": 10, "序号": 1}, {"开始秒": 10, "结束秒": 20, "序号": 2}])[0]
        self.assertEqual((r["主轨序号"], r["字幕"], r["相差百分点"]), (2, "字幕", -2.5))

    def test_wrong_listing_and_escaping(self):
        spec = {"id": "123", "published_at": "2026-01-01 12:30"}
        listing = [{"发布时间": spec["published_at"], "作品名称": "其他作品"}]
        with self.assertRaises(ValueError):
            select_work(spec, ({"123": {"title": "示例"}}, {}, listing), [])
        self.assertIn("'=1+1", csv_data([{"关键词": "=1+1"}]).decode("utf-8-sig"))


@unittest.skipIf(Workbook is None, "openpyxl is needed for collection tests")
class BatchTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.p = Path(tmp.name)
        self.root = self.p / "data"
        self.request = self.p / "batch.json"
        self.cfg = {"采集时间": "2026-01-01 15:12:00", "作品": [{"id": "123"}]}
        self.record = {"作品": "示例书", "作品ID": "123", "发布时间": "2026-01-01 13:12:00",
                       "列表导出": {"作品名称": "示例</script>甲", "播放量": 5, "主页访问量": 1},
                       "总览": {"播放量": "5"}, "流量分析": {"完播率": "10%"}, "观众分析": {"涨粉量": "1"}}
        (self.p/"作品数据.json").write_bytes(encode([self.record, {"作品ID": "321", "作品": "不能包含"}]))
        (self.p/"账号数据.json").write_bytes(encode({"测试": "账号专用"}))
        self.files = self.p/"原始导出/123"
        self.files.mkdir(parents=True)
        for kind in KINDS:
            self.workbook(kind)

    def workbook(self, kind):
        book = Workbook()
        info = book.active
        info.title = "指标数据"
        info.append(["播放量" if kind == "流量" else "涨粉量" if kind == "粉丝" else "完播率"])
        info.append(["5" if kind == "流量" else "1" if kind == "粉丝" else "10%"])
        sheet = book.create_sheet(KINDS[kind])
        if kind in ("流量", "粉丝"):
            sheet.append(["日期", "播放量" if kind == "流量" else "涨粉量"])
            sheet.append(["2026-01-01 13:00", "5" if kind == "流量" else "1"])
        else:
            sheet.append(["时间", "留存" if kind == "留存" else "跳出率", "同类作品"])
            sheet.append(["00:07", "32%", "33%"])
        book.save(self.files/(kind+".xlsx"))
        book.close()

    def deliver(self, name):
        self.request.write_bytes(encode(self.cfg))
        return collect(self.root, self.request, self.p/name)

    def test_packages_scope_history_and_replay(self):
        result = self.deliver("a")
        self.assertEqual(result["原始单篇表数"], 4)
        merged = (self.p/"a/完整数据合并.json").read_bytes()
        self.assertNotIn("不能包含", merged.decode())
        self.assertNotIn("账号专用", merged.decode())
        for name, count in (("完整数据包", 4), ("AI分析资料包", 0)):
            with zipfile.ZipFile(self.p/"a"/(name+".zip")) as z:
                self.assertIsNone(z.testzip())
                self.assertEqual(sum(n.endswith(".xlsx") for n in z.namelist()), count)
                self.assertEqual(z.read("03_汇总数据/完整数据合并.json"), merged)
                self.assertNotIn("示例</script>", z.read("04_交互式图表/作品数据对照.html").decode())
        self.deliver("b")
        self.cfg.update(采集时间="2026-01-01 17:16:00", 包含账号=True)
        self.deliver("c")
        self.assertEqual(len(list(self.root.glob("采集快照/123/*/指标.json"))), 2)
        self.assertIn("账号", json.loads((self.p/"c/完整数据合并.json").read_bytes()))
        with zipfile.ZipFile(self.p/"c/完整数据包.zip") as z:
            self.assertEqual(len(z.read("03_汇总数据/历史变化/123.csv").splitlines()), 3)
        with self.assertRaises(ValueError):
            self.deliver("c")

    def test_missing_source(self):
        (self.files/"粉丝.xlsx").unlink()
        result = self.deliver("a")
        self.assertIn("缺少粉丝原表", result["作品"][0]["待核"])
        w = json.loads((self.p/"a/完整数据合并.json").read_bytes())["作品"][0]
        self.assertNotIn("涨粉量", w["指标"])
        self.assertEqual(w["指标"]["列表_千播主页访问量"], 200)

    def test_wrong_sheet_duplicate_id_and_conflict(self):
        self.deliver("ok")
        (self.files/"跳出.xlsx").write_bytes((self.files/"留存.xlsx").read_bytes())
        with self.assertRaisesRegex(ValueError, "表签"):
            self.deliver("wrong")
        self.assertFalse((self.p/"wrong").exists())
        (self.files/"跳出.xlsx").unlink()
        with self.assertRaisesRegex(ValueError, "同名快照"):
            self.deliver("conflict")
        self.cfg["作品"].append({"id": "123"})
        with self.assertRaisesRegex(ValueError, "唯一"):
            self.deliver("duplicate")
