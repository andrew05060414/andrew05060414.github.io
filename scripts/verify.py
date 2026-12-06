"""Check publication contracts on the actual rendered artifact before deployment."""
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import struct
from urllib.parse import urlsplit
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / 'dist'
BASE = 'https://awang.uk'


class Page(HTMLParser):
    def __init__(self, text):
        super().__init__()
        self.elements = []
        self.json_ld_blocks = []
        self.inline_scripts = []
        self._capture_type = None
        self._capture_buf = []
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        attr_dict = dict(attrs)
        self.elements.append((tag, attr_dict))
        if tag == 'script':
            script_type = attr_dict.get('type', '').lower()
            if script_type == 'application/ld+json':
                self._capture_type = 'jsonld'
                self._capture_buf = []
            elif not script_type or script_type == 'text/javascript':
                self._capture_type = 'js'
                self._capture_buf = []

    def handle_data(self, data):
        if self._capture_type is not None:
            self._capture_buf.append(data)

    def handle_endtag(self, tag):
        if tag == 'script' and self._capture_type is not None:
            joined = ''.join(self._capture_buf)
            if self._capture_type == 'jsonld':
                self.json_ld_blocks.append(joined)
            elif self._capture_type == 'js':
                self.inline_scripts.append(joined)
            self._capture_type = None
            self._capture_buf = []


def strip_scripts_and_styles(html_text: str) -> str:
    no_script = re.sub(r'<script\b[^>]*>.*?</script>', '', html_text, flags=re.S | re.I)
    return re.sub(r'<style\b[^>]*>.*?</style>', '', no_script, flags=re.S | re.I)


def collect_urls(obj) -> list[str]:
    urls = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in ('url', '@id', 'image') and isinstance(v, str):
                urls.append(v)
            else:
                urls.extend(collect_urls(v))
    elif isinstance(obj, list):
        for item in obj:
            urls.extend(collect_urls(item))
    return urls


def verify():
    project_ids = {'project-pxread', 'project-antiochus', 'project-chronicle', 'project-multica', 'project-agentsview'}
    section_ids = {'about', 'work', 'journey', 'oss', 'contact'}
    private_links = ('andrew05060414/pxread', 'andrew05060414/antiochus', 'andrew05060414/chronicle')
    required_placeholders = (
        '__BASE_URL__', '__PAGE_TITLE__', '__META_DESCRIPTION__', '__CANONICAL_URL__',
        '__OG_LOCALE__', '__OG_LOCALE_ALT__', '__OG_IMAGE_ALT__', '__EN_PRESSED__',
        '__ZH_PRESSED__', '__OSS_LIST__', '__JSON_LD__', '__EN_JSON__', '__ENA_JSON__',
        '__ZH_JSON__', '__ZHA_JSON__', '__DEFAULT_LANG__',
    )

    for route, lang in [('', 'en'), ('zh/', 'zh-CN')]:
        text = (OUT / route / 'index.html').read_text(encoding='utf-8')
        p = Page(text)
        for token in required_placeholders:
            assert token not in text, f'Unrendered placeholder {token} in {route}'
        assert '{{' not in text and '{%' not in text, 'Unrendered template syntax'
        assert '<sc-' not in text and '<x-dc' not in text and 'support.js' not in text, 'Design runtime leaked'
        assert len([x for x in p.elements if x[0] == 'h1']) == 1, 'Expected one H1'
        assert dict(next(x for x in p.elements if x[0] == 'html')[1])['lang'] == lang

        ids = [a['id'] for _, a in p.elements if 'id' in a]
        assert len(ids) == len(set(ids)), 'Duplicate IDs'
        assert section_ids.issubset(ids), 'Missing main section ID'
        assert project_ids.issubset(ids), 'Missing project case file ID'

        canonical = next(a['href'] for _, a in p.elements if a.get('rel') == 'canonical')
        assert canonical == BASE + '/' + route, f'Wrong canonical URL: {canonical}'

        hreflangs = {
            a['hreflang']: a['href']
            for tag, a in p.elements
            if tag == 'link' and a.get('rel') == 'alternate' and 'hreflang' in a
        }
        assert hreflangs == {
            'en': f'{BASE}/',
            'zh-CN': f'{BASE}/zh/',
            'x-default': f'{BASE}/',
        }, f'Unexpected hreflang links: {hreflangs}'

        og = {
            a['property']: a['content']
            for tag, a in p.elements
            if tag == 'meta' and a.get('property', '').startswith('og:')
        }
        assert og.get('og:url') == canonical, f'Wrong og:url: {og.get("og:url")}'
        assert og.get('og:image') == f'{BASE}/assets/social-card.png', f'Wrong og:image: {og.get("og:image")}'

        for tag, a in p.elements:
            for key in ('href', 'src'):
                value = a.get(key, '')
                if not value:
                    continue
                assert not any(repo in value for repo in private_links), 'Private repository linked'
                u = urlsplit(value)
                if value.startswith('#'):
                    assert value[1:] in ids, f'Broken anchor {value}'
                if not u.scheme and u.path:
                    target = OUT / u.path.lstrip('/') if value.startswith('/') else OUT / route / u.path
                    assert target.exists(), f'Missing asset or route: {value}'
            assert not any(k.startswith('on') for k in a), 'Inline event handler'

        assert 'mailto:andrewwangmail@gmail.com' in text
        assert '2026-10-28' in text
        assert '"tiers":"' in text and len(re.search(r'"tiers":"([arfbo]+)"', text).group(1)) == 665, 'Expected 665 PR tiers'

        # Verify JSON-LD structure and strict parity with visible page facts.
        assert len(p.json_ld_blocks) == 1, 'Expected one JSON-LD script block'
        ld = json.loads(p.json_ld_blocks[0])
        assert ld.get('@context') == 'https://schema.org'
        by_type = {node.get('@type'): node for node in ld.get('@graph', [])}
        assert {'WebSite', 'ProfilePage', 'Person'}.issubset(by_type), f'Missing Schema types: {by_type.keys()}'
        for u in collect_urls(ld):
            assert u.startswith(f'{BASE}/'), f'JSON-LD URL must use {BASE}: {u}'
        person = by_type['Person']
        assert person.get('name') == 'Andrew Wang'
        assert 'homeLocation' not in person, 'Person.homeLocation must not be inferred from the header clock'
        assert 'image' not in person, 'Person.image must not reuse the site social banner'
        for alt in ('王施元', 'Shiyuan Wang', 'andrew05060414'):
            assert alt in person.get('alternateName', []), f'Missing alternateName {alt}'
            assert alt in strip_scripts_and_styles(text), f'JSON-LD alternateName {alt} missing from visible HTML'
        assert person.get('affiliation', {}).get('name') == 'Carnegie Mellon University'
        assert person.get('alumniOf', {}).get('name') == 'University of California, Santa Barbara'
        assert set(person.get('sameAs', [])) == {
            'https://github.com/andrew05060414',
            'https://www.linkedin.com/in/andrewwanglink/',
        }
        profile_page = by_type['ProfilePage']
        assert profile_page.get('url') == canonical
        assert profile_page.get('inLanguage') == lang

        # Verify static no-JS H1 fallback and progressive LED toggle hooks.
        assert 'class="h1-name"' in text, 'Expected visible no-JS H1 fallback .h1-name'
        assert '.aw:not(.led-ready) .led-wrap' in text and '.aw.led-ready .h1-name' in text, 'Expected CSS no-JS/LED H1 toggle'
        assert "classList.add('led-ready')" in text, 'Expected JS to mark .led-ready after drawing SVG'

        # Verify static pre-rendered content without JS execution.
        static_body = strip_scripts_and_styles(text)
        lang_buttons = {
            a['data-lang']: a['aria-pressed']
            for tag, a in p.elements
            if tag == 'button' and 'data-lang' in a
        }
        orows = [a for tag, a in p.elements if tag == 'div' and a.get('class') == 'orow']
        assert len(orows) == 8, f'Expected 8 pre-rendered upstream rows, got {len(orows)}'

        if lang == 'zh-CN':
            assert lang_buttons == {'en': 'false', 'zh-CN': 'true'}, f'Wrong button state on zh: {lang_buttons}'
            for marker in ('王施元 · Andrew Wang', '关于我', '我做的东西', '历程日志', '开源贡献', '联系我',
                           '我为 AI 编码 agent 构建外层治理系统', '我的个人阅读与书库系统', 'Codex CLI 与 Claude Code 的 provider 代理'):
                assert marker in static_body, f'Missing static Chinese marker: {marker}'
            for stale_en in ('>About</h2>', '>What I built</h2>', '>Journey</h2>', '>Open source</h2>', '>Contact</h2>',
                             'I build the governance layer around AI coding agents'):
                assert stale_en not in static_body, f'English fallback leaked into static /zh/: {stale_en}'
        else:
            assert lang_buttons == {'en': 'true', 'zh-CN': 'false'}, f'Wrong button state on en: {lang_buttons}'
            for marker in ('About', 'What I built', 'Journey', 'Open source', 'Contact',
                           'I build the governance layer around AI coding agents', 'Provider proxy for Codex CLI &amp; Claude Code'):
                assert marker in static_body, f'Missing static English marker: {marker}'

    # Verify standalone /security/ page if rendered.
    sec_page = OUT / 'security' / 'index.html'
    assert sec_page.exists(), 'Missing dist/security/index.html'
    sec_text = sec_page.read_text(encoding='utf-8')
    assert '__BASE_URL__' not in sec_text, 'Unrendered placeholder in security/index.html'
    sec_parsed = Page(sec_text)
    assert len([x for x in sec_parsed.elements if x[0] == 'h1']) == 1, 'Expected one H1 on /security/'
    sec_canonical = next(a['href'] for _, a in sec_parsed.elements if a.get('rel') == 'canonical')
    assert sec_canonical == f'{BASE}/security/', f'Wrong canonical on /security/: {sec_canonical}'
    for tag, a in sec_parsed.elements:
        for key in ('href', 'src'):
            value = a.get(key, '')
            if not value:
                continue
            assert not any(repo in value for repo in private_links), 'Private repository linked on /security/'
        assert not any(k.startswith('on') for k in a), 'Inline event handler on /security/'

    # Verify robots.txt and sitemap.xml.
    robots = (OUT / 'robots.txt').read_text(encoding='utf-8')
    assert robots == f'User-agent: *\nAllow: /\nSitemap: {BASE}/sitemap.xml\n', f'Unexpected robots.txt: {robots!r}'
    sitemap_text = (OUT / 'sitemap.xml').read_text(encoding='utf-8')
    sitemap_xml = ET.fromstring(sitemap_text)
    ns = {'sm': 'http://www.sitemaps.org/schemas/sitemap/0.9'}
    locs = [el.text for el in sitemap_xml.findall('sm:url/sm:loc', ns)]
    assert locs == [f'{BASE}/', f'{BASE}/zh/'], f'Unexpected sitemap locs: {locs}'

    # Ensure legacy domains do not appear in dist/ output.
    for path in OUT.rglob('*'):
        if path.is_file() and path.suffix in ('.html', '.js', '.css', '.json', '.xml', '.txt'):
            body = path.read_text(encoding='utf-8')
            assert 'andrew05060414.github.io' not in body, f'Legacy github.io domain found in {path}'
            assert 'andrew-wang.vercel.app' not in body, f'Legacy vercel.app domain found in {path}'

    blocked = [
        r'[A-Z]:[\\/](?:Users|Andrew|Data|Temp)',
        r'\b(?:127\.0\.0\.1|192\.168\.\d+\.\d+|10\.\d+\.\d+\.\d+)\b',
        r'\b(?:ghp_|github_pat_)[A-Za-z0-9_]{20,}',
        r'-----BEGIN (?:RSA |OPENSSH |EC )?PRIVATE KEY-----',
    ]
    for base in (ROOT / 'content', ROOT / 'templates', OUT):
        for path in base.rglob('*'):
            if path.is_file() and path.suffix in ('.html', '.js', '.css', '.json', '.xml', '.txt'):
                text = path.read_text(encoding='utf-8')
                for pattern in blocked:
                    assert not re.search(pattern, text, re.I), f'Publication privacy check failed: {path.name}'
    card = OUT / 'assets/social-card.png'
    header = card.read_bytes()[:24]
    assert header[:8] == b'\x89PNG\r\n\x1a\n' and struct.unpack('>II', header[16:24]) == (1200, 630), 'Social card must be a real 1200x630 PNG'
    print('PASS: bilingual v2-console-personal pages, static ZH prerender, JSON-LD, awang.uk canonical/sitemap/robots, 665 PR snapshot, privacy, and social image')


if __name__ == '__main__':
    verify()
