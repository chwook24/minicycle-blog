#!/usr/bin/env python3
"""Rebuild ko/feed.xml (the Korean blog RSS feed) from the Korean article pages.

Run from the repo root after adding or editing a Korean article:
    python3 _tools/build_ko_feed.py

Each item takes its title, description and datePublished from the page itself,
so the feed cannot drift from the pages (check_site.py verifies this too).
Items are newest first; articles published on the same day follow the order of
their English counterparts in feed.xml.

Naver Search Advisor accepts this feed under "RSS 제출".
"""
import glob, html, json, os, re, sys
import xml.etree.ElementTree as ET
from datetime import datetime

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
SITE = 'https://minicycle.net'


def article(path):
    s = open(path, encoding='utf-8').read()
    if 'http-equiv="refresh"' in s:
        return None
    title = html.unescape(re.search(r'<title>(.*?)</title>', s, re.S).group(1).strip())
    desc = html.unescape(re.search(r'<meta name="description" content="(.*?)">', s).group(1))
    published = None
    for raw in re.findall(r'<script type="application/ld\+json">(.*?)</script>', s, re.S):
        for node in json.loads(raw).get('@graph', []):
            if node.get('@type') == 'BlogPosting':
                published = node['datePublished']
    slug = path.split(os.sep)[-2]
    return {'slug': slug, 'title': title, 'desc': desc, 'published': published,
            'url': f'{SITE}/ko/blog/{slug}/'}


def main():
    items = [a for a in (article(p) for p in glob.glob(os.path.join(ROOT, 'ko/blog/*/index.html'))) if a]
    missing = [a['slug'] for a in items if not a['published']]
    if missing:
        sys.exit(f'no BlogPosting datePublished in: {missing}')
    en_order = []
    en_feed = os.path.join(ROOT, 'feed.xml')
    if os.path.exists(en_feed):
        en_order = [i.find('link').text.strip().rstrip('/').split('/')[-1]
                    for i in ET.parse(en_feed).getroot().iter('item')]
    rank = {slug: n for n, slug in enumerate(en_order)}
    items.sort(key=lambda a: (-int(a['published'].replace('-', '')), rank.get(a['slug'], len(rank)), a['slug']))

    esc = lambda t: html.escape(t, quote=False)
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">',
           '  <channel>',
           '    <title>MiniCycle 블로그</title>',
           f'    <link>{SITE}/ko/blog/</link>',
           f'    <atom:link href="{SITE}/ko/feed.xml" rel="self" type="application/rss+xml"/>',
           '    <description>생리 주기와 증상, 진료가 필요한 신호, MiniCycle 사용법을 출처와 함께 정리한 가이드예요.</description>',
           '    <language>ko</language>']
    for a in items:
        d = datetime.strptime(a['published'], '%Y-%m-%d')
        pub = d.strftime('%a, %d %b %Y 00:00:00 +0900')
        out += ['    <item>',
                f'      <title>{esc(a["title"])}</title>',
                f'      <link>{a["url"]}</link>',
                f'      <guid isPermaLink="true">{a["url"]}</guid>',
                f'      <pubDate>{pub}</pubDate>',
                f'      <description>{esc(a["desc"])}</description>',
                '    </item>']
    out += ['  </channel>', '</rss>', '']
    with open(os.path.join(ROOT, 'ko/feed.xml'), 'w', encoding='utf-8') as f:
        f.write('\n'.join(out))
    print(f'ko/feed.xml: {len(items)} items')


if __name__ == '__main__':
    main()
