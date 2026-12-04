# Site tools

GitHub Pages builds this site with Jekyll, which skips folders that start with `_`,
so nothing in `_tools/` is published.

| Script | When to run |
| --- | --- |
| `python3 _tools/check_site.py` | Before every commit. It must print `0 error(s)`. |
| `python3 _tools/build_ko_feed.py` | After adding a Korean article or changing a Korean title, description or publish date. Rewrites `ko/feed.xml`. |
| `python3 _tools/indexnow_submit.py` | After a change is live on `main`. Dry run by default; add `--submit` to send. |

## Adding an article

1. Add `blog/<slug>/index.html` and `ko/blog/<slug>/index.html` with matching hreflang links.
2. Add both URLs to `sitemap.xml` with `lastmod` equal to the article's `dateModified`.
3. Add the English item to `feed.xml`, then run `_tools/build_ko_feed.py`.
4. Link the article from both blog indexes and from at least three related articles.
5. Use the WebP `<picture>` pattern for its images (see any article) and the small
   `minicycle-app-icon-96.png` / `-160.png` marks.
6. Write Korean copy, including the title and meta description, in the -요 style, with no middle
   dots (·), em dashes or tildes for ranges.
7. Run `_tools/check_site.py`.

## IndexNow (Bing, Naver, Yandex, Seznam, Yep)

The key is the 32-character `.txt` file at the repo root. It has to be live at
`https://minicycle.net/<key>.txt` before submitting, so submit only after merging to `main`:

```sh
python3 _tools/indexnow_submit.py --since <commit before the change>   # dry run
python3 _tools/indexnow_submit.py --since <commit before the change> --submit
```

The first full submission can use no `--since` (every sitemap URL). After that, send only new or
changed pages. IndexNow does not reach Google; Google reads `sitemap.xml`.
