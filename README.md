# Levenmouth Kindle paper

A daily local paper for a jailbroken Kindle Touch, built from [kindle-hub](https://github.com/thirstyrhino/kindle-hub). Source: [conngrok/levenmouth-kindle-paper](https://github.com/conngrok/levenmouth-kindle-paper). GitHub Actions writes a 600×800 page; the Kindle’s TRMNL KOReader plugin fetches it over Wi-Fi.

This repository is **public on purpose**. It is **not** The Fife Gazette website and must not be put behind that site’s password.

## What is on the paper

- Weather for Leven and Methil (Open-Meteo)
- Headlines around Methil, Leven, Buckhaven, Kennoway, Windygates, East Wemyss and the rest of Levenmouth
- A schools and nurseries screen, from public Fife Council news and (when the page is reachable) the public emergency closures list
- A short “might affect Fife” note only when a story clearly could affect Fife or Fife schools as a whole

There is no national BBC UK section, no Indian markets screen, and no private calendar or email. Individual children are never named. The live official closures page is [fife.gov.uk/closures](https://www.fife.gov.uk/closures).

## For the Kindle

Once GitHub Pages is serving this repo, the TRMNL plugin **Base URL** is:

`https://conngrok.github.io/levenmouth-kindle-paper`

(no trailing slash). Put any word in `apikey.txt`. Then: Settings → Device → Auto suspend timeout → disable; Tools → More tools → Keep alive → enable; Tools → TRMNL Display → Start dashboard.

## Builds

The live site is published from the `gh-pages` branch. The workflow file that would rebuild it every morning and every 30 minutes is in `tools/github-actions-build.yml`. It could not be added under `.github/workflows/` yet because the GitHub token used here does not have the `workflow` scope. Once a token with that scope is available, copy that file to `.github/workflows/build.yml` and push; then scheduled builds will start.

Until then, the paper is live but will not update by itself. To add or drop a public RSS feed later, edit `config.yaml`.

An OpenRouter key is optional (`OPENROUTER_API_KEY`). Without it, the paper lists filtered headlines instead of writing an AI brief.

## Sources

Used when they answered successfully:

- [BBC Edinburgh, East & Fife](https://feeds.bbci.co.uk/news/scotland/edinburgh_east_and_fife/rss.xml) (filtered to Levenmouth / Fife-wide)
- [Fife Today RSS](https://www.fifetoday.co.uk/rss)
- [Fife Council news RSS](https://www.fife.gov.uk/news/rss/rss-news)
- Weather from [Open-Meteo](https://open-meteo.com)

Tried and not used as a regular feed: Education Scotland and Parent Club have no working RSS; most Fife Today section feeds were empty; the Fife Council closures HTML page is often behind a bot check, so the paper links to it when it cannot be read automatically. Individual school websites are not scraped.

## Credits

Based on kindle-hub by thirstyrhino, KOReader, and the [TRMNL KOReader plugin](https://github.com/usetrmnl/trmnl-koreader). Weather by Open-Meteo. Typeface: Inter (SIL Open Font License).
