import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from publishing import (
    CONFIG_PATH,
    CHAPTER_TIMELINE,
    render_cover_review,
    render_package,
    validate_chapters,
    validate_creative_pack,
    validate_description_and_tags,
    validate_titles,
)
from chapter_bar import load_chapters
from chapter_timeline import build_chapter_timeline
from core import digest, read, save
from studio import check_creative, generate_voice


class PublishingTests(unittest.TestCase):
    def sample_pack(self):
        return {
            'schema': 1,
            'book': {
                'title': '人世间',
                'author': '梁晓声',
                'target_minutes': 22,
                'collection': '文学人间',
                'collection_reason': '拆解普通人家庭里的责任分配',
            },
            'titles': {
                'xiaohongshu': '《人世间》最懂事的老小往往最委屈',
                'douyin': '《人世间》哥哥姐姐都走了，周秉昆替一家人扛下了什么？',
                'weixin_channels': '《人世间》周秉昆扛下了什么？',
                'kuaishou': '读透《人世间》：家里最没出息的老小，为什么往往扛下了最重的生活？',
            },
            'description': '《人世间》：哥哥姐姐奔赴远方，留在家里的周秉昆替全家扛下了最沉的日子。',
            'tags': ['#读书', '#精读名著', '#成年人的清醒', '#人性博弈', '#人世间'],
            'cover': {
                'display_title': '人世间',
                'subtitle': '最懂事的孩子，往往最委屈',
                'scene_intent': '冬夜煤油灯下周秉昆端粥照顾病床母亲',
            },
            'chapters': [
                {'display_title': '开场', 'anchor_sentence': '家里三个孩子，最先被留下的那一个'},
                {'display_title': '最懂事的老小', 'anchor_sentence': '周秉义下了乡，周蓉追去了贵州'},
                {'display_title': '结语：谁在兜底', 'anchor_sentence': '回过头再看那个冬夜'},
            ],
            'pinned_comment': '听完周秉昆的忍，建议接着听《茶馆》——同样守着家业硬扛，王利发为什么还是守不住？',
            'narration_notes': {'speak_chapter_headings': False},
        }

    def test_description_and_sober_tags(self):
        config = json.loads(CONFIG_PATH.read_text(encoding='utf-8'))
        tags = ['#读书', '#精读名著', '#人性博弈', '#成年人的清醒', '#人世间']
        validate_description_and_tags('《人世间》：最懂事的孩子往往最委屈。', tags, '《人世间》', config)

        # Segment book tag allowed for compound title like 史记·淮阴侯列传
        shiji_tags = ['#读书分享', '#精读名著', '#历史人物', '#人性博弈', '#史记']
        validate_description_and_tags('《史记·淮阴侯列传》：前脚请他救命，后脚夺他兵权。', shiji_tags, '史记·淮阴侯列传', config)

        # Forbidden sleep tags rejected
        for bad_tag in ('#听书助眠', '#睡前听书', '#睡前故事', '#助眠听书', '#催眠听书'):
            with self.assertRaisesRegex(ValueError, 'Forbidden tags'):
                validate_description_and_tags('《人世间》：一句话。', ['#读书分享', '#精读名著', bad_tag, '#人性博弈', '#人世间'], '人世间', config)

        # Missing required tag rejected
        with self.assertRaisesRegex(ValueError, 'Missing required tags'):
            validate_description_and_tags('《人世间》：一句话。', ['#阅读', '#精读名著', '#人性博弈', '#成年人的清醒', '#人世间'], '人世间', config)
        with self.assertRaisesRegex(ValueError, 'First tag'):
            validate_description_and_tags('一句话。', [tags[1],tags[0],*tags[2:]], '人世间', config)
        with self.assertRaisesRegex(ValueError, 'Duplicate'):
            validate_description_and_tags('一句话。', [*tags[:2],'#读书分享',*tags[3:]], '人世间', config)

        # Wrong count or duplicate rejected
        with self.assertRaisesRegex(ValueError, 'exactly 5 tags'):
            validate_description_and_tags('《人世间》：一句话。', tags[:4], '人世间', config)
        with self.assertRaisesRegex(ValueError, 'Duplicate tags'):
            validate_description_and_tags('《人世间》：一句话。', ['#读书分享', '#精读名著', '#人性博弈', '#人性博弈', '#人世间'], '人世间', config)

        # Two sentences rejected
        with self.assertRaises(ValueError):
            validate_description_and_tags('先看故事。再读历史。', tags, '人世间', config)

    def test_douyin_title_cannot_add_a_tag_or_a_second_line(self):
        for text in ('一行 #书名', '一行\u2028二行', '一行\n二行'):
            with self.subTest(text=text), self.assertRaises(ValueError):
                validate_titles(dict(self.sample_pack()['titles'], douyin=text))

    def test_sleep_tag_requires_explicit_one_off_cli_flag(self):
        from contextlib import redirect_stdout
        from io import StringIO
        from studio import main
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            pack = self.sample_pack()
            (p/'script.md').write_text('。'.join(c['anchor_sentence'] for c in pack['chapters']), encoding='utf8')
            pack['tags'][2] = '#睡前故事'
            save(p/'creative_pack.json', pack)
            argv = ['studio.py', 'check-creative', str(p), '--allow-sleep-tag']
            with patch.object(sys, 'argv', argv), redirect_stdout(StringIO()):
                main()
            with self.assertRaisesRegex(ValueError, 'Forbidden tags'):
                check_creative(p)
            pack['tags'][3] = '#听书助眠'
            save(p/'creative_pack.json', pack)
            with patch.object(sys, 'argv', argv), self.assertRaisesRegex(ValueError, 'Forbidden tags'):
                main()

    def test_minutes_range_and_legacy_notice(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'creative_pack.json'
            pack = self.sample_pack()
            for value in (21, 22, 24, 25, 28, 20, 29, 21.0, True, None):
                with self.subTest(minutes=value):
                    pack['book']['target_minutes'] = value
                    save(path, pack)
                    if type(value) is int and 21 <= value <= 28:
                        self.assertEqual('target_minutes_warning' in validate_creative_pack(path), value > 24)
                    else:
                        with self.assertRaisesRegex(ValueError, 'target_minutes'):
                            validate_creative_pack(path)

    def test_source_prefixed_subtitle_is_two_warm_gold_lines_with_safe_bottom(self):
        from cover_layout import subtitle_layer, subtitle_lines
        from PIL import ImageColor
        config = read(CONFIG_PATH)['covers']
        pack = self.sample_pack()
        pack['book']['title'] = '资治通鉴·苏秦佩六国相印'
        pack['tags'][-1] = '#资治通鉴'
        sub = '资治通鉴｜落魄遭冷眼如何佩六国相印？'
        pack['cover'].update(display_title='苏秦合纵', subtitle=sub)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'creative_pack.json'
            save(path, pack)
            self.assertNotIn('cover_notes', validate_creative_pack(path))
            pack['cover']['subtitle'] = '落魄遭冷眼如何佩六国相印？'
            save(path, pack)
            self.assertIn('资治通鉴｜', validate_creative_pack(path)['cover_notes'][0])
        self.assertEqual(subtitle_lines(sub), ('资治通鉴｜落魄遭冷眼', '如何佩六国相印？'))
        for ratio, size in [('3:4',(1080,1440)),('4:3',(1440,1080))]:
            layer = subtitle_layer(sub, config, ratio, 'C:/Windows/Fonts/simkai.ttf')
            self.assertEqual(layer.size, size)
            left, _, right, bottom = layer.getbbox()
            self.assertLessEqual(abs(left + right - size[0]), 1)
            self.assertEqual(size[1] - bottom, round(size[1]*.09))
            self.assertIn((*ImageColor.getrgb('#E6C27A'), 255), [color for _, color in layer.getcolors(1024)])
            rows = layer.getchannel('A').getprojection()[1]
            self.assertEqual(sum(b and not a for a,b in zip(rows,rows[1:])), 2)

    def test_creative_pack_validation_and_anchor_check(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pack_path = root / 'creative_pack.json'
            script_path = root / 'script.md'
            pack = self.sample_pack()
            pack_path.write_text(json.dumps(pack, ensure_ascii=False), encoding='utf-8')
            script_path.write_text(
                '家里三个孩子，最先被留下的那一个，往往是平时最不吭声的。\n\n'
                '## 第一章\n周秉义下了乡，周蓉追去了贵州，家里只剩下周秉昆。\n\n'
                '## 结语\n回过头再看那个冬夜，才懂谁一直在兜底。\n',
                encoding='utf-8',
            )
            res = validate_creative_pack(pack_path, script_path=script_path)
            self.assertTrue(res['ok'])
            self.assertTrue(res['script_checked'])
            self.assertEqual(res['collection'], '文学人间')
            self.assertFalse(res['speak_chapter_headings'])

            # Missing anchor rejected
            bad_pack = self.sample_pack()
            bad_pack['chapters'][1]['anchor_sentence'] = '这句正文里根本不存在'
            pack_path.write_text(json.dumps(bad_pack, ensure_ascii=False), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'anchor_sentence not found'):
                validate_creative_pack(pack_path, script_path=script_path)

            # Invalid collection rejected
            bad_col = self.sample_pack()
            bad_col['book']['collection'] = '人间奇事'
            pack_path.write_text(json.dumps(bad_col, ensure_ascii=False), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'collection'):
                validate_creative_pack(pack_path, script_path=script_path)

    def test_cover_review_masks_only_the_portrait_copy_and_uses_collection_samples(self):
        from PIL import ImageChops

        with tempfile.TemporaryDirectory() as tmp:
            portrait = Path(tmp) / 'portrait.png'
            landscape = Path(tmp) / 'landscape.png'
            Image.new('RGB', (1080, 1440), 'white').save(portrait)
            Image.new('RGB', (1440, 1080), 'blue').save(landscape)
            covers = {'3:4': portrait, '4:3': landscape}
            original_hashes = [digest(file) for file in covers.values()]

            def review(collection):
                package = ({'collection': {'name': collection}}, [], {}, covers)
                with patch('publishing.validate_package', return_value=package):
                    return render_cover_review('package.json')

            sheet = review('正史权谋')
            plain = sheet.crop((10, 26, 166, 234))
            masked = sheet.crop((176, 26, 332, 234))
            self.assertEqual(plain.getcolors(), [(156 * 208, (255, 255, 255))])
            diff = ImageChops.difference(plain, masked)
            self.assertEqual(diff.crop((0,0,156,191)).getbbox(), (0, 0, 66, 29))
            self.assertEqual(diff.crop((0,191,156,208)).getbbox(), (0, 0, 66, 17))
            self.assertEqual(sheet.getpixel((342, 26)), (0, 0, 255))
            self.assertEqual(review('文学人间').width, sheet.width + 2 * (156 + 10))
            self.assertEqual([digest(file) for file in covers.values()], original_hashes)

    def test_package_inherits_creative_pack_and_renders_pinned_comment(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / 'ep01'
            for sub in ('audio', 'publishing', 'cover', 'subtitles'):
                (project / sub).mkdir(parents=True)
            script = project / 'script.md'
            script.write_text('家里三个孩子，最先被留下的那一个。\n周秉义下了乡，周蓉追去了贵州。\n回过头再看那个冬夜。\n', encoding='utf-8')
            (project / 'book.json').write_text(json.dumps({'title': '人世间'}, ensure_ascii=False), encoding='utf-8')
            supplied_pack = project.parent / 'approved.json'
            save(supplied_pack, self.sample_pack())
            result = check_creative(project, supplied_pack)
            self.assertTrue(result['script_checked'])
            self.assertEqual(read(project / 'creative_pack.json'), self.sample_pack())
            self.assertEqual(read(project / 'book.json')['minutes'], 22)
            audio = {'file': 'audio/a.wav', 'sha256': 'abc123', 'duration': 1500.0}
            save(project / 'audio/final.json', audio)
            tokens = project / 'subtitles/tokens.json'
            evidence = {
                'audio_sha256': audio['sha256'], 'script_sha256': digest(script),
                'tokens': [
                    {'text': '家里三个孩子，最先被留下的那一个。', 'time': 0.13},
                    {'text': '周秉义下了乡', 'time': 95.4},
                    {'text': '，周蓉追去了贵州。', 'time': 96.1},
                    {'text': '回过头再看那个冬夜。', 'time': 1320.2},
                ],
            }
            save(tokens, evidence)
            chapters = build_chapter_timeline(project, tokens)
            self.assertEqual([c['start'] for c in chapters['chapters']], [0.0, 95.4, 1320.2])
            labels, _ = load_chapters(project, project / CHAPTER_TIMELINE, audio, 30)
            self.assertEqual([name for _, name in labels], ['开场', '最懂事的老小', '结语：谁在兜底'])
            Image.new('RGB', (1080, 1440)).save(project / 'cover/c34.png')
            Image.new('RGB', (1440, 1080)).save(project / 'cover/c43.png')
            pkg = project / 'publishing/package_v01.json'
            package = {
                'creative_pack': 'creative_pack.json',
                'chapters_file': CHAPTER_TIMELINE,
                'covers': {'3:4': 'cover/c34.png', '4:3': 'cover/c43.png'},
            }
            save(pkg, package)

            from release_kit import kit
            from zipfile import ZipFile
            release = kit(project, pkg, project / "publishing/发布包")
            with ZipFile(release["archive"]) as archive:
                self.assertEqual(set(archive.namelist()), {"复制文案.txt","发布文案.html","cover_3x4.png","cover_4x3.png"})
                for name in ("复制文案.txt","发布文案.html"):
                    text = archive.read(name).decode("utf-8-sig")
                    self.assertIn("建议接着听《茶馆》", text)
                    self.assertIn("拆解普通人家庭里的责任分配", text)
                    self.assertIn("01:35 最懂事的老小", text)
                    self.assertIn("简介和标签", text)
                    pack = self.sample_pack()
                    label = "抖音发布文案（极简）"
                    expected = " ".join([pack["titles"]["douyin"], *pack["tags"]])
                    self.assertIn(label, text)
                    self.assertIn(pack["description"], text)
                    if name.endswith(".txt"):
                        block = text.split("\n\n", 1)[0]
                        self.assertEqual(block, label + "\n" + expected)
                    else:
                        from html import unescape
                        self.assertIn(label + '<button data-key="f0">', text)
                        block = unescape(text.split('<p id="f0">', 1)[1].split("</p>", 1)[0])
                        self.assertEqual(block, expected)
                    self.assertNotIn(pack["description"], block)
            md = render_package(pkg)
            self.assertIn('## 置顶评论（导流旧作）', md)
            self.assertIn('建议接着听《茶馆》', md)
            self.assertIn('## 抖音发布文案（极简）\n\n' + expected + '\n\n', md)
            self.assertIn('文学人间', md)
            self.assertIn('01:35 最懂事的老小', md)
            # Old packs keep their original bytes and timeline binding. Only the output changes.
            legacy = self.sample_pack()
            legacy['tags'][0] = '#读书分享'
            save(project / 'creative_pack.json', legacy)
            original = digest(project / 'creative_pack.json')
            build_chapter_timeline(project, tokens)
            new_kit = kit(project, pkg, project/'publishing/兼容旧标签')
            self.assertEqual(digest(project / 'creative_pack.json'), original)
            with ZipFile(new_kit['archive']) as archive:
                for member in ('复制文案.txt', '发布文案.html'):
                    text = archive.read(member).decode('utf-8-sig')
                    self.assertIn(expected, text)
                    self.assertNotIn('#读书分享', text)
            save(project / 'creative_pack.json', self.sample_pack())
            build_chapter_timeline(project, tokens)
            save(pkg, {**package, 'description': '这是替换简介。'})
            with self.assertRaisesRegex(ValueError, 'description differs'):
                render_package(pkg)
            save(pkg, package)

            invalid = self.sample_pack()
            del invalid['pinned_comment']
            save(project / 'creative_pack.json', invalid)
            with self.assertRaisesRegex(ValueError, 'Missing pinned_comment'):
                render_package(pkg)
            save(project / 'creative_pack.json', {**self.sample_pack(), 'description': '新确认的简介。'})
            with self.assertRaisesRegex(ValueError, 'does not match creative_pack'):
                render_package(pkg)
            save(project / 'creative_pack.json', self.sample_pack())

            chapters['chapters'][1]['title'] = '改名'
            save(project / CHAPTER_TIMELINE, chapters)
            with self.assertRaisesRegex(ValueError, 'title or anchor differs'):
                render_package(pkg)
            evidence['tokens'].append({'text': '回过头再看那个冬夜。', 'time': 1400.1})
            save(tokens, evidence)
            with self.assertRaisesRegex(ValueError, 'repeated'):
                build_chapter_timeline(project, tokens)

    def test_opening_contract_and_normalized_180_character_boundary(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            pack = self.sample_pack()
            path = p / "creative_pack.json"
            anchor = "门外，雪停了"
            opening = dict(mode="dynamic", end_anchor=anchor, scene_intent="他推开门，接回门外积雪的静帧")
            pack["opening_video"] = opening
            save(path, pack)
            self.assertEqual(validate_creative_pack(path)["opening_video"], opening)
            implicit = {k:v for k,v in opening.items() if k != "mode"}
            save(path, dict(pack, opening_video=implicit))
            self.assertEqual(validate_creative_pack(path)["opening_video"], opening)
            self.assertNotIn("mode", read(path)["opening_video"])
            first, middle, last = [c["anchor_sentence"] for c in pack["chapters"]]
            from publishing import normalize_anchor_text
            padding = "雪" * (180 - len(normalize_anchor_text(first + anchor)))
            script = p / "script.md"
            body = "## 开场\n" + first + "。" + padding + "门外雪停了。\n" + middle + "。\n" + last
            script.write_text(body, encoding="utf8")
            self.assertEqual(check_creative(p)["opening_video"], opening)
            for text, err in [(body.replace("门外", "又门外"), "180"),
                              (body.replace("门外", "窗外"), "not found"),
                              (body + anchor, "repeated")]:
                script.write_text(text, encoding="utf8")
                with self.assertRaisesRegex(ValueError, err):
                    check_creative(p)
            for bad in (None, [], {}, dict(mode="auto"), dict(mode="dynamic"),
                        dict(opening, end_anchor="。甲乙丙"), dict(opening, end_anchor="甲乙\n丙丁"),
                        dict(opening, scene_intent=" "), dict(opening, scene_intent="门\n外")):
                save(path, dict(pack, opening_video=bad))
                with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, "opening_video"):
                    validate_creative_pack(path)
            save(path, dict(pack, opening_video={"mode": "static"}))
            self.assertEqual(check_creative(p)["opening_video"], {"mode": "static"})

    def test_paid_voice_guard_and_authorized_local_repair(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            script = project / 'script.md'
            body = ('家里三个孩子，最先被留下的那一个。\n'
                    '## 第一章\n周秉义下了乡，周蓉追去了贵州。\n'
                    '## 结语\n回过头再看那个冬夜。\n')
            script.write_text(body, encoding='utf-8')
            source = project / 'delivery.md'
            source.write_text(body, encoding='utf-8')
            with patch('studio.tool') as media, patch('studio.voice_api_key') as key, patch('doubao_seed3.synthesize') as send:
                with self.assertRaisesRegex(ValueError, 'Missing creative_pack'):
                    generate_voice(project, source, paid_authorized=True)
                media.assert_not_called()
                key.assert_not_called()
                send.assert_not_called()

                pack = self.sample_pack()
                save(project / 'creative_pack.json', pack)
                source.write_text('30分钟听完《人世间》\n' + body, encoding='utf-8')
                with self.assertRaisesRegex(ValueError, 'minutes announcement'):
                    generate_voice(project, source, paid_authorized=True)
                source.write_text('周秉义下了乡，周蓉追去了贵州。', encoding='utf-8')
                with self.assertRaisesRegex(ValueError, 'differs from the approved script'):
                    generate_voice(project, source, paid_authorized=True)
                media.assert_not_called()
                key.assert_not_called()
                send.assert_not_called()

                async def synthesize(sections, profile, key, partial):
                    partial.write_bytes(b'mocked audio')
                    return 'test-session'

                send.side_effect = synthesize
                with patch('doubao_protocol.validate_audio', return_value=5.0):
                    audio = Path(generate_voice(project, source, paid_authorized=True, repair=True))
                    self.assertTrue(read(audio.with_suffix('.json'))['repair'])
                    source.write_text(body.replace('回过头', '[sad]回过头'), encoding='utf-8')
                    send.reset_mock()
                    key.reset_mock()
                    with self.assertRaisesRegex(ValueError, "纯汉字.*分钟.*--allow-duration-override"):
                        generate_voice(project, source, paid_authorized=True)
                    send.assert_not_called()
                    key.assert_not_called()
                    with self.assertRaisesRegex(ValueError, "Paid synthesis disabled"):
                        generate_voice(project, source, paid_authorized=False, allow_duration_override=True)
                    audio = Path(generate_voice(project, source, paid_authorized=True, allow_duration_override=True))
                    report = read(audio.with_suffix('.json'))
                    self.assertIn('[sad]回过头', report['sent_text'])
                    self.assertNotIn('第一章', report['sent_text'])

    def test_cli_voice_and_plan_share_history_and_override(self):
        from contextlib import redirect_stdout
        from io import StringIO
        from studio import main

        def run(*args):
            output = StringIO()
            with redirect_stdout(output), patch.object(sys, "argv", ["studio.py", *map(str, args)]):
                main()
            return json.loads(output.getvalue())

        async def synthesize(sections, profile, key, partial):
            partial.write_bytes(b"mocked audio")
            return "test-session"

        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "project"
            run("init", p)
            self.assertEqual(read(p/"book.json")["minutes"], 22)
            pack = self.sample_pack()
            save(p/"creative_pack.json", pack)
            body = "。".join(ch["anchor_sentence"] for ch in pack["chapters"])
            script = p/"script.md"
            from writing import hanzi
            script.write_text(body + "甲" * (7800 - hanzi(body)), encoding="utf8")
            profile = read(CONFIG_PATH.parent/"voice.json")
            history = p/"samples.json"
            save(history, [dict(voice_id=profile["voice_id"], speed=profile["voice_settings"]["speed"],
                                hanzi=rate, seconds=60) for rate in (290, 310, 400)])
            opts = ["--voice-history", history]
            plan = run("voice-plan", p, "--layout", "horizontal", *opts)
            self.assertEqual(plan["hanzi_per_minute"], 310)
            self.assertEqual(plan["duration_status"], "too_long")
            args = ["voice", p, "--input", script, "--paid-authorized"]
            with patch("studio.tool"), patch("studio.voice_api_key") as key, \
                    patch("doubao_seed3.synthesize", side_effect=synthesize) as send, \
                    patch("doubao_protocol.validate_audio", return_value=1500):
                with self.assertRaisesRegex(ValueError, "7800.*25.*6,500–7,400.*--allow-duration-override"):
                    run(*args, *opts)
                key.assert_not_called()
                send.assert_not_called()
                self.assertTrue(Path(run(*args, *opts, "--allow-duration-override")).is_file())
                self.assertTrue(Path(run(*args)).is_file())
                self.assertEqual(send.call_count, 2)
                for size in (6700, 6863, 7200):
                    script.write_text(body + "甲" * (size - hanzi(body)), encoding="utf8")
                    default = run("voice-plan", p)
                    self.assertEqual((default["hanzi_per_minute"], default["speed"]), (315, 1.0))
                    self.assertEqual(default["duration_status"], "ok")
                    self.assertTrue(Path(run(*args)).is_file())
                    self.assertEqual(send.call_args.args[1]["voice_settings"]["speed"], 1.0)
                self.assertEqual(send.call_count, 5)

    def test_schema_types_and_pinned_comment_are_enforced(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'creative_pack.json'
            for update, message in (
                ({'schema': 99}, 'schema'),
                ({'narration_notes': {'speak_chapter_headings': 'false'}}, 'boolean'),
                ({'pinned_comment': '接着读《茶馆》和《围城》。'}, 'one related older work'),
            ):
                with self.subTest(message=message):
                    save(path, {**self.sample_pack(), **update})
                    with self.assertRaisesRegex(ValueError, message):
                        validate_creative_pack(path)

    def test_optional_screen_copy_is_validated_without_a_layout(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'creative_pack.json'
            pack = self.sample_pack()
            save(path, pack)
            self.assertTrue(validate_creative_pack(path)['ok'])

            good = {'top_line1': '字' * 15, 'top_line2': '问' * 15, 'bottom_tagline': '文' * 14}
            save(path, {**pack, 'screen_copy': good})
            self.assertTrue(validate_creative_pack(path)['ok'])
            for field, invalid in (
                ('top_line1', '字' * 16),
                ('top_line2', '问' * 16),
                ('bottom_tagline', '文' * 15),
                ('top_line1', '两\n行'),
                ('top_line2', '两\u2028行'),
                ('top_line1', ' 标题'),
                ('top_line2', '标题　'),
                ('bottom_tagline', ''),
                ('bottom_tagline', 123),
                ('bottom_tagline', None),
            ):
                with self.subTest(field=field, invalid=invalid):
                    save(path, {**pack, 'screen_copy': {**good, field: invalid}})
                    with self.assertRaisesRegex(ValueError, rf'screen_copy\.{field}'):
                        validate_creative_pack(path)
            save(path, {**pack, 'screen_copy': None})
            with self.assertRaisesRegex(ValueError, 'screen_copy must be a JSON object'):
                validate_creative_pack(path)
            incomplete = dict(good)
            del incomplete['bottom_tagline']
            save(path, {**pack, 'screen_copy': incomplete})
            with self.assertRaisesRegex(ValueError, r'screen_copy\.bottom_tagline'):
                validate_creative_pack(path)

    def test_chapter_name_limit(self):
        self.assertEqual(validate_chapters({'chapters': [{'title': '字' * 12}]})[0]['characters'], 12)
        with self.assertRaises(ValueError):
            validate_chapters({'chapters': [{'title': '字' * 12 + '？'}]})

    def titles(self):
        return dict(xiaohongshu='字' * 20, douyin='字' * 30,
                    weixin_channels='字' * 16, kuaishou='字' * 200)

    def test_exact_limits_and_unlimited_kuaishou(self):
        self.assertEqual([r['characters'] for r in validate_titles(self.titles())], [20, 30, 16, 200])

    def test_each_limited_platform_rejects_extra_punctuation(self):
        for key in ['xiaohongshu', 'douyin', 'weixin_channels']:
            with self.subTest(key=key):
                titles = self.titles()
                titles[key] += '？'
                with self.assertRaises(ValueError):
                    validate_titles(titles)

    def test_all_platforms_required(self):
        for key in self.titles():
            titles = self.titles()
            del titles[key]
            with self.assertRaises(ValueError):
                validate_titles(titles)

    def test_blank_or_multiline_rejected(self):
        for text in ['', '  ', '标题\n下一行']:
            titles = self.titles()
            titles['kuaishou'] = text
            with self.assertRaises(ValueError):
                validate_titles(titles)
