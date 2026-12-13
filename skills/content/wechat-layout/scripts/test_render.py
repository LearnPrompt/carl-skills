import importlib.util
import base64
import json
from io import BytesIO
from pathlib import Path
import tempfile
import unittest
import sys
from datetime import datetime, timezone
from unittest.mock import patch
from urllib.parse import unquote
from PIL import Image
from bs4 import BeautifulSoup

sys.path.insert(0, str(Path(__file__).parent))
spec = importlib.util.spec_from_file_location('renderer', Path(__file__).with_name('render.py'))
r = importlib.util.module_from_spec(spec)
spec.loader.exec_module(r)


class RenderTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        downloads = patch.object(r, 'DOWNLOADS_DIR', Path(directory.name) / '公众号手动上传素材')
        downloads.start()
        self.addCleanup(downloads.stop)

    def test_oversize_png_is_embedded_losslessly_without_modifying_original(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            note, media, out = root / 'note.md', root / 'media.json', root / 'out'
            original = root / 'image.png'
            Image.new('RGB', (1300, 1300), 'navy').save(original, compress_level=0)
            source = original.read_bytes()
            self.assertGreater(len(source), 5_000_000)
            note.write_text('![](image.png)', encoding='utf-8')
            media.write_text('[]', encoding='utf-8')
            result = r.render(note, media, out, 'oversize-image')
            self.assertEqual(original.read_bytes(), source)
            receipt, = result['image_optimization']
            self.assertEqual(receipt['status'], 'optimized')
            self.assertLessEqual(receipt['export_bytes'], 4_800_000)
            page = BeautifulSoup((out / '预览与复制.html').read_text(encoding='utf-8'), 'html.parser')
            payload = base64.b64decode(page.select_one('#article img')['src'].split(',', 1)[1])
            with Image.open(original) as before, Image.open(BytesIO(payload)) as after:
                self.assertEqual(after.size, before.size)
                self.assertEqual(after.tobytes(), before.tobytes())

    def test_large_copy_has_numbered_originals_and_preserves_column_layout(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name, color in [('first.png', 'navy'), ('second.png', 'orange')]:
                Image.new('RGB', (20, 20), color).save(root / name)
            badge = root / 'badge.jpg'
            Image.new('RGB', (40, 20), 'gray').save(badge)
            note, media, out = root / 'note.md', root / 'media.json', root / 'out'
            note.write_text(
                '正文\n\n<section class="wl-columns">\n\n'
                '<section class="wl-column">\n\n![](first.png)\n\n</section>\n\n'
                '<section class="wl-column">\n\n![](second.png)\n\n</section>\n\n'
                '</section>\n\n> [!tip] 提示语\n> 原提示语。',
                encoding='utf-8',
            )
            media.write_text('[]', encoding='utf-8')
            result = r.render(note, media, out, 'large-copy', author='测试作者', footer_badge=badge)
            self.assertIsNone(result['placeholder_copy_html_bytes'])
            self.assertFalse(r.DOWNLOADS_DIR.exists())
            with patch.object(r, 'COPY_LIMIT_BYTES', result['copy_html_bytes']):
                self.assertIsNone(r.render(note, media, out, 'large-copy', author='测试作者', footer_badge=badge)['placeholder_copy_html_bytes'])
            with patch.object(r, 'COPY_LIMIT_BYTES', result['copy_html_bytes'] - 1):
                result = r.render(note, media, out, 'large-copy', author='测试作者', footer_badge=badge)
            page = BeautifulSoup((out / '预览与复制.html').read_text(encoding='utf-8'), 'html.parser')
            self.assertIsNotNone(page.select_one('#copyPlaceholders'))
            template = page.select_one('#articlePlaceholders')
            self.assertFalse(template.select('img:not([data-wl-footer-badge])'))
            self.assertEqual(len(template.select('img[data-wl-footer-badge]')), 1)
            self.assertEqual(len(page.select('#article img:not([data-wl-footer-badge])')), 2)
            self.assertEqual(len(page.select('#article img[data-wl-footer-badge]')), 1)
            self.assertEqual([span.string for span in template.select('.wl-column .wl-image-placeholder')],
                             ['【图片 01】', '【图片 02】'])
            self.assertEqual(template.select_one('.note-callout-content p').string, '原提示语。')
            self.assertLess(result['placeholder_copy_html_bytes'], result['copy_html_bytes'])
            for row, original in zip(result['numbered_original_images'], ['first.png', 'second.png']):
                self.assertEqual(row['original_name'], original)
                self.assertEqual((r.DOWNLOADS_DIR / row['file']).read_bytes(), (root / original).read_bytes())

    def test_unreachable_image_target_keeps_original(self):
        with tempfile.TemporaryDirectory() as directory:
            original = Path(directory) / 'image.png'
            Image.new('RGB', (1300, 1300), 'navy').save(original, compress_level=0)
            source = original.read_bytes()
            with patch('image_size.TARGET_BYTES', 1):
                payload, receipt = r.optimize_image(source)
            self.assertEqual(payload, source)
            self.assertEqual(receipt['reason'], 'target_unreachable_losslessly')

    def test_long_image_card_preserves_all_images_and_inline_scroll_styles(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            for name, size, color in [('long.png', (20, 240), 'red'),
                                      ('tail.png', (20, 40), 'blue'),
                                      ('portrait.png', (20, 40), 'green')]:
                Image.new('RGB', size, color).save(root / name)
            note, media, out = root / 'note.md', root / 'media.json', root / 'out'
            note.write_text('前文\n\n<section class="wl-long-image">\n\n'
                            '![长图](long.png)\n\n![尾图](tail.png)\n\n</section>\n\n'
                            '后文\n\n![普通竖图](portrait.png)\n', encoding='utf-8')
            media.write_text('[]', encoding='utf-8')
            report = r.render(note, media, out, 'long-image-doc')
            self.assertEqual(report['images'], 3)
            self.assertEqual(report['long_image_groups'], 1)
            for filename in ('预览与复制.html', '公众号富文本.html'):
                with self.subTest(filename=filename):
                    page = BeautifulSoup((out / filename).read_text(encoding='utf-8'), 'html.parser')
                    article = page.select_one('.note-to-mp')
                    card = article.select_one('.wl-long-image')
                    self.assertEqual(len(card.select('.wl-long-image-title')), 1)
                    content = card.select_one('.wl-long-image-content')
                    self.assertEqual([img['alt'] for img in content.select('img')], ['长图', '尾图'])
                    self.assertIn('overflow-y:auto', content['style'])
                    self.assertIn('max-height:80vw', content['style'])
                    self.assertIn('height:420px', content['style'])
                    for img, name in zip(article.select('img'), ['long.png', 'tail.png', 'portrait.png']):
                        self.assertEqual(base64.b64decode(img['src'].split(',', 1)[1]), (root / name).read_bytes())
                        self.assertIn('height:auto', img['style'])
                    self.assertIsNone(article.select_one('img[alt="普通竖图"]').find_parent(class_='wl-long-image'))
                    self.assertIn('前文', article.get_text())
                    self.assertIn('后文', article.get_text())
                    self.assertNotIn('![', article.get_text())

    def test_prompt_ten_line_scroll_and_font_are_inline_in_both_exports(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            note, media, out = root / 'note.md', root / 'media.json', root / 'out'
            prompt = '没有手动换行的提示语。' * 120
            note.write_text(f'正文\n\n> [!tip] 提示语\n> {prompt}\n', encoding='utf-8')
            media.write_text('[]', encoding='utf-8')
            r.render(note, media, out, 'long-prompt')
            for filename in ('预览与复制.html', '公众号富文本.html'):
                with self.subTest(filename=filename):
                    page = BeautifulSoup((out / filename).read_text(encoding='utf-8'), 'html.parser')
                    title = page.select_one('.note-callout-title')
                    body = page.select_one('.note-callout-content')
                    self.assertEqual(title.get_text(), '提示语')
                    self.assertIn('font-size:16px', title['style'])
                    self.assertEqual(body.p.get_text(), prompt)
                    self.assertIn('font-size:15px', body.p['style'])
                    self.assertIn('line-height:30px', body.p['style'])
                    self.assertIn('max-height:300px', body['style'])
                    self.assertIn('box-sizing:content-box', body['style'])
                    self.assertIn('overflow-y:auto', body['style'])

    def test_utf8_export_under_non_utf8_default_encoding(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            note, media, out = root / 'note.md', root / 'media.json', root / 'out'
            note.write_text('---\n标题: 中文标题📝\n---\n正文与提示词📝\n', encoding='utf-8')
            media.write_text('[]', encoding='utf-8')
            original_open = Path.open

            def legacy_encoding_open(path, mode='r', buffering=-1, encoding=None, errors=None, newline=None):
                if 'b' not in mode and encoding is None:
                    encoding = 'cp1252'
                return original_open(path, mode, buffering, encoding, errors, newline)

            with patch.object(Path, 'open', legacy_encoding_open):
                r.render(note, media, out, '中文来源')
                r.render(note, media, out, '中文来源')
            for filename in ('预览与复制.html', '公众号富文本.html'):
                self.assertIn('正文与提示词📝', (out / filename).read_bytes().decode('utf-8'))
            manifest = json.loads((out / '上传素材清单.json').read_bytes().decode('utf-8'))
            self.assertEqual(manifest['source_id'], '中文来源')

    def test_batch_time_uses_taipei_date_rollover(self):
        class FixedClock:
            @staticmethod
            def now(tz):
                return datetime(2026, 11, 10, 18, 20, 30, tzinfo=timezone.utc).astimezone(tz)

        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            note, media, out = root / 'note.md', root / 'media.json', root / 'out'
            note.write_text('正文', encoding='utf-8')
            media.write_text('[]', encoding='utf-8')
            with patch.object(r, 'datetime', FixedClock):
                r.render(note, media, out, 'doc')
            manifest = json.loads((out / '上传素材清单.json').read_text(encoding='utf-8'))
            self.assertEqual(manifest['batch_code'], '20261111-022030')
            self.assertEqual(manifest['timezone'], 'Asia/Taipei')

    def test_windows_incompatible_original_name_stops_without_renaming(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            source = root / 'source.mp4'
            source.write_bytes(b'unchanged original')
            note, media = root / 'note.md', root / 'media.json'
            for index, name in enumerate(('演示"原名".mp4', '演示?.mp4', '演示.mp4 ', '演示\x01.mp4')):
                with self.subTest(name=name):
                    out = root / f'out{index}'
                    note.write_text(f'> 【视频 01｜{name}】', encoding='utf-8')
                    media.write_text(json.dumps([{'index': 1, 'kind': 'video', 'path': str(source), 'original_name': name}]), encoding='utf-8')
                    with patch.object(r.sys, 'platform', 'win32'), self.assertRaisesRegex(ValueError, 'Windows'):
                        r.render(note, media, out, 'doc')
                    self.assertFalse((out / '手动上传素材').exists())
                    self.assertFalse((out / '上传素材清单.json').exists())
                    self.assertEqual(source.read_bytes(), b'unchanged original')

    def test_transcription_spaces_preserve_english_and_media_names(self):
        self.assertEqual(r.clean_spacing('用 GPT 6.2 Sol 做 3D 动画，持续 8 秒'), '用GPT6.2Sol做3D动画，持续8秒')
        self.assertEqual(r.clean_spacing('from above at three-quarters 呈现'), 'from above at three-quarters呈现')
        self.assertEqual(r.clean_spacing('【视频 01｜my video 02.mp4】'), '【视频 01｜my video 02.mp4】')
        self.assertEqual(r.clean_spacing('跟 example .ai 画风一样'), '跟example.ai画风一样')
        self.assertEqual(r.clean_spacing('my video 02.mp4'), 'my video 02.mp4')
        self.assertEqual(r.clean_spacing('make a dynamic 15-second motion graphics video'), 'make a dynamic 15-second motion graphics video')

    def test_embedded_images_order_filename_and_idempotency(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            Image.new('RGB', (4, 4), 'red').save(root / 'photo.png')
            video = root / 'source.mp4'
            video.write_bytes(b'unchanged fixture bytes')
            note = root / 'note.md'
            note.write_text('---\n标题: 示例\n---\n正文\n\n![图](photo.png)\n\n> [!tip] 原提示语\n> 保留提示词\n\n> 【视频 01｜原始01 &测试.mp4】\n', encoding="utf-8")
            media = root / 'media.json'
            media.write_text(json.dumps([{'index': 1, 'kind': 'video', 'path': str(video), 'original_name': '原始01 &测试.mp4'}]), encoding="utf-8")
            out = root / 'out'
            result = r.render(note, media, out, 'doc1')
            manifest = (out / '上传素材清单.json').read_bytes()
            r.render(note, media, out, 'doc1')
            self.assertEqual(manifest, (out / '上传素材清单.json').read_bytes())
            page = BeautifulSoup((out / '预览与复制.html').read_text(encoding="utf-8"), 'html.parser')
            self.assertEqual(result['images'], 1)
            self.assertEqual(result['prompt_cards'], 1)
            self.assertTrue(page.select_one('#article img')['src'].startswith('data:image/png;base64,'))
            link = page.select_one('#materials a[download]')
            target = out / unquote(link['href'])
            self.assertEqual(target.name, link['download'])
            self.assertTrue(target.name.startswith('01-原始01 &测试-'))
            self.assertEqual(target.read_bytes(), video.read_bytes())
            self.assertEqual((r.DOWNLOADS_DIR / target.name).read_bytes(), video.read_bytes())
            self.assertEqual(result['downloaded_videos'][0]['file'], str(r.DOWNLOADS_DIR / target.name))
            self.assertFalse(page.select('#article video'))
            with self.assertRaises(ValueError):
                r.render(note, media, out, 'other-doc')
            video.write_bytes(b'changed fixture bytes')
            with self.assertRaises(ValueError):
                r.render(note, media, out, 'doc1')

    def test_approved_gif_and_untrusted_html(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            gif = root / 'animation.gif'
            Image.new('RGB', (4, 4), 'red').save(gif, save_all=True, append_images=[Image.new('RGB', (4, 4), 'blue')], duration=100, loop=0)
            video = root / 'original.mp4'
            video.write_bytes(b'keep original')
            note = root / 'note.md'
            note.write_text('> 【视频 01｜demo.mp4】\n\n<script>alert(1)</script>\n<video src="https://example.com/test.mp4"></video>\n<a href="https://example.com" ping="https://example.com/track">link</a>', encoding="utf-8")
            media = root / 'media.json'
            media.write_text(json.dumps([{'index': 1, 'kind': 'video', 'path': str(video), 'original_name': 'demo.mp4', 'gif_path': str(gif), 'gif_approved': True}]), encoding="utf-8")
            out = root / 'out'
            result = r.render(note, media, out, 'doc')
            page = BeautifulSoup((out / '预览与复制.html').read_text(encoding="utf-8"), 'html.parser')
            self.assertEqual(result['gifs'], 1)
            self.assertTrue(page.select_one('#article img')['src'].startswith('data:image/gif;base64,'))
            self.assertFalse(page.select('#article script'))
            self.assertFalse(page.select('#article video, #article [ping]'))
            rich = BeautifulSoup((out / '公众号富文本.html').read_text(encoding="utf-8"), 'html.parser')
            self.assertIn("connect-src 'none'", rich.select_one('meta[http-equiv]')['content'])
            self.assertEqual((out / '原视频/01-demo.mp4').read_bytes(), video.read_bytes())
            download = next(r.DOWNLOADS_DIR.iterdir())
            self.assertTrue(download.name.startswith('01-demo-'))
            self.assertEqual(download.suffix, '.mp4')
            self.assertEqual(download.read_bytes(), video.read_bytes())

    def test_default_has_no_hardcoded_footer_and_optional_author_works(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            note, media, out_default, out_custom = root / 'note.md', root / 'media.json', root / 'out1', root / 'out2'
            note.write_text('第一行开场。\n\n第二段正常正文。\n', encoding='utf-8')
            media.write_text('[]', encoding='utf-8')
            r.render(note, media, out_default, 'no-footer')
            page1 = BeautifulSoup((out_default / '预览与复制.html').read_text(encoding='utf-8'), 'html.parser')
            self.assertIsNone(page1.select_one('.wl-footer'))
            body_ps = [p for p in page1.select_one('.note-to-mp').find_all('p', recursive=False)]
            self.assertIn('margin:0 8px 16px', body_ps[0]['style'])
            self.assertIn('line-height:1em', body_ps[0]['style'])
            self.assertIn('line-height:2', body_ps[1]['style'])

            r.render(note, media, out_custom, 'with-footer', author='小明')
            page2 = BeautifulSoup((out_custom / '预览与复制.html').read_text(encoding='utf-8'), 'html.parser')
            footer = page2.select_one('.wl-footer')
            self.assertIsNotNone(footer)
            self.assertEqual(footer.select_one('.wl-footer-author').get_text(), '@ 作者 / 小明')
            self.assertIn('margin:10px 8px', footer.select_one('.wl-footer-divider')['style'])

    def test_existing_author_signature_does_not_duplicate_footer(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            note, media, out = root / 'note.md', root / 'media.json', root / 'out'
            note.write_text('第一段。\n\n@ 作者 / 小明\n', encoding='utf-8')
            media.write_text('[]', encoding='utf-8')
            r.render(note, media, out, 'no-dup-footer', author='小明')
            page = BeautifulSoup((out / '预览与复制.html').read_text(encoding='utf-8'), 'html.parser')
            self.assertEqual(len(page.select('.wl-footer')), 0)

    def test_headings_unified_black_bg_white_text(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            note, media, out = root / 'note.md', root / 'media.json', root / 'out'
            note.write_text('开场白。\n\n# 一级标题\n\n## 二级标题\n\n### 三级标题\n', encoding='utf-8')
            media.write_text('[]', encoding='utf-8')
            r.render(note, media, out, 'heading-check')
            page = BeautifulSoup((out / '预览与复制.html').read_text(encoding='utf-8'), 'html.parser')
            badges = page.select('.note-to-mp .wl-heading-badge')
            self.assertEqual([b.get_text() for b in badges], ['一级标题', '二级标题', '三级标题'])
            for b in badges:
                self.assertIn('font-size:17px', b['style'])
                self.assertIn('background:#000', b['style'])
                self.assertIn('color:#fff', b['style'])

    def test_prompt_callout_preserves_line_breaks_for_plain_and_fenced_code(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            note, media, out = root / 'note.md', root / 'media.json', root / 'out'
            note.write_text(
                '正文\n\n'
                '> [!tip] 代码框提示语\n'
                '> ```text\n'
                '> 第一行规则\n'
                '> - 子项一\n'
                '> - 子项二\n'
                '>\n'
                '> 第二段规则\n'
                '> ```\n\n'
                '> [!tip] 普通多行提示语\n'
                '> 行一\n'
                '> 行二\n'
                '>\n'
                '> 行三\n',
                encoding='utf-8',
            )
            media.write_text('[]', encoding='utf-8')
            r.render(note, media, out, 'prompt-newlines')
            page = BeautifulSoup((out / '公众号富文本.html').read_text(encoding='utf-8'), 'html.parser')
            cards = page.select('.note-callout-content')
            self.assertEqual(len(cards), 2)
            fenced_ps = cards[0].find_all('p')
            self.assertEqual([p.get_text() for p in fenced_ps], ['第一行规则', '- 子项一', '- 子项二', '', '第二段规则'])
            self.assertIsNotNone(fenced_ps[3].find('br'))
            self.assertTrue(len(cards[1].find_all('br')) >= 2)

    def test_external_links_obfuscated_without_breaking_wechat_or_filenames(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            note, media, out = root / 'note.md', root / 'media.json', root / 'out'
            note.write_text(
                '项目地址：https://github.com/LearnPrompt/carl-skills。\n\n'
                '也可以看 [开源仓库](https://github.com/openai/whisper) 和 '
                '[https://docs.openai.com/api](https://docs.openai.com/api)。\n\n'
                '语音断开的 github . com/owner/repo 和裸域名 huggingface.co/models 也要处理，'
                '括号里的 (https://example.com/path/file.pdf) 保留路径后缀。\n\n'
                '行内代码 `https://github.com/foo/bar` 要处理，但 `app.run()`、render.py、hi@example.com 保持原样。\n\n'
                '公众号内链 [往期文章](https://mp.weixin.qq.com/s/demo123) 保留。\n',
                encoding='utf-8',
            )
            media.write_text('[]', encoding='utf-8')
            report = r.render(note, media, out, 'external-links')
            self.assertGreaterEqual(report['external_links_obfuscated'], 6)
            for filename in ('预览与复制.html', '公众号富文本.html'):
                with self.subTest(filename=filename):
                    page = BeautifulSoup((out / filename).read_text(encoding='utf-8'), 'html.parser')
                    article = page.select_one('.note-to-mp')
                    text = article.get_text()
                    self.assertIn('github点com/LearnPrompt/carl-skills。', text)
                    self.assertIn('开源仓库（github点com/openai/whisper）', text)
                    self.assertIn('docs点openai点com/api', text)
                    self.assertNotIn('docs点openai点com/api（', text)
                    self.assertIn('github点com/owner/repo', text)
                    self.assertIn('huggingface点co/models', text)
                    self.assertIn('(example点com/path/file.pdf)', text)
                    self.assertIn('github点com/foo/bar', text)
                    self.assertIn('app.run()', text)
                    self.assertIn('render.py', text)
                    self.assertIn('hi@example.com', text)
                    self.assertIsNotNone(article.select_one('a[href="https://mp.weixin.qq.com/s/demo123"]'))


if __name__ == '__main__':
    unittest.main()
