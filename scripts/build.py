"""Render the bilingual v2-console-personal website into dist/."""
from pathlib import Path
import re
import shutil

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / 'dist'
BASE = 'https://andrew05060414.github.io'

ZH_PREFILL = {
    'pageTitle': '王施元 · Andrew Wang — 系统与 AI 基础设施',
    'skip': '跳到正文',
    'signal': '信号：开放 · 2027 暑期',
    'pit': '匹兹堡',
    'themeBtn': '浅 / 深',
    'clr': '权限',
    'idLine': 'CMU ECE 硕士（2027.12 毕业）· UCSB CS 本科（GPA 3.69）',
    'statement': '我为 AI 编码 agent 构建外层治理系统——任务准入契约、按风险分档合并、审查结论绑定提交——并在这套规则下交付一个真实应用。',
    'chipSeek': '寻找 2027 暑期实习',
    'chipTrack': 'AI 基础设施 · LLM 系统 · 后端与平台工程',
    'motto': '代理写码，人握合并键。',
}


def render_variant(template_html: str, lang: str) -> str:
    is_zh = lang == 'zh-CN'
    html = template_html
    if is_zh:
        html = html.replace('<html lang="en">', '<html lang="zh-CN">', 1)
        html = html.replace(
            '<title data-k="pageTitle">Andrew Wang · 王施元 — Systems &amp; AI Infrastructure</title>',
            f'<title data-k="pageTitle">{ZH_PREFILL["pageTitle"]}</title>',
            1,
        )
    page_title = (
        '王施元 · Andrew Wang — 系统与 AI 基础设施'
        if is_zh
        else 'Andrew Wang · 王施元 — Systems & AI Infrastructure'
    )
    meta_desc = (
        '王施元，卡内基梅隆大学 ECE 硕士。LLM 基础设施、后端系统与 AI 辅助开发治理。寻找 2027 暑期实习。'
        if is_zh
        else 'Andrew Wang, MS ECE at Carnegie Mellon. LLM infrastructure, backend systems, and governance for AI coding agents. Seeking Summer 2027 internships.'
    )
    canonical = BASE + ('/zh/' if is_zh else '/')
    html = html.replace('__PAGE_TITLE__', page_title)
    html = html.replace('__META_DESCRIPTION__', meta_desc)
    html = html.replace('__CANONICAL_URL__', canonical)
    html = html.replace('__DEFAULT_LANG__', 'zh-CN' if is_zh else 'en')
    return html


def build():
    template_html = (ROOT / 'templates' / 'index.html').read_text(encoding='utf-8')
    OUT.mkdir(exist_ok=True)
    shutil.copytree(ROOT / 'assets', OUT / 'assets', dirs_exist_ok=True)

    (OUT / 'index.html').write_text(render_variant(template_html, 'en'), encoding='utf-8')
    zh_dir = OUT / 'zh'
    zh_dir.mkdir(exist_ok=True)
    (zh_dir / 'index.html').write_text(render_variant(template_html, 'zh-CN'), encoding='utf-8')

    (OUT / '.nojekyll').write_text('', encoding='utf-8')
    (OUT / 'robots.txt').write_text('User-agent: *\nAllow: /\nSitemap: ' + BASE + '/sitemap.xml\n', encoding='utf-8')
    (OUT / 'sitemap.xml').write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        + ''.join('<url><loc>' + BASE + p + '</loc></url>' for p in ('/', '/zh/'))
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
