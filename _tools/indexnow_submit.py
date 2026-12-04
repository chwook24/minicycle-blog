#!/usr/bin/env python3
"""Tell IndexNow search engines (Bing, Naver, Yandex, Seznam, Yep) which URLs changed.

The key is the 32-hex-character .txt file at the repo root; it must be live at
https://minicycle.net/<key>.txt before anything is submitted, so only run this
after the change is published on main.

    python3 _tools/indexnow_submit.py                 # dry run: every sitemap URL
    python3 _tools/indexnow_submit.py --since HEAD~3  # dry run: pages changed since a git ref
    python3 _tools/indexnow_submit.py --url https://minicycle.net/blog/  # dry run: given URLs
    python3 _tools/indexnow_submit.py --submit        # actually send (checks the live key first)

A shared endpoint forwards the notification to every participating engine, so
one submission is enough. Submit a URL when it is new or meaningfully changed;
resubmitting unchanged URLs does not speed anything up. IndexNow does not reach
Google, which reads sitemap.xml instead.
"""
import argparse, glob, json, os, re, subprocess, sys, urllib.error, urllib.request
import xml.etree.ElementTree as ET

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
HOST = 'minicycle.net'
SITE = f'https://{HOST}'
ENDPOINT = 'https://api.indexnow.org/indexnow'
USER_AGENT = 'minicycle-indexnow/1.0'


def find_key():
    keys = [p for p in glob.glob(os.path.join(ROOT, '*.txt'))
            if re.fullmatch(r'[0-9a-f]{32}\.txt', os.path.basename(p))]
    if len(keys) != 1:
        sys.exit(f'expected exactly one IndexNow key file at the repo root, found {len(keys)}')
    key = os.path.basename(keys[0])[:-4]
    if open(keys[0], encoding='utf-8').read().strip() != key:
        sys.exit(f'{keys[0]} must contain exactly its own name without .txt')
    return key


def sitemap_urls():
    ns = {'s': 'http://www.sitemaps.org/schemas/sitemap/0.9'}
    root = ET.parse(os.path.join(ROOT, 'sitemap.xml')).getroot()
    return [n.find('s:loc', ns).text.strip() for n in root.findall('s:url', ns)]


def url_for(rel):
    rel = rel.replace(os.sep, '/')
    if rel == 'index.html':
        return SITE + '/'
    if rel.endswith('/index.html'):
        return f'{SITE}/{rel[:-len("index.html")]}'
    return f'{SITE}/{rel}'


def changed_since(ref, known):
    try:
        out = subprocess.run(['git', '-C', ROOT, 'diff', '--name-only', f'{ref}..HEAD'],
                             check=True, capture_output=True, text=True).stdout.split()
    except (OSError, subprocess.CalledProcessError) as e:
        detail = getattr(e, 'stderr', '') or e
        sys.exit(f'--since needs a git checkout with {ref!r}: {str(detail).strip().splitlines()[0]}')
    urls = {url_for(p) for p in out if p.endswith('.html')}
    return [u for u in known if u in urls]


def live_key_ok(key):
    req = urllib.request.Request(f'{SITE}/{key}.txt', headers={'User-Agent': USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status == 200 and r.read().decode('utf-8', 'replace').strip() == key
    except (urllib.error.URLError, TimeoutError, OSError):
        return False  # HTTPError is a URLError; timeouts and resets are OSErrors


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--since', help='only pages whose HTML changed between this git ref and HEAD')
    ap.add_argument('--url', action='append', default=[], help='submit this URL (repeatable)')
    ap.add_argument('--submit', action='store_true', help='send the request (default is a dry run)')
    ap.add_argument('--endpoint', default=ENDPOINT)
    args = ap.parse_args()

    key = find_key()
    known = sitemap_urls()
    if args.url:
        urls = args.url
    elif args.since:
        urls = changed_since(args.since, known)
    else:
        urls = known
    bad = [u for u in urls if not u.startswith(SITE + '/')]
    if bad:
        sys.exit(f'URLs outside {SITE}: {bad}')
    if not urls:
        print('nothing to submit')
        return 0

    payload = {'host': HOST, 'key': key, 'keyLocation': f'{SITE}/{key}.txt', 'urlList': urls}
    print(f'{len(urls)} URL(s) for {args.endpoint}:')
    for u in urls[:10]:
        print('  ', u)
    if len(urls) > 10:
        print(f'   ... and {len(urls) - 10} more')
    if not args.submit:
        print('dry run: add --submit to send (only after the key file is live on main)')
        return 0

    if not live_key_ok(key):
        sys.exit(f'{SITE}/{key}.txt is not live with the right content yet; publish main first')
    req = urllib.request.Request(args.endpoint, data=json.dumps(payload).encode(),
                                 headers={'Content-Type': 'application/json; charset=utf-8',
                                          'User-Agent': USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            print(f'HTTP {r.status}: accepted')  # 200 OK or 202 Accepted (key check pending)
            return 0
    except urllib.error.HTTPError as e:
        meaning = {400: 'bad request', 403: 'key not valid or key file not found',
                   422: 'URLs do not belong to the host or key mismatch', 429: 'too many requests'}
        print(f'HTTP {e.code}: {meaning.get(e.code, e.reason)}')
        return 1
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        reason = getattr(e, 'reason', e)
        print(f'could not reach {args.endpoint}: {reason}. Nothing was submitted; try again later.')
        return 1


if __name__ == '__main__':
    sys.exit(main())
