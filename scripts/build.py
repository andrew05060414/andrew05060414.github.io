"""Render the bilingual v2-console-personal website into dist/."""
from html.parser import HTMLParser
import html as html_lib
import json
from pathlib import Path
import re
import shutil

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / 'dist'
BASE = 'https://awang.uk'
SITE_UPDATED = '2026-11-29'

VOID_TAGS = frozenset({
    'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input',
    'link', 'meta', 'param', 'source', 'track', 'wbr',
})


class TemplateI18nScanner(HTMLParser):
    """Locate [data-k] inner spans and [data-ka] start tags in templates/index.html."""

    def __init__(self, source: str):
        super().__init__(convert_charrefs=False)
        self.source = source
        self.line_offsets = [0]
        for line in source.splitlines(keepends=True):
            self.line_offsets.append(self.line_offsets[-1] + len(line))
        self.stack: list[tuple[str, str | None, int]] = []
        self.k_spans: list[tuple[int, int, str, str]] = []
        self.ka_spans: list[tuple[int, int, str, str]] = []
        self.en_map: dict[str, str] = {}
        self.ena_map: dict[str, str] = {}

    def _offset(self) -> int:
        line, col = self.getpos()
        return self.line_offsets[line - 1] + col

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]):
        attr_dict = dict(attrs)
        tag_start = self._offset()
        start_text = self.get_starttag_text() or ''
        tag_end = tag_start + len(start_text)

        ka = attr_dict.get('data-ka')
        if ka is not None:
            aria = attr_dict.get('aria-label')
            if aria is None:
                raise ValueError(f'Element with data-ka={ka!r} is missing aria-label')
            self.ka_spans.append((tag_start, tag_end, ka, start_text))
            self.ena_map.setdefault(ka, html_lib.unescape(aria))

        if tag.lower() in VOID_TAGS:
            return

        k = attr_dict.get('data-k')
        if k is not None and any(parent_k is not None for _, parent_k, _ in self.stack):
            raise ValueError(f'Nested data-k={k!r} is not supported')
        self.stack.append((tag, k, tag_end))

    def handle_endtag(self, tag: str):
        if tag.lower() in VOID_TAGS:
            return
        end_offset = self._offset()
        while self.stack:
            open_tag, k, inner_start = self.stack.pop()
            if k is not None:
                raw_inner = self.source[inner_start:end_offset]
                self.k_spans.append((inner_start, end_offset, k, open_tag))
                value = html_lib.unescape(raw_inner) if k == 'pageTitle' else raw_inner
                self.en_map.setdefault(k, value)
            if open_tag == tag:
                break


def safe_script_json(obj: object) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(',', ':')).replace('</', '<\\/')


def render_upstream_html(upstream: list, is_zh: bool) -> str:
    rows = []
    for name, owner, count, what_en, what_zh in upstream:
        pct = round((count / 18) * 100)
        what = html_lib.escape(what_zh if is_zh else what_en)
        rows.append(
            f'<div class="orow">'
            f'<a href="https://github.com/{owner}/{name}">{owner}/{name} ↗</a>'
            f'<span class="ow">{what}</span>'
            f'<span class="ob" aria-hidden="true"><span style="width:{pct}%"></span></span>'
            f'<span class="oc">{count}</span>'
            f'</div>'
        )
    return ''.join(rows)


def build_json_ld(lang: str, page_title: str, meta_desc: str, canonical: str) -> str:
    is_zh = lang == 'zh-CN'
    graph = {
        '@context': 'https://schema.org',
        '@graph': [
            {
                '@type': 'WebSite',
                '@id': f'{BASE}/#website',
                'url': f'{BASE}/',
                'name': '王施元 · Andrew Wang' if is_zh else 'Andrew Wang · 王施元',
                'inLanguage': ['en', 'zh-CN'],
                'publisher': {'@id': f'{BASE}/#person'},
            },
            {
                '@type': 'ProfilePage',
                '@id': f'{canonical}#profilepage',
                'url': canonical,
                'name': page_title,
                'description': meta_desc,
                'inLanguage': lang,
                'dateModified': SITE_UPDATED,
                'isPartOf': {'@id': f'{BASE}/#website'},
                'mainEntity': {'@id': f'{BASE}/#person'},
                'about': {'@id': f'{BASE}/#person'},
            },
            {
                '@type': 'Person',
                '@id': f'{BASE}/#person',
                'name': 'Andrew Wang',
                'alternateName': ['王施元', 'Shiyuan Wang', 'andrew05060414'],
                'url': f'{BASE}/',
                'email': 'mailto:andrewwangmail@gmail.com',
                'jobTitle': '卡内基梅隆大学 ECE 硕士研究生' if is_zh else 'MS ECE Student',
                'description': meta_desc,
                'affiliation': {
                    '@type': 'CollegeOrUniversity',
                    'name': 'Carnegie Mellon University',
                },
                'alumniOf': {
                    '@type': 'CollegeOrUniversity',
                    'name': 'University of California, Santa Barbara',
                },
                'knowsAbout': (
                    [
                        'AI 基础设施',
                        'LLM 系统',
                        'AI 编码 Agent 治理',
                        '后端与分布式系统',
                        '平台工程',
                    ]
                    if is_zh
                    else [
                        'AI Infrastructure',
                        'LLM Systems',
                        'AI Coding Agent Governance',
                        'Backend & Distributed Systems',
                        'Platform Engineering',
                    ]
                ),
                'sameAs': [
                    'https://github.com/andrew05060414',
                    'https://www.linkedin.com/in/andrewwanglink/',
                ],
            },
        ],
    }
    payload = json.dumps(graph, ensure_ascii=False, indent=2).replace('</', '<\\/')
    return f'<script type="application/ld+json">\n{payload}\n</script>'


def apply_zh_translations(
    template_html: str,
    scanner: TemplateI18nScanner,
    zh_map: dict[str, str],
    zha_map: dict[str, str],
) -> str:
    edits: list[tuple[int, int, str]] = []
    for start, end, key, tag in scanner.k_spans:
        val = zh_map[key]
        if tag.lower() == 'title':
            val = html_lib.escape(val)
        edits.append((start, end, val))

    for tag_start, tag_end, key, start_text in scanner.ka_spans:
        escaped_label = html_lib.escape(zha_map[key], quote=True)
        updated_tag = re.sub(
            r'aria-label="[^"]*"',
            lambda _: f'aria-label="{escaped_label}"',
            start_text,
            count=1,
        )
        edits.append((tag_start, tag_end, updated_tag))

    edits.sort(key=lambda item: item[0], reverse=True)
    rendered = template_html
    for start, end, replacement in edits:
        rendered = rendered[:start] + replacement + rendered[end:]
    return rendered.replace('<html lang="en">', '<html lang="zh-CN">', 1)


def render_variant(
    template_html: str,
    lang: str,
    scanner: TemplateI18nScanner,
    zh_map: dict[str, str],
    zha_map: dict[str, str],
    upstream: list,
) -> str:
    is_zh = lang == 'zh-CN'
    html = (
        apply_zh_translations(template_html, scanner, zh_map, zha_map)
        if is_zh
        else template_html
    )
    page_title = zh_map['pageTitle'] if is_zh else scanner.en_map['pageTitle']
    meta_desc = (
        '王施元，卡内基梅隆大学 ECE 硕士。LLM 基础设施、后端系统与 AI 辅助开发治理。寻找 2027 暑期实习。'
        if is_zh
        else 'Andrew Wang, MS ECE at Carnegie Mellon. LLM infrastructure, backend systems, and governance for AI coding agents. Seeking Summer 2027 internships.'
    )
    canonical = BASE + ('/zh/' if is_zh else '/')
    og_image_alt = (
        '王施元 (Andrew Wang) — AI 基础设施与 LLM 系统，卡内基梅隆大学'
        if is_zh
        else 'Andrew Wang — AI infrastructure and LLM systems, Carnegie Mellon University'
    )
    replacements = {
        '__BASE_URL__': BASE,
        '__PAGE_TITLE__': html_lib.escape(page_title, quote=True),
        '__META_DESCRIPTION__': html_lib.escape(meta_desc, quote=True),
        '__CANONICAL_URL__': canonical,
        '__OG_LOCALE__': 'zh_CN' if is_zh else 'en_US',
        '__OG_LOCALE_ALT__': 'en_US' if is_zh else 'zh_CN',
        '__OG_IMAGE_ALT__': html_lib.escape(og_image_alt, quote=True),
        '__EN_PRESSED__': 'false' if is_zh else 'true',
        '__ZH_PRESSED__': 'true' if is_zh else 'false',
        '__OSS_LIST__': render_upstream_html(upstream, is_zh),
        '__JSON_LD__': build_json_ld(lang, page_title, meta_desc, canonical),
        '__EN_JSON__': safe_script_json(scanner.en_map),
        '__ENA_JSON__': safe_script_json(scanner.ena_map),
        '__ZH_JSON__': safe_script_json(zh_map),
        '__ZHA_JSON__': safe_script_json(zha_map),
        '__DEFAULT_LANG__': 'zh-CN' if is_zh else 'en',
    }
    for token, value in replacements.items():
        html = html.replace(token, value)
    return html


def build():
    template_html = (ROOT / 'templates' / 'index.html').read_text(encoding='utf-8')
    zh_bundle = json.loads((ROOT / 'content' / 'zh.json').read_text(encoding='utf-8'))
    zh_map = zh_bundle['ZH']
    zha_map = zh_bundle['ZHA']

    scanner = TemplateI18nScanner(template_html)
    scanner.feed(template_html)
    scanner.close()

    missing_zh = set(scanner.en_map) - set(zh_map)
    extra_zh = set(zh_map) - set(scanner.en_map)
    if missing_zh or extra_zh:
        raise ValueError(f'ZH key mismatch: missing={missing_zh}, extra={extra_zh}')

    missing_zha = set(scanner.ena_map) - set(zha_map)
    extra_zha = set(zha_map) - set(scanner.ena_map)
    if missing_zha or extra_zha:
        raise ValueError(f'ZHA key mismatch: missing={missing_zha}, extra={extra_zha}')

    data_match = re.search(r'const DATA = (\{.*?\});', template_html)
    if not data_match:
        raise ValueError('Could not locate inline DATA JSON in templates/index.html')
    upstream = json.loads(data_match.group(1))['upstream']

    OUT.mkdir(exist_ok=True)
    shutil.copytree(ROOT / 'assets', OUT / 'assets', dirs_exist_ok=True)

    (OUT / 'index.html').write_text(
        render_variant(template_html, 'en', scanner, zh_map, zha_map, upstream),
        encoding='utf-8',
    )
    zh_dir = OUT / 'zh'
    zh_dir.mkdir(exist_ok=True)
    (zh_dir / 'index.html').write_text(
        render_variant(template_html, 'zh-CN', scanner, zh_map, zha_map, upstream),
        encoding='utf-8',
    )

    security_template = ROOT / 'templates' / 'security.html'
    if security_template.exists():
        sec_dir = OUT / 'security'
        sec_dir.mkdir(exist_ok=True)
        sec_html = security_template.read_text(encoding='utf-8').replace('__BASE_URL__', BASE)
        (sec_dir / 'index.html').write_text(sec_html, encoding='utf-8')

    (OUT / '.nojekyll').write_text('', encoding='utf-8')
    (OUT / 'robots.txt').write_text(
        f'User-agent: *\nAllow: /\nSitemap: {BASE}/sitemap.xml\n',
        encoding='utf-8',
    )
    (OUT / 'sitemap.xml').write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" '
        'xmlns:xhtml="http://www.w3.org/1999/xhtml">\n'
        + ''.join(
            f'  <url>\n'
            f'    <loc>{BASE}{p}</loc>\n'
            f'    <xhtml:link rel="alternate" hreflang="en" href="{BASE}/"/>\n'
            f'    <xhtml:link rel="alternate" hreflang="zh-CN" href="{BASE}/zh/"/>\n'
            f'    <xhtml:link rel="alternate" hreflang="x-default" href="{BASE}/"/>\n'
            f'  </url>\n'
            for p in ('/', '/zh/')
        )
        + '</urlset>\n',
        encoding='utf-8',
    )
    (OUT / '404.html').write_text(
        '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
        '<title>Page not found — Andrew Wang</title><link rel="stylesheet" href="/assets/site.css">'
        '<main class="not-found"><h1>File not found.</h1><p>This page has moved or does not exist.</p>'
        '<a href="/">Return to Andrew Wang’s site</a></main></html>',
        encoding='utf-8',
    )
    print('Built English and Chinese v2-console-personal pages in dist/')


if __name__ == '__main__':
    build()
