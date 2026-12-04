#!/usr/bin/env python3
"""Static indexability checker for minicycle.net.

Run from the repo root:  python3 _tools/check_site.py
Exit code 0 means every check passed.

Checks: broken internal links/assets, links to redirect stubs, canonical,
robots noindex, hreflang targets and reciprocity, duplicate titles and
descriptions, Article JSON-LD dates, sitemap coverage/alternates/lastmod,
feed coverage, blog index coverage, and inbound internal links (orphans).
"""
import html as html_lib, json, os, re, sys, xml.etree.ElementTree as ET
from collections import defaultdict
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse, unquote

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
SITE = 'https://minicycle.net'
SKIP_DIRS = {'.git', '_tools', 'node_modules'}


class Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links, self.assets, self.alternates = [], [], {}
        self.canonical = self.refresh = self.robots = self.description = None
        self.title, self._in_title, self._in_ld, self.ld = '', False, False, []
        self._ld_buf = ''
        self.in_main = 0
        self.lang = self.og_url = self.rss = None
        self.main_links = []
        self.in_picture = 0
        self.picture_has_webp = False
        self.img_issues = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == 'main':
            self.in_main += 1
        if tag == 'picture':
            self.in_picture += 1
            self.picture_has_webp = False
        if tag in ('img', 'source') and a.get('srcset'):
            for cand in a['srcset'].split(','):
                if cand.strip():
                    self.assets.append(cand.strip().split()[0])
        if tag == 'source' and self.in_picture and a.get('type') == 'image/webp':
            self.picture_has_webp = True
        if tag == 'img':
            src = a.get('src') or ''
            if not (a.get('width') and a.get('height')):
                self.img_issues.append(f'img without width/height (layout shift): {src}')
            if src.endswith(('.jpg', '.jpeg', '.png')) and '/assets/blog-' in '/' + src.split('../')[-1] \
                    and not (self.in_picture and self.picture_has_webp):
                self.img_issues.append(f'article image without WebP <picture> source: {src}')
            if src.endswith('assets/minicycle-app-icon.png'):
                self.img_issues.append(f'1024px app icon used as a small mark (use a -96/-160 variant): {src}')
        if tag == 'html':
            self.lang = a.get('lang')
        if tag == 'meta' and a.get('property') == 'og:url':
            self.og_url = a.get('content')
        if tag == 'a' and a.get('href'):
            self.links.append(a['href'])
            if self.in_main:
                self.main_links.append(a['href'])
        elif tag == 'link':
            rel = (a.get('rel') or '').lower()
            if rel == 'canonical':
                self.canonical = a.get('href')
            elif rel == 'alternate' and a.get('type') == 'application/rss+xml':
                self.rss = a.get('href')
            elif rel == 'alternate' and a.get('hreflang'):
                self.alternates[a['hreflang']] = a.get('href')
            elif rel in ('stylesheet', 'icon', 'apple-touch-icon') and a.get('href'):
                self.assets.append(a['href'])
        elif tag in ('img', 'script', 'source') and (a.get('src')):
            self.assets.append(a['src'])
        elif tag == 'meta':
            if (a.get('http-equiv') or '').lower() == 'refresh':
                self.refresh = a.get('content')
            if (a.get('name') or '').lower() == 'robots':
                self.robots = a.get('content')
            if (a.get('name') or '').lower() == 'description':
                self.description = a.get('content')
        elif tag == 'title':
            self._in_title = True
        if tag == 'script' and a.get('type') == 'application/ld+json':
            self._in_ld, self._ld_buf = True, ''

    def handle_endtag(self, tag):
        if tag == 'title':
            self._in_title = False
        if tag == 'main':
            self.in_main -= 1
        if tag == 'picture':
            self.in_picture -= 1
        if tag == 'script' and self._in_ld:
            self._in_ld = False
            self.ld.append(self._ld_buf)

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        if self._in_ld:
            self._ld_buf += data


# Formal -ㅂ니다/-ㅂ니까 endings: any syllable with a ㅂ final consonant followed by 니다 or 니까
# (습니다, 합니다, 입니다, 됩니다, but also 다룹니다, 봅니다, 줍니다, 갑니다).
_B_FINAL = ''.join(chr(0xAC00 + i) for i in range(11172) if i % 28 == 17)
KO_FORMAL = re.compile('[' + _B_FINAL + r'](?:니다|니까)[.!?]?(?=[\s<"”’)]|$)')
KO_TEMPLATE_BLOCKS = re.compile(
    r'<figcaption>.*?</figcaption>|<section class="callout".*?</section>|'
    r'<section class="author-card".*?</section>|<div class="editorial-note">.*?</div>|'
    r'<footer class="site-footer">.*?</footer>', re.S)


def ko_copy_issues(raw):
    """Korean UX-writing rules from the app repo's AGENTS.md, for shared template copy:
    polite -yo endings (no -seumnida forms) and no middle dots or em dashes."""
    issues = []
    for block in KO_TEMPLATE_BLOCKS.findall(raw):
        text = re.sub(r'<[^>]+>', ' ', block)
        if KO_FORMAL.search(text):
            issues.append('formal -습니다 ending in shared Korean copy: ' + ' '.join(text.split())[:80])
        if '·' in text or '&middot;' in text or '—' in text:
            issues.append('middle dot or em dash in shared Korean copy: ' + ' '.join(text.split())[:80])
    # Titles and descriptions show up in search results, cards and feeds, so they follow the same rule.
    snippets = [('title', m.group(1)) for m in re.finditer(r'<title>(.*?)</title>', raw, re.S)]
    snippets += [(m.group(1), m.group(2)) for m in re.finditer(
        r'<meta (?:name|property)="((?:og:|twitter:)?(?:title|description))" content="([^"]*)"', raw)]
    for raw_ld in re.findall(r'<script type="application/ld\+json">(.*?)</script>', raw, re.S):
        snippets += [('JSON-LD ' + k, v) for k, v in re.findall(r'"(description|headline)":"((?:[^"\\]|\\.)*)"', raw_ld)]
    for what, value in snippets:
        value = html_lib.unescape(value)
        if KO_FORMAL.search(value):
            issues.append(f'formal -습니다 ending in Korean {what}: {value[:80]}')
    return issues


def ko_page_copy_issues(raw):
    """Korean hub pages (home, blog index, about, support, privacy) are all interface copy,
    so their whole visible text uses -yo endings, not only the shared template blocks."""
    text = re.sub(r'<script.*?</script>|<style.*?</style>', ' ', raw, flags=re.S)
    text = html_lib.unescape(re.sub(r'<[^>]+>', ' ', text))
    return ['formal -습니다 ending in Korean page copy: ' + ' '.join(text[max(0, m.start() - 40):m.end()].split())
            for m in KO_FORMAL.finditer(text)][:3]


def ko_text_issues(raw):
    """Whole-page Korean text: no middle dots (except the aria-hidden meta separators),
    no em dashes, and en dashes rather than tildes for numeric ranges."""
    text = re.sub(r'<script.*?</script>|<style.*?</style>', ' ', raw, flags=re.S)
    text = text.replace('<span aria-hidden="true">&middot;</span>', ' ')
    text = html_lib.unescape(re.sub(r'<[^>]+>', ' ', text) + ' ' + ' '.join(re.findall(r'content="([^"]*)"', raw)))
    issues = []
    for pat, what in ((r'\S{0,12}·\S{0,12}', 'middle dot'), (r'\S{0,12}—\S{0,12}', 'em dash'),
                      (r'\d\s?~\s?\d', 'tilde range (use an en dash)')):
        for m in sorted(set(re.findall(pat, text)))[:3]:
            issues.append(f'{what} in Korean text: {m}')
    return issues


def html_text(s):
    return ' '.join((s or '').split())


def url_for(path):
    rel = os.path.relpath(path, ROOT).replace(os.sep, '/')
    if rel == 'index.html':
        return SITE + '/'
    if rel.endswith('/index.html'):
        return SITE + '/' + rel[:-len('index.html')]
    return SITE + '/' + rel


def file_for(url):
    p = unquote(urlparse(url).path)
    f = os.path.join(ROOT, p.lstrip('/'))
    if p.endswith('/'):
        f = os.path.join(f, 'index.html')
    return f


def main():
    errors, warnings = [], []
    pages, raw_html = {}, {}
    for d, dirs, files in os.walk(ROOT):
        dirs[:] = [x for x in dirs if x not in SKIP_DIRS]
        for fn in files:
            if fn.endswith('.html'):
                path = os.path.join(d, fn)
                pg = Page()
                raw = open(path, encoding='utf-8').read()
                pg.feed(raw)
                pages[url_for(path)] = pg
                raw_html[url_for(path)] = raw

    redirects = {u: p for u, p in pages.items() if p.refresh}
    special = {SITE + '/404.html'}
    indexable = {u for u in pages if u not in redirects and u not in special}

    def resolve(base, href):
        if href.startswith(('mailto:', 'tel:', 'javascript:', 'data:')):
            return None
        absu = urljoin(base, href).split('#')[0].split('?')[0]
        if not absu.startswith(SITE + '/') and absu != SITE:
            return None
        return absu or None

    inbound = defaultdict(set)
    for u, pg in pages.items():
        if u in redirects:
            continue
        for href in pg.links:
            t = resolve(u, href)
            if not t:
                continue
            if not os.path.exists(file_for(t)):
                errors.append(f'broken link: {u} -> {href}')
            elif t in redirects:
                errors.append(f'link to redirect stub: {u} -> {href}')
            elif t.endswith('/index.html'):
                errors.append(f'link to index.html form: {u} -> {href}')
            elif not t.endswith('/') and t in pages:
                pass
            if t and t != u and u in indexable:
                inbound[t].add(u)
        for src in pg.assets:
            t = resolve(u, src)
            if t and not os.path.exists(file_for(t)):
                errors.append(f'broken asset: {u} -> {src}')
        for issue in pg.img_issues:
            errors.append(f'{issue} on {u}')

    # redirect stubs: target must exist and be indexable
    for u, pg in redirects.items():
        m = re.search(r'url=(\S+)', pg.refresh)
        tgt = m and m.group(1).strip('"\'')
        if not tgt or tgt not in indexable:
            errors.append(f'redirect stub target missing: {u} -> {tgt}')
        if pg.canonical != tgt:
            errors.append(f'redirect stub canonical != target: {u}')

    # per-page head checks
    titles, descs = defaultdict(list), defaultdict(list)
    for u in sorted(indexable):
        pg = pages[u]
        if pg.canonical != u:
            errors.append(f'canonical mismatch: {u} -> {pg.canonical}')
        if pg.robots and 'noindex' in pg.robots.lower():
            errors.append(f'noindex on indexable page: {u}')
        if pg.og_url and pg.og_url != u:
            errors.append(f'og:url mismatch: {u} -> {pg.og_url}')
        want_lang = 'ko' if u.startswith(SITE + '/ko/') else 'en'
        if pg.lang != want_lang:
            errors.append(f'html lang {pg.lang} != {want_lang}: {u}')
        if not pg.description:
            errors.append(f'missing description: {u}')
        titles[pg.title.strip()].append(u)
        descs[(pg.description or '').strip()].append(u)
        alt = pg.alternates
        if set(alt) != {'en', 'ko', 'x-default'}:
            errors.append(f'hreflang set incomplete: {u} {sorted(alt)}')
        for lang, h in alt.items():
            if h not in indexable:
                errors.append(f'hreflang {lang} target not indexable: {u} -> {h}')
        if alt.get('x-default') != alt.get('en'):
            errors.append(f'x-default != en: {u}')
        lang_self = 'ko' if u.startswith(SITE + '/ko/') else 'en'
        if alt.get(lang_self) != u:
            errors.append(f'hreflang self missing: {u}')
        other = alt.get('en' if lang_self == 'ko' else 'ko')
        if other in pages and pages[other].alternates.get(lang_self) != u:
            errors.append(f'hreflang not reciprocal: {u} <-> {other}')
    for u in sorted(indexable | special):
        if pages[u].lang == 'ko' or u == SITE + '/404.html':
            for issue in ko_copy_issues(raw_html[u]):
                errors.append(f'{issue} on {u}')
        if pages[u].lang == 'ko':
            for issue in ko_text_issues(raw_html[u]):
                errors.append(f'{issue} on {u}')
            if not re.match(re.escape(SITE) + r'/ko/blog/[^/]+/$', u):
                for issue in ko_page_copy_issues(raw_html[u]):
                    errors.append(f'{issue} on {u}')
    for k, v in titles.items():
        if len(v) > 1:
            errors.append(f'duplicate title "{k}": {v}')
    for k, v in descs.items():
        if len(v) > 1:
            errors.append(f'duplicate description: {v}')

    # JSON-LD
    article_dates = {}
    for u in sorted(indexable):
        for raw in pages[u].ld:
            try:
                data = json.loads(raw)
            except Exception as e:
                errors.append(f'invalid JSON-LD: {u}: {e}')
                continue
            for node in data.get('@graph', [data]):
                if node.get('@type') in ('BlogPosting', 'Article'):
                    dp, dm = node.get('datePublished'), node.get('dateModified')
                    if not dp or not dm or dm < dp:
                        errors.append(f'bad article dates: {u} {dp} {dm}')
                    if node.get('mainEntityOfPage', {}).get('@id', '').split('#')[0] != u:
                        errors.append(f'JSON-LD mainEntityOfPage mismatch: {u}')
                    article_dates[u] = (dp, dm)
    articles = {u for u in indexable if re.match(SITE + r'/(ko/)?blog/[^/]+/$', u)}
    for u in sorted(articles - set(article_dates)):
        errors.append(f'article without BlogPosting JSON-LD: {u}')

    # sitemap
    ns = {'s': 'http://www.sitemaps.org/schemas/sitemap/0.9', 'x': 'http://www.w3.org/1999/xhtml'}
    sm = ET.parse(os.path.join(ROOT, 'sitemap.xml')).getroot()
    sm_urls = {}
    for node in sm.findall('s:url', ns):
        loc = node.find('s:loc', ns).text.strip()
        lm = node.find('s:lastmod', ns)
        alts = {l.get('hreflang'): l.get('href') for l in node.findall('x:link', ns)}
        if loc in sm_urls:
            errors.append(f'sitemap duplicate: {loc}')
        sm_urls[loc] = (lm.text.strip() if lm is not None else None, alts)
    for loc in sorted(set(sm_urls) - indexable):
        errors.append(f'sitemap lists non-indexable URL: {loc}')
    for u in sorted(indexable - set(sm_urls)):
        errors.append(f'sitemap missing: {u}')
    for loc, (lm, alts) in sm_urls.items():
        if loc in pages and alts != pages[loc].alternates:
            errors.append(f'sitemap alternates differ from page: {loc}')
        if loc in article_dates and lm != article_dates[loc][1]:
            errors.append(f'sitemap lastmod {lm} != dateModified {article_dates[loc][1]}: {loc}')

    # feeds: feed.xml carries the English articles, ko/feed.xml the Korean ones
    from email.utils import parsedate_to_datetime
    en_articles = {u for u in articles if '/ko/' not in u}
    feed_links = []
    for feed_file, group, lang in (('feed.xml', en_articles, 'en'), ('ko/feed.xml', articles - en_articles, 'ko')):
        feed_path = os.path.join(ROOT, feed_file)
        if not os.path.exists(feed_path):
            errors.append(f'missing feed: {feed_file}')
            continue
        links = []
        for i in ET.parse(feed_path).getroot().iter('item'):
            l = i.find('link').text.strip()
            links.append(l)
            if l in pages:
                if html_text(i.find('title').text) != html_text(pages[l].title):
                    errors.append(f'{feed_file} title differs from page: {l}')
                if html_text(i.find('description').text) != html_text(pages[l].description or ''):
                    errors.append(f'{feed_file} description differs from page: {l}')
                pd = parsedate_to_datetime(i.find('pubDate').text).strftime('%Y-%m-%d')
                if l in article_dates and pd != article_dates[l][0]:
                    errors.append(f'{feed_file} pubDate {pd} != datePublished {article_dates[l][0]}: {l}')
            if l not in group:
                errors.append(f'{feed_file} item is not an indexable {lang} article: {l}')
        for u in sorted(group - set(links)):
            errors.append(f'{feed_file} missing article: {u} (Korean: run _tools/build_ko_feed.py)')
        feed_links += links
        want = SITE + '/' + feed_file
        for u in sorted(indexable):
            if pages[u].lang == lang and pages[u].rss != want:
                errors.append(f'RSS autodiscovery link on {u} is {pages[u].rss}, want {want}')

    # blog index coverage
    for idx, group in ((SITE + '/blog/', en_articles), (SITE + '/ko/blog/', articles - en_articles)):
        linked = {resolve(idx, h) for h in pages[idx].links}
        for u in sorted(group - linked):
            errors.append(f'blog index {idx} does not link: {u}')

    # orphans / weak articles: inbound contextual links from other articles' <main>
    ctx_in = defaultdict(set)
    for u in articles:
        for h in pages[u].main_links:
            t = resolve(u, h)
            if t and t != u and t in articles:
                ctx_in[t].add(u)
    weak = sorted((len(ctx_in[u]), u) for u in articles if len(ctx_in[u]) < 3)
    for n, u in weak:
        errors.append(f'weak article (<3 inbound links from other articles): {u} ({n})')
    for home in (SITE + '/', SITE + '/ko/'):
        n = len({resolve(home, h) for h in pages[home].links} & articles)
        if n < 3:
            errors.append(f'home links to only {n} articles: {home}')

    # IndexNow key file: exactly one <32 hex>.txt at the root containing its own name
    keys = [f for f in os.listdir(ROOT) if re.fullmatch(r'[0-9a-f]{32}\.txt', f)]
    if len(keys) != 1:
        errors.append(f'expected one IndexNow key file at the root, found {keys}')
    elif open(os.path.join(ROOT, keys[0]), encoding='utf-8').read().strip() != keys[0][:-4]:
        errors.append(f'IndexNow key file {keys[0]} must contain only its own name')

    print(f'pages: {len(pages)}  indexable: {len(indexable)}  articles: {len(articles)}  '
          f'redirect stubs: {len(redirects)}  sitemap urls: {len(sm_urls)}  feed items: {len(feed_links)}')
    for w in warnings:
        print('WARN', w)
    for e in errors:
        print('ERROR', e)
    print(f'{len(errors)} error(s)')
    return 1 if errors else 0


if __name__ == '__main__':
    sys.exit(main())
