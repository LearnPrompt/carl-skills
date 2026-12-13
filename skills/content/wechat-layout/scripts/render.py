"""Render prepared local Markdown and ordered media into an offline WeChat copy page."""
import argparse
import base64
import csv
from copy import copy
from datetime import datetime, timedelta, timezone
import hashlib
import html
import json
import mimetypes
from pathlib import Path
import re
import shutil
import subprocess
import sys
from urllib.parse import quote, unquote, unquote_to_bytes

import markdown
from markdown.extensions import Extension
from markdown.inlinepatterns import SimpleTagInlineProcessor
from bs4 import BeautifulSoup
import yaml
from spacing import clean_spacing, normalize_dom
from image_size import optimize_image

ASSETS = Path(__file__).resolve().parents[1] / 'assets'
DOWNLOADS_DIR = Path.home() / 'Downloads' / '公众号手动上传素材'
COPY_LIMIT_BYTES = 10_000_000
WECHAT_INTERNAL_HOSTS = ('mp.weixin.qq.com',)
EXTERNAL_URL_RE = re.compile(
    r'(?P<scheme>https?://)(?P<host>[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+)'
    r'(?P<rest>(?::\d+)?(?:/[^\s<>"\'\u3400-\u9fff，。；：！？（）【】《》]*)?)',
    re.I,
)
COMMON_TLDS = (
    'com|cn|net|org|io|ai|dev|app|co|me|cc|gg|xyz|top|info|edu|gov|tech|site|'
    'online|news|tv|uk|jp|de|fr|ca|au|hk|tw|sg|so|to|ly|sh|page|wiki|cloud|pro'
)
BARE_DOMAIN_RE = re.compile(
    rf'(?<![A-Za-z0-9_@/.])(?P<host>(?:[A-Za-z0-9-]+\.)+(?:{COMMON_TLDS}))'
    r'(?P<rest>(?::\d+)?(?:/[^\s<>"\'\u3400-\u9fff，。；：！？（）【】《》]*)?)'
    r'(?![A-Za-z0-9_.-])',
    re.I,
)
GITHUB_BARE_RE = re.compile(
    r'(?<![A-Za-z0-9_@/.])(?P<host>(?:[A-Za-z0-9-]+\.)*github\.com)'
    r'(?P<rest>(?::\d+)?(?:/[^\s<>"\'\u3400-\u9fff，。；：！？（）【】《》]*)?)'
    r'(?![A-Za-z0-9_.-])',
    re.I,
)


def _split_trailing_punct(rest):
    trailing = ''
    while rest and rest[-1] in '.,;:!?)]}':
        if rest[-1] == ')' and rest.count('(') >= rest.count(')'):
            break
        if rest[-1] == ']' and rest.count('[') >= rest.count(']'):
            break
        if rest[-1] == '}' and rest.count('{') >= rest.count('}'):
            break
        trailing = rest[-1] + trailing
        rest = rest[:-1]
    return rest, trailing


def obfuscate_url(raw_url):
    match = EXTERNAL_URL_RE.fullmatch(raw_url.strip())
    if not match:
        return None
    host = match.group('host')
    if host.lower() in WECHAT_INTERNAL_HOSTS:
        return None
    rest, trailing = _split_trailing_punct(match.group('rest') or '')
    return host.replace('.', '点') + rest + trailing


def obfuscate_text_urls(text, allow_bare_domains=True, counter=None):
    if re.search(r'【(?:视频|音频) \d+｜', text):
        return text

    def replace_match(match):
        host = match.group('host')
        if host.lower() in WECHAT_INTERNAL_HOSTS:
            return match.group(0)
        rest, trailing = _split_trailing_punct(match.group('rest') or '')
        if counter is not None:
            counter.append(match.group(0))
        return host.replace('.', '点') + rest + trailing

    text = EXTERNAL_URL_RE.sub(replace_match, text)
    if allow_bare_domains:
        text = BARE_DOMAIN_RE.sub(replace_match, text)
    else:
        text = GITHUB_BARE_RE.sub(replace_match, text)
    return text


def obfuscate_external_links(soup):
    root = soup.select_one('.note-to-mp')
    if not root:
        return []
    changes = []
    for anchor in list(root.find_all('a')):
        href = (anchor.get('href') or '').strip()
        obfuscated = obfuscate_url(href)
        if not obfuscated:
            continue
        label = anchor.get_text().strip()
        normalized_href = re.sub(r'^https?://', '', href, flags=re.I).rstrip('/')
        normalized_label = re.sub(r'^https?://', '', label, flags=re.I).rstrip('/')
        if not label or normalized_label.lower() == normalized_href.lower():
            replacement = obfuscated
        else:
            obfuscated_label = obfuscate_text_urls(label, allow_bare_domains=True)
            if obfuscated.rstrip('/') in obfuscated_label:
                replacement = obfuscated_label
            else:
                replacement = f'{obfuscated_label}（{obfuscated}）'
        anchor.replace_with(replacement)
        changes.append({'kind': 'anchor', 'before': href, 'after': replacement})
    for node in list(root.find_all(string=True)):
        if any(parent.name in ('script', 'style') for parent in node.parents):
            continue
        in_code = any(parent.name in ('code', 'pre') for parent in node.parents)
        old = str(node)
        matched = []
        new = obfuscate_text_urls(old, allow_bare_domains=not in_code, counter=matched)
        if old != new:
            node.replace_with(new)
            for item in matched:
                changes.append({'kind': 'text', 'before': item, 'after': new})
    return changes


def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest() if hasattr(hashlib, 'file_digest') else hashlib.sha256(f.read()).hexdigest()


def copy_checked(src, dest):
    sha = digest(src)
    if dest.exists():
        if digest(dest) != sha:
            raise ValueError(f'文件内容冲突，保留现有文件: {dest}')
    else:
        dest.parent.mkdir(parents=True, exist_ok=True)
        if sys.platform != 'darwin' or subprocess.run(['cp', '-c', str(src), str(dest)], capture_output=True).returncode:
            shutil.copy2(src, dest)
    assert digest(dest) == sha
    return sha


class StrikeExtension(Extension):
    def extendMarkdown(self, parser):
        parser.inlinePatterns.register(SimpleTagInlineProcessor(r'(~~)(.+?)(~~)', 'del'), 'strike', 175)


def md(text):
    return markdown.markdown(text, extensions=['extra', 'sane_lists', StrikeExtension()])


def render_callout_content(content):
    """Preserve every line break and blank line inside prompt cards (including fenced code blocks)."""
    text = content.replace('\r\n', '\n').replace('\r', '\n').strip('\n')
    if not text:
        return ''
    fence = re.match(r'\A```[^\n]*\n(.*?)\n?```\s*\Z', text, re.S)
    if fence:
        lines = fence.group(1).split('\n')
        parts = []
        for line in lines:
            if not line.strip():
                parts.append('<p><br/></p>')
            else:
                escaped = html.escape(line)
                escaped = re.sub(r'^( +)', lambda m: '&nbsp;' * len(m.group(1)), escaped)
                parts.append(f'<p>{escaped}</p>')
        return ''.join(parts)
    blocks = re.split(r'\n\s*\n', text)
    rendered = []
    for index, block in enumerate(blocks):
        if index > 0:
            rendered.append('<p><br/></p>')
        rendered.append(markdown.markdown(block, extensions=['extra', 'sane_lists', 'nl2br', StrikeExtension()]))
    return ''.join(rendered)


def merge_inline_style(existing, addition):
    declarations = []
    for chunk in (existing or '', addition or ''):
        for item in chunk.split(';'):
            if ':' not in item:
                continue
            prop, val = item.split(':', 1)
            prop, val = prop.strip().lower(), val.strip()
            if not prop or not val:
                continue
            if prop == 'margin':
                declarations = [(k, v) for k, v in declarations if k not in ('margin', 'margin-top', 'margin-right', 'margin-bottom', 'margin-left')]
            elif prop == 'padding':
                declarations = [(k, v) for k, v in declarations if k not in ('padding', 'padding-top', 'padding-right', 'padding-bottom', 'padding-left')]
            elif prop == 'border':
                declarations = [(k, v) for k, v in declarations if not k.startswith('border')]
            else:
                declarations = [(k, v) for k, v in declarations if k != prop]
            declarations.append((prop, val))
    return ';'.join(f'{k}:{v}' for k, v in declarations)


def append_optional_footer(soup, author=None, badge_path=None):
    """Append an optional author sign-off footer when author is explicitly configured."""
    if not author:
        return
    root = soup.select_one('.note-to-mp')
    if not root or root.select_one('.wl-footer'):
        return
    compact_text = re.sub(r'\s+', '', root.get_text())
    author_compact = re.sub(r'\s+', '', author)
    if f'@作者/{author_compact}' in compact_text:
        return
    badge_html = ''
    if badge_path:
        bp = Path(badge_path).resolve()
        mime = mimetypes.guess_type(bp.name)[0] or 'image/jpeg'
        badge_uri = f'data:{mime};base64,' + base64.b64encode(bp.read_bytes()).decode()
        badge_html = (
            '<figure class="wl-footer-badge">'
            f'<img alt="{html.escape(bp.stem, quote=True)}" data-wl-footer-badge="1" src="{badge_uri}"/>'
            '</figure>'
        )
    footer = BeautifulSoup(
        '<section class="wl-footer">'
        f'<p class="wl-footer-author">@ 作者 / {html.escape(author)}</p>'
        '<hr class="wl-footer-divider"/>'
        '<section class="wl-footer-copy">'
        '<p class="wl-footer-lead">最后，感谢你看到这里👏</p>'
        '<p class="wl-footer-lead">如果喜欢这篇文章，不妨顺手</p>'
        '<p class="wl-footer-lead"><em class="wl-footer-highlight">点赞｜在看｜转发｜评论 📣</em></p>'
        '<p class="wl-footer-note">想第一时间收到更新，可以加个星标🌟</p>'
        '<p class="wl-footer-note">如果你有更好玩的用法，欢迎留言交流🤝</p>'
        '</section>'
        + badge_html +
        '</section>',
        'html.parser',
    )
    root.append(footer.section)


def render(note, media_path, out, source_id, author=None, footer_badge=None):
    note, out = note.resolve(), out.resolve()
    text = note.read_text(encoding="utf-8")
    front = re.match(r'\A---\s*\n(.*?)\n---\s*\n', text, re.S)
    props = yaml.safe_load(front[1]) or {} if front else {}
    body = text[front.end():] if front else text
    title = clean_spacing(str(props.get('标题', props.get('title', note.stem))))

    resolved_author = author
    if not resolved_author and props.get('显示结尾') is True:
        resolved_author = str(props.get('作者', props.get('author', ''))).strip() or None

    out.mkdir(parents=True, exist_ok=True)
    manifest_file = out / '上传素材清单.json'
    previous = json.loads(manifest_file.read_text(encoding="utf-8")) if manifest_file.exists() else {}
    if previous and previous.get('source_id') != source_id:
        raise ValueError('输出目录属于其他来源，请为新文章使用新目录')
    batch = previous.get('batch_code') or datetime.now(timezone(timedelta(hours=8), 'Asia/Taipei')).strftime('%Y%m%d-%H%M%S')
    media = json.loads(media_path.read_text(encoding="utf-8"))
    assert [m['index'] for m in media] == list(range(1, len(media) + 1)), '按正文顺序连续编号'
    placeholders = re.findall(r'【(视频|音频) (\d+)｜([^\n】]+)】', body)
    expected = [('视频' if m['kind'] == 'video' else '音频', f'{m["index"]:02d}', m['original_name']) for m in media]
    assert placeholders == expected, '正文音视频占位顺序或数量与素材清单不一致'
    rows, copies, download_copies = [], [], []
    for item in media:
        index = item['index']
        kind = item['kind']
        assert kind in ('video', 'audio')
        name = item['original_name']
        assert name and name == Path(name).name and not any(c in name for c in '\\/:\x00\n\r'), '使用合法原始文件名'
        if sys.platform == 'win32' and (any(c in name for c in '<>"|?*')
                or any(ord(c) < 32 for c in name) or name.endswith((' ', '.'))):
            raise ValueError('原始文件名含 Windows 不支持的字符，已停止导出并保留原名；请在兼容系统处理或明确确认命名映射')
        src = Path(item['path']).resolve()
        original_sha = digest(src)
        selected = src
        if item.get('gif_path'):
            assert kind == 'video' and item.get('gif_approved') is True, 'GIF需要先验收'
            selected = Path(item['gif_path']).resolve()
            assert selected.suffix.lower() == '.gif'
            copies.append((src, out / '原视频' / f'{index:02d}-{name}'))
        filename = f'{index:02d}-{Path(name).stem}-{batch}{selected.suffix}'
        dest = out / '手动上传素材' / filename
        sha = digest(selected)
        copies.append((selected, dest))
        if kind == 'video':
            original_filename = f'{index:02d}-{Path(name).stem}-{batch}{Path(name).suffix}'
            download_copies.append((src, DOWNLOADS_DIR / original_filename))
        label = '视频' if kind == 'video' else '音频'
        placeholder = f'【{label} {index:02d}｜{name}】'
        assert body.count(placeholder) == 1, f'占位缺失或重复: {placeholder}'
        if selected.suffix.lower() == '.gif':
            pattern = r'^> ?' + re.escape(placeholder) + r'\s*$'
            assert len(re.findall(pattern, body, re.M)) == 1, 'GIF占位必须是单独的引用行'
            body = re.sub(pattern, lambda _: f'![动图{index:02d}]({quote(str(selected))})\n', body, flags=re.M)
        rows.append({'index': index, 'kind': kind, 'upload_file': filename, 'original_name': name,
                     'sha256': sha, 'original_sha256': original_sha, 'bytes': selected.stat().st_size,
                     'gif': selected.suffix.lower() == '.gif'})
    if previous and previous.get('files') != rows:
        raise ValueError('本批素材清单已变化，请使用新批次目录，避免混入旧素材')
    upload_dir = out / '手动上传素材'
    wanted = {row['upload_file'] for row in rows}
    if upload_dir.exists() and {p.name for p in upload_dir.iterdir()} - wanted:
        raise ValueError('上传目录有清单外文件，请先核对或改用新批次目录')

    def callout(match):
        lines = match[0].splitlines()
        heading = re.sub(r'^> \[!(?:tip|abstract)\][+-]?\s*', '', lines[0], flags=re.I) or '提示词'
        content = '\n'.join(re.sub(r'^> ?', '', line) for line in lines[1:])
        return '<section class="note-callout-abstract"><section class="note-callout-title-wrap"><span class="note-callout-title">' + html.escape(heading) + '</span></section><section class="note-callout-body"><section class="note-callout-content">' + render_callout_content(content) + '</section></section></section>\n'

    body = re.sub(r'^> \[!(?:tip|abstract)\][^\n]*(?:\n>[^\n]*)*', callout, body, flags=re.M | re.I)
    body = re.sub(r'(<section class="wl-(?:columns|column|long-image)")>', r'\1 markdown="1">', body)
    soup = BeautifulSoup('<section class="note-to-mp">' + md(body) + '</section>', 'html.parser')

    for card in soup.select('section.wl-long-image'):
        content = soup.new_tag('section', attrs={'class': 'wl-long-image-content'})
        for child in list(card.contents):
            content.append(child.extract())
        label = soup.new_tag('section', attrs={'class': 'wl-long-image-title'})
        label.string = '↕️ 滑动查看长图'
        card.append(label)
        card.append(content)

    spacing_changes = normalize_dom(soup)
    external_link_changes = obfuscate_external_links(soup)
    for node in soup.select('script,iframe,object,embed,form,style,link,meta,base,video,audio,source,track'):
        node.decompose()
    for node in soup.find_all(True):
        for attr in list(node.attrs):
            if attr.lower().startswith('on') or attr.lower() in ('srcset', 'srcdoc', 'style', 'ping', 'background'):
                del node[attr]
            elif attr.lower() == 'src' and node.name != 'img':
                del node[attr]
        if node.has_attr('href') and re.match(r'\s*(javascript|data):', node['href'], re.I):
            del node['href']
    for heading in soup.select('.note-to-mp h1, .note-to-mp h2, .note-to-mp h3, .note-to-mp h4, .note-to-mp h5, .note-to-mp h6'):
        if not heading.select_one('.wl-heading-badge'):
            badge = soup.new_tag('span', attrs={'class': 'wl-heading-badge'})
            for child in list(heading.contents):
                badge.append(child.extract())
            heading.append(badge)

    append_optional_footer(soup, author=resolved_author, badge_path=footer_badge)

    css = re.sub(r'/\*.*?\*/', '', (ASSETS / 'style.css').read_text(encoding="utf-8"), flags=re.S)
    for selector, decl in re.findall(r'([^{}]+)\{([^{}]+)\}', css):
        for node in soup.select(selector.strip()):
            node['style'] = merge_inline_style(node.get('style', ''), decl.strip().replace('\n', ''))

    image_sources = []
    image_optimization = []
    for img in soup.find_all('img'):
        if img.has_attr('data-wl-footer-badge'):
            continue
        src = img['src']
        if src.startswith('data:image/'):
            image_sources.append(src)
            continue
        if re.match(r'^[a-zA-Z]+:', src):
            raise ValueError('图片必须先下载到本地: ' + src)
        path = (note.parent / unquote(src)).resolve()
        mime = mimetypes.guess_type(path.name)[0]
        assert mime in ('image/png', 'image/jpeg', 'image/gif', 'image/webp'), f'不支持的图片类型: {path}'
        payload, optimization = optimize_image(path.read_bytes())
        if optimization:
            image_optimization.append({'image': len(image_sources) + 1, 'name': path.name, **optimization})
        img['src'] = f'data:{mime};base64,' + base64.b64encode(payload).decode()
        image_sources.append(path)
    image_count = len(image_sources)
    rich = str(soup)
    copy_bytes = len(rich.encode('utf-8'))
    placeholder_bytes = None
    numbered_images = []
    use_placeholders = copy_bytes > COPY_LIMIT_BYTES and image_count > 0
    page = BeautifulSoup((ASSETS / 'page.html').read_text(encoding="utf-8"), 'html.parser')
    page.title.string = title + ' · 公众号排版'
    page.select_one('h1').string = title
    page.select_one('.hint').string = f'{image_count} 张正文图片已内嵌。点击复制正文，到公众号粘贴后检查图片。媒体按编号手动插入；本页不会上传素材。'
    page.select_one('#article').append(soup.section)
    if use_placeholders:
        placeholder_body = copy(page.select_one('#article .note-to-mp'))
        body_imgs = [img for img in placeholder_body.find_all('img') if not img.has_attr('data-wl-footer-badge')]
        for index, img in enumerate(body_imgs, 1):
            label = page.new_tag('span', attrs={'class': 'wl-image-placeholder'})
            label['style'] = ('display:block;margin:16px 8px;font-size:16px;line-height:2;'
                              'color:#000;text-align:center;')
            label.string = f'【图片 {index:02d}】'
            img.replace_with(label)
        placeholder_bytes = len(str(placeholder_body).encode('utf-8'))
        template = page.new_tag('template', id='articlePlaceholders')
        template.append(placeholder_body)
        page.body.append(template)
        button = page.new_tag('button', id='copyPlaceholders', type='button')
        button['class'] = 'primary'
        button.string = '复制正文（图片占位）'
        full_copy = page.select_one('#copy')
        del full_copy['class']
        full_copy.insert_before(button)
        page.select_one('.hint').string = (
            f'含图正文约 {copy_bytes / 1_000_000:.1f} MB。公众号请用「复制正文（图片占位）」，'
            f'再从「下载/公众号手动上传素材」按编号插入 {image_count} 张原图。'
        )
    page.footer['id'] = 'materials'
    page.footer.append(BeautifulSoup('<strong>手动上传素材</strong><p>文件名：序号-原名-批次时间码。原文修改后需重新导出网页。</p>', 'html.parser'))
    for row in rows:
        filename = row['upload_file']
        url = '手动上传素材/' + quote(filename)
        tag = 'img' if row['gif'] else row['kind']
        player = '<p>GIF 已嵌入正文。</p>' if row['gif'] else f'<{tag} controls preload="none" src="{url}"></{tag}>'
        page.footer.append(BeautifulSoup('<details class="video-item"><summary>' + html.escape(filename) + '</summary>' + player + '<p><a download="' + html.escape(filename, quote=True) + '" href="' + url + '">保存素材</a></p></details>', 'html.parser'))
    link = page.new_tag('a', href='#materials')
    link.string = '素材上传清单 ↓'
    page.select_one('.tools').append(link)
    script = page.new_tag('script')
    script.string = (ASSETS / 'copy.js').read_text(encoding="utf-8").replace('__TITLE_JSON__', json.dumps(title, ensure_ascii=False).replace('<', '\\u003c'))
    page.body.append(script)
    csp = page.new_tag('meta')
    csp['http-equiv'] = 'Content-Security-Policy'
    csp['content'] = "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; media-src 'self'; connect-src 'none'; base-uri 'none'; form-action 'none'"
    page.head.insert(1, csp)
    manifest_file.write_text(json.dumps({'source_id': source_id, 'batch_code': batch, 'timezone': 'Asia/Taipei', 'files': rows}, ensure_ascii=False, indent=2), encoding="utf-8")
    for src, dest in copies:
        copy_checked(src, dest)
    (out / '预览与复制.html').write_text(str(page), encoding="utf-8")
    (out / '公众号富文本.html').write_text('<!doctype html><meta charset="utf-8">' + str(csp) + '<meta name="viewport" content="width=device-width,initial-scale=1"><main style="max-width:677px;margin:auto">' + rich + '</main>', encoding="utf-8")
    with (out / '上传顺序.csv').open('w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f)
        w.writerow(['正文编号', '上传文件', '原名', 'SHA256'])
        for row in rows:
            w.writerow([f'{row["index"]:02d}', row['upload_file'], row['original_name'], row['sha256']])
    downloaded_videos = [
        {'file': str(dest), 'sha256': copy_checked(src, dest)}
        for src, dest in download_copies
    ]
    if use_placeholders:
        DOWNLOADS_DIR.mkdir(parents=True, exist_ok=True)
        for index, source in enumerate(image_sources, 1):
            if isinstance(source, Path):
                filename = f'图片{index:02d}-{batch}{source.suffix}'
                sha = copy_checked(source, DOWNLOADS_DIR / filename)
                original_name = source.name
            else:
                header, encoded = source.split(',', 1)
                mime = header[5:].split(';', 1)[0]
                extension = {'image/jpeg': '.jpg', 'image/png': '.png',
                             'image/gif': '.gif', 'image/webp': '.webp'}.get(mime)
                if not extension:
                    raise ValueError(f'不支持的占位原图格式: {mime}')
                raw = unquote_to_bytes(encoded)
                payload = base64.b64decode(raw) if header.endswith(';base64') else raw
                filename = f'图片{index:02d}-{batch}{extension}'
                destination = DOWNLOADS_DIR / filename
                sha = hashlib.sha256(payload).hexdigest()
                if not destination.exists():
                    with destination.open('xb') as file:
                        file.write(payload)
                if digest(destination) != sha:
                    raise ValueError(f'文件内容冲突，保留现有文件: {destination}')
                original_name = None
            numbered_images.append({'index': index, 'original_name': original_name,
                                    'file': filename, 'sha256': sha})
    report = {'image_optimization': image_optimization, 'downloaded_videos': downloaded_videos,
              'copy_html_bytes': copy_bytes, 'placeholder_copy_html_bytes': placeholder_bytes,
              'numbered_original_images': numbered_images,
              'external_links_obfuscated': len(external_link_changes),
              'source_sha256': digest(note), 'images': image_count, 'media': len(rows),
              'gifs': sum(r['gif'] for r in rows), 'prompt_cards': len(page.select('#article .note-callout-abstract')),
              'column_groups': len(page.select('#article .wl-columns')),
              'long_image_groups': len(page.select('#article .wl-long-image')), 'automatic_upload': False,
              'browser_verified': False, 'clipboard_paste_verified': False, 'wechat_verified': False}
    (out / '验收.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    (out / '空格清理记录.json').write_text(json.dumps(spacing_changes, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--note', required=True, type=Path)
    parser.add_argument('--media', required=True, type=Path)
    parser.add_argument('--out', required=True, type=Path)
    parser.add_argument('--source-id', required=True)
    parser.add_argument('--author', default=None, help='可选：在文末追加作者署名与互动模块')
    parser.add_argument('--footer-badge', default=None, type=Path, help='可选：文末自定义徽章图片路径')
    args = parser.parse_args()
    print(json.dumps(render(args.note, args.media, args.out, args.source_id, author=args.author, footer_badge=args.footer_badge), ensure_ascii=False))
