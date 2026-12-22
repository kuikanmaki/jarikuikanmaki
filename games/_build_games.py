#!/usr/bin/env python3
"""Rebuild games/index.html from games/papers.json and the latest Zenodo version of each paper.

Edit papers.json to add a paper (id, concept DOI, GitHub folder). Re-run this script
after a new paper or a new Zenodo version. The page does not call Zenodo in the browser.

    python3 games/_build_games.py
"""

from __future__ import annotations

import html
import json
import re
import urllib.request
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parent
PAPERS_PATH = ROOT / "papers.json"
OUT_PATH = ROOT / "index.html"

SITE = "https://jarikuikanmaki.com"
PAGE = f"{SITE}/games/"
ORCID = "https://orcid.org/0009-0007-3667-0355"
UA = "ExactDiscreteGames/1.0 (+https://jarikuikanmaki.com/games/)"

LICENSE_URLS = {
    "cc-by-4.0": "https://creativecommons.org/licenses/by/4.0/",
    "cc-by-4.0-license": "https://creativecommons.org/licenses/by/4.0/",
}


def fetch_json(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=45) as resp:
        return json.loads(resp.read().decode("utf-8"))


def concept_recid(concept_doi: str) -> str:
    recid = concept_doi.rsplit(".", 1)[-1].strip()
    if not recid.isdigit():
        raise SystemExit(f"Concept DOI has no Zenodo record id: {concept_doi}")
    return recid


def fetch_latest(concept_doi: str) -> dict:
    recid = concept_recid(concept_doi)
    url = f"https://zenodo.org/api/records/{recid}/versions/latest"
    try:
        record = fetch_json(url)
    except Exception:
        record = fetch_json(f"https://zenodo.org/api/records/{recid}")
    meta = record.get("metadata") or {}
    if not meta.get("title") or not meta.get("doi"):
        raise SystemExit(f"Zenodo record for {concept_doi} has no title or DOI")
    return record


def plain_text(fragment: str) -> str:
    text = re.sub(r"(?i)<br\s*/?>", " ", fragment or "")
    text = re.sub(r"(?i)</p>\s*<p[^>]*>", " ", text)
    text = re.sub(r"<[^>]+>", "", text)
    text = html.unescape(text).replace("\xa0", " ")
    return re.sub(r"\s+", " ", text).strip()


def natural_name(zenodo_name: str) -> str:
    """'Kulhia, Jaakko' → 'Jaakko Kulhia'. Leave names without a comma unchanged."""
    if "," not in zenodo_name:
        return zenodo_name.strip()
    family, given = zenodo_name.split(",", 1)
    return f"{given.strip()} {family.strip()}"


def format_date(iso: str) -> str:
    year, month, day = (int(part) for part in iso.split("-")[:3])
    return date(year, month, day).strftime("%-d %B %Y")


def bibtex_escape(value: str) -> str:
    return (
        value.replace("\\", "\\textbackslash{}")
        .replace("{", "\\{")
        .replace("}", "\\}")
        .replace("&", "\\&")
    )


def citation_text(authors_inverted: list[str], year: str, title: str, doi: str) -> str:
    natural = [natural_name(name) for name in authors_inverted]
    if len(natural) == 1:
        byline = natural[0]
    elif len(natural) == 2:
        # Chicago: Family, Given, and Given Family
        first = authors_inverted[0].strip()
        if "," in first:
            byline = f"{first}, and {natural[1]}"
        else:
            byline = f"{natural[0]} and {natural[1]}"
    else:
        byline = ", ".join(natural[:-1]) + ", and " + natural[-1]
    return f'{byline}. {year}. “{title}.” Zenodo. https://doi.org/{doi}'


def bibtex(key: str, authors_inverted: list[str], year: str, title: str, doi: str) -> str:
    author = " and ".join(name.strip() for name in authors_inverted)
    return "\n".join(
        [
            f"@misc{{{key},",
            f"  author = {{{bibtex_escape(author)}}},",
            f"  title = {{{bibtex_escape(title)}}},",
            f"  year = {{{year}}},",
            "  publisher = {Zenodo},",
            f"  doi = {{{doi}}},",
            f"  url = {{https://doi.org/{doi}}}",
            "}",
        ]
    )


def bibtex_key(authors_inverted: list[str], year: str, paper_id: str) -> str:
    family = authors_inverted[0].split(",", 1)[0].strip().lower()
    family = family.replace("ä", "a").replace("ö", "o").replace("å", "a")
    family = re.sub(r"[^a-z0-9]", "", family) or "paper"
    return f"{family}{year}{paper_id.replace('-', '')}"


def source_urls(stub: dict, record: dict, repo: str, branch: str) -> tuple[str, str]:
    archive = (stub.get("archive_file") or "").strip()
    if archive:
        recid = record.get("id")
        if not recid:
            raise SystemExit(f"{stub['id']} latest record has no id")
        url = f"https://zenodo.org/records/{recid}/files/{archive}?download=1"
        return url, url
    folder = (stub.get("github_folder") or "").strip("/")
    if not folder:
        raise SystemExit(f"{stub['id']} needs github_folder or archive_file")
    return f"{repo}/tree/{branch}/{folder}", f"{repo}/tree/{branch}/{folder}/lean"


def models_sentence(models: list[str]) -> str:
    names = [name.strip() for name in models if name and name.strip()]
    if not names:
        return ""
    if len(names) == 1:
        listed = names[0]
    elif len(names) == 2:
        listed = f"{names[0]} and {names[1]}"
    else:
        listed = ", ".join(names[:-1]) + ", and " + names[-1]
    return f"Created using {listed}."


def load_papers() -> list[dict]:
    catalog = json.loads(PAPERS_PATH.read_text(encoding="utf-8"))
    repo = catalog["github_repo"].rstrip("/")
    branch = catalog.get("github_branch") or "main"
    rows = []
    for stub in catalog["papers"]:
        record = fetch_latest(stub["concept_doi"])
        meta = record["metadata"]
        authors = [c.get("name") or "" for c in meta.get("creators") or [] if c.get("name")]
        if not authors:
            raise SystemExit(f"{stub['id']} has no creators")
        doi = meta["doi"]
        published = meta.get("publication_date") or ""
        if len(published) < 10:
            raise SystemExit(f"{stub['id']} has no publication date")
        programs_url, lean_url = source_urls(stub, record, repo, branch)
        license_id = (meta.get("license") or {}).get("id") or ""
        rows.append(
            {
                "id": stub["id"],
                "order": int(stub.get("order") or 0),
                "title": meta["title"].strip(),
                "authors": authors,
                "date": published[:10],
                "date_label": format_date(published[:10]),
                "year": published[:4],
                "abstract": plain_text(meta.get("description") or ""),
                "doi": doi,
                "concept_doi": record.get("conceptdoi") or stub["concept_doi"],
                "zenodo_url": f"https://doi.org/{doi}",
                "license_url": LICENSE_URLS.get(license_id, ""),
                "programs_url": programs_url,
                "lean_url": lean_url,
                "models": [str(name).strip() for name in stub.get("models") or [] if str(name).strip()],
            }
        )
        print(f"{stub['id']}: {doi} ({published[:10]})")
    rows.sort(key=lambda row: row["order"])
    rows.sort(key=lambda row: row["date"], reverse=True)
    return rows


def article_html(row: dict) -> str:
    authors = " · ".join(html.escape(natural_name(name)) for name in row["authors"])
    cite = citation_text(row["authors"], row["year"], row["title"], row["doi"])
    bib = bibtex(
        bibtex_key(row["authors"], row["year"], row["id"]),
        row["authors"],
        row["year"],
        row["title"],
        row["doi"],
    )
    payload = html.escape(cite + "\n\n" + bib)
    share = html.escape(f"{PAGE}#{row['id']}")
    models = models_sentence(row.get("models") or [])
    models_html = (
        f'\n            <p class="mt-1 text-sm text-muted-foreground">{html.escape(models)}</p>'
        if models
        else ""
    )
    return f"""
          <article id="{html.escape(row['id'])}" class="games-card scroll-mt-28 border-t border-border py-10 sm:py-12">
            <p class="text-xs font-semibold uppercase tracking-[0.18em] text-accent">Preprint · {html.escape(row['date_label'])}</p>
            <h2 class="mt-3 font-display text-2xl font-bold leading-tight sm:text-3xl">{html.escape(row['title'])}</h2>
            <p class="mt-3 text-sm text-muted-foreground">{authors}</p>{models_html}
            <p class="mt-4 max-w-3xl text-base leading-relaxed text-muted-foreground">{html.escape(row['abstract'])}</p>
            <div class="mt-6 flex flex-col gap-3 sm:flex-row sm:flex-wrap">
              <a class="btn btn-primary" href="{html.escape(row['zenodo_url'])}" target="_blank" rel="noopener noreferrer">Preprint</a>
              <a class="btn btn-outline" href="{html.escape(row['programs_url'])}" target="_blank" rel="noopener noreferrer">Programs</a>
              <a class="btn btn-outline" href="{html.escape(row['lean_url'])}" target="_blank" rel="noopener noreferrer">Lean proofs</a>
              <button type="button" class="btn btn-outline" data-games-cite>Cite</button>
              <button type="button" class="btn btn-outline" data-games-share data-share-url="{share}">Share</button>
            </div>
            <pre class="games-cite-payload" hidden>{payload}</pre>
            <p class="games-action-status mt-3 text-sm text-muted-foreground" aria-live="polite"></p>
          </article>"""


def json_ld(rows: list[dict]) -> str:
    articles = []
    for row in rows:
        authors = []
        for name in row["authors"]:
            person = {"@type": "Person", "name": natural_name(name)}
            if name.endswith("Kuikanmäki") or "Kuikanm" in name:
                person["url"] = f"{SITE}/"
                person["sameAs"] = ORCID
            authors.append(person)
        article = {
            "@type": "ScholarlyArticle",
            "@id": f"{PAGE}#{row['id']}",
            "headline": row["title"],
            "name": row["title"],
            "abstract": row["abstract"],
            "description": row["abstract"],
            "datePublished": row["date"],
            "inLanguage": "en",
            "url": f"{PAGE}#{row['id']}",
            "sameAs": row["zenodo_url"],
            "author": authors,
            "publisher": {"@type": "Organization", "name": "Zenodo", "url": "https://zenodo.org"},
            "identifier": [
                {"@type": "PropertyValue", "propertyID": "DOI", "value": row["doi"]},
                {"@type": "PropertyValue", "propertyID": "DOI", "value": row["concept_doi"]},
            ],
            "isPartOf": {"@id": PAGE},
            "hasPart": [
                {
                    "@type": "SoftwareSourceCode",
                    "name": "Programs",
                    "codeRepository": row["programs_url"],
                    "programmingLanguage": "Python",
                },
                {
                    "@type": "SoftwareSourceCode",
                    "name": "Lean proofs",
                    "codeRepository": row["lean_url"],
                    "programmingLanguage": "Lean",
                },
            ],
        }
        if row["license_url"]:
            article["license"] = row["license_url"]
        models = row.get("models") or []
        if models:
            article["creditText"] = models_sentence(models)
            article["additionalProperty"] = [
                {"@type": "PropertyValue", "propertyID": "aiModel", "name": "AI model", "value": name}
                for name in models
            ]
        articles.append(article)
    graph = {
        "@context": "https://schema.org",
        "@graph": [
            {
                "@type": "CollectionPage",
                "@id": PAGE,
                "url": PAGE,
                "name": "Exact Discrete Games",
                "description": "Exact closed-form solutions of discrete games.",
                "creditText": "The research on this page is created using Claude AI models.",
                "inLanguage": "en",
                "isPartOf": {"@type": "WebSite", "name": "Jari Kuikanmäki", "url": f"{SITE}/"},
                "author": {
                    "@type": "Person",
                    "name": "Jari Kuikanmäki",
                    "url": f"{SITE}/",
                    "sameAs": ORCID,
                },
                "hasPart": [{"@id": f"{PAGE}#{row['id']}"} for row in rows],
            },
            *articles,
        ],
    }
    raw = json.dumps(graph, ensure_ascii=False, indent=2)
    return raw.replace("<", "\\u003c")


PAGE_TEMPLATE = """<!doctype html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />

  <title>Exact Discrete Games — Jari Kuikanmäki</title>
  <meta name="description" content="Exact closed-form solutions to discrete games under uncertainty, by Jaakko Kulhia and Jari Kuikanmäki. Preprints, programs, and Lean proofs." />
  <meta name="author" content="Jari Kuikanmäki" />
  <meta name="robots" content="index, follow" />
  <link rel="canonical" href="https://jarikuikanmaki.com/games/" />

  <meta property="og:title" content="Exact Discrete Games — Jari Kuikanmäki" />
  <meta property="og:description" content="Exact closed-form solutions to discrete games under uncertainty. Preprints, programs, and Lean proofs." />
  <meta property="og:type" content="website" />
  <meta property="og:url" content="https://jarikuikanmaki.com/games/" />
  <meta property="og:site_name" content="Jari Kuikanmäki" />
  <meta property="og:image" content="https://jarikuikanmaki.com/assets/img/index-preview-card.jpg" />
  <meta property="og:image:alt" content="Exact Discrete Games — Jari Kuikanmäki" />

  <meta name="twitter:card" content="summary_large_image" />
  <meta name="twitter:title" content="Exact Discrete Games — Jari Kuikanmäki" />
  <meta name="twitter:description" content="Exact closed-form solutions to discrete games under uncertainty. Preprints, programs, and Lean proofs." />
  <meta name="twitter:image" content="https://jarikuikanmaki.com/assets/img/index-preview-card.jpg" />

  <link rel="icon" type="image/png" sizes="32x32" href="/assets/img/favicon-32.png" />
  <link rel="apple-touch-icon" sizes="180x180" href="/assets/img/apple-touch-icon.png" />

  <script type="application/ld+json">
  __JSON_LD__
  </script>

  <script src="https://cdn.tailwindcss.com"></script>
  <script>
    tailwind.config = {
      theme: {
        extend: {
          fontFamily: {
            sans:    ['Inter', 'ui-sans-serif', 'system-ui', 'sans-serif'],
            display: ['"Space Grotesk"', 'Inter', 'sans-serif'],
          },
          colors: {
            background: 'hsl(var(--background))',
            foreground: 'hsl(var(--foreground))',
            card:       'hsl(var(--card))',
            border:     'hsl(var(--border))',
            accent:     'hsl(var(--accent))',
            muted: { foreground: 'hsl(var(--muted-foreground))' },
          },
        },
      },
    };
  </script>

  <link rel="preconnect" href="https://fonts.googleapis.com" />
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
  <link href="https://fonts.googleapis.com/css2?family=Inter:ital,wght@0,400;0,500;0,600;0,700;1,400;1,500;1,600&family=Space+Grotesk:wght@500;600;700&display=swap" rel="stylesheet" />
  <link rel="stylesheet" href="/styles.css?v=20261211a" />

  <script async src="https://www.googletagmanager.com/gtag/js?id=G-L17YYREQ51"></script>
  <script>
    window.dataLayer = window.dataLayer || [];
    function gtag(){dataLayer.push(arguments);}
    gtag('js', new Date());
    gtag('config', 'G-L17YYREQ51');
  </script>
  <script>
  !function(f,b,e,v,n,t,s)
  {if(f.fbq)return;n=f.fbq=function(){n.callMethod?
  n.callMethod.apply(n,arguments):n.queue.push(arguments)};
  if(!f._fbq)f._fbq=n;n.push=n;n.loaded=!0;n.version='2.0';
  n.queue=[];t=b.createElement(e);t.async=!0;
  t.src=v;s=b.getElementsByTagName(e)[0];
  s.parentNode.insertBefore(t,s)}(window, document,'script',
  'https://connect.facebook.net/en_US/fbevents.js');
  fbq('init', '977885917988328');
  fbq('track', 'PageView');
  </script>
</head>

<body class="games-page bg-background text-foreground font-sans overflow-x-hidden">
  <noscript><img height="1" width="1" style="display:none" src="https://www.facebook.com/tr?id=977885917988328&ev=PageView&noscript=1" alt="" /></noscript>

  <div id="site-header"></div>

  <main>
    <section id="top">
      <div class="container-narrow py-16 sm:py-24">
        <div class="mx-auto max-w-3xl">
          <span class="eyebrow">Artificial intelligence research</span>
          <h1 class="mt-6 font-display text-4xl font-bold leading-[1.05] sm:text-5xl lg:text-6xl">Exact Discrete Games</h1>
          <p class="mt-6 max-w-3xl text-base leading-relaxed text-muted-foreground sm:text-lg">
            Exact closed-form solutions of discrete games.
            Each preprint is paired with the programs that compute its results and the Lean proofs that check them.
          </p>
          <p class="mt-4 max-w-3xl text-base leading-relaxed text-muted-foreground sm:text-lg">
            The research on this page is created using Claude AI models.
          </p>
        </div>
      </div>
    </section>

    <section id="papers" aria-label="Preprints">
      <div class="container-narrow pb-16 sm:pb-24">
        <div class="mx-auto max-w-3xl">
          __ARTICLES__
        </div>
      </div>
    </section>
  </main>

  <div id="site-footer"></div>

  <script>
    (async () => {
      const load = async (id, url) => {
        const res = await fetch(url, { cache: "no-cache" });
        document.getElementById(id).innerHTML = await res.text();
      };
      await Promise.all([
        load("site-header", "/header.html"),
        load("site-footer", "/footer.html"),
      ]);
      document.querySelectorAll('a[href="/games/"]').forEach((a) => a.setAttribute("aria-current", "page"));
      document.dispatchEvent(new Event("site-partials-loaded"));
    })();

    async function copyText(text) {
      try {
        if (navigator.clipboard && navigator.clipboard.writeText) {
          await navigator.clipboard.writeText(text);
          return;
        }
      } catch (err) {}
      const area = document.createElement("textarea");
      area.value = text;
      area.setAttribute("readonly", "");
      area.style.position = "fixed";
      area.style.left = "-9999px";
      document.body.appendChild(area);
      area.select();
      const ok = document.execCommand("copy");
      area.remove();
      if (!ok) throw new Error("copy failed");
    }

    function flash(button, message) {
      const card = button.closest("article");
      const status = card && card.querySelector(".games-action-status");
      if (!status) return;
      status.textContent = message;
      window.setTimeout(() => {
        if (status.textContent === message) status.textContent = "";
      }, 2000);
    }

    document.addEventListener("click", async (event) => {
      const cite = event.target.closest("[data-games-cite]");
      const share = event.target.closest("[data-games-share]");
      const button = cite || share;
      if (!button) return;
      const card = button.closest("article");
      try {
        if (cite) {
          const payload = card.querySelector(".games-cite-payload");
          await copyText(payload ? payload.textContent.trim() : "");
          flash(button, "Citation copied.");
        } else {
          await copyText(button.getAttribute("data-share-url") || "");
          flash(button, "Link copied.");
        }
      } catch (err) {
        flash(button, "Could not copy.");
      }
    });
  </script>
  <script src="/data/origins-editions.js"></script>
  <script src="/script.js?v=20261116a"></script>
</body>
</html>
"""


def main() -> None:
    rows = load_papers()
    if not rows:
        raise SystemExit("No papers in games/papers.json")
    page = PAGE_TEMPLATE.replace("__JSON_LD__", json_ld(rows)).replace(
        "__ARTICLES__", "\n".join(article_html(row) for row in rows)
    )
    OUT_PATH.write_text(page, encoding="utf-8")
    print(f"Wrote {OUT_PATH} ({len(rows)} papers)")


if __name__ == "__main__":
    main()
