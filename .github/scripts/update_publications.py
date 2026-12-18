"""Update the lab's publication list and news from ResearchMap."""

from datetime import date, datetime
import hashlib
import html
import json
import os
from pathlib import Path
import re
import subprocess
from urllib.parse import quote, unquote
from zoneinfo import ZoneInfo


FETCH = Path(__file__).with_name("fetch_researchmap.sh")
BASE = "https://api.researchmap.jp/kosuke-mitarai"
ARXIV = re.compile(
    r"(?:https?://(?:www\.)?arxiv\.org/(?:abs|pdf)/)?(?:arxiv:)?"
    r"(\d{4}\.\d{4,5}|[a-z.-]+/\d{7})(?:v\d+)?(?:\.pdf)?(?:[?#].*)?", re.I
)
DOI = re.compile(r"(?:https?://(?:dx\.)?doi\.org/|doi:\s*)?(10\.\d{4,9}/\S+)", re.I)
PENDING = "<!-- pending publication date -->"


def fetch(resource):
    items = []
    total = None
    url = f"{BASE}/{resource}"
    while True:
        response = json.loads(subprocess.check_output(["bash", FETCH, url]))
        page = response["items"]
        if total is None:
            total = response.get("total_items", len(page))
        if (
            not page
            or response.get("total_items", total) != total
            or len(items) + len(page) > total
            or response.get("@type", resource) != resource
        ):
            raise ValueError(f"Empty or inconsistent ResearchMap response for {resource}")
        items.extend(page)
        if len(items) == total:
            break
        url = f"{BASE}/{resource}?start={len(items) + 1}"

    ids = [item["@id"] for item in items if "@id" in item]
    if len(ids) != len(set(ids)):
        raise ValueError(f"Overlapping ResearchMap pages for {resource}")
    return items


def clean(value):
    if value is None or value == "null":
        return ""
    return " ".join(str(value).split())


def markdown(value):
    # ResearchMap text must not become HTML, Liquid tags or Markdown links.
    text = html.escape(value, quote=False).replace("{", "&#123;")
    return re.sub(r"([\\\[\]*_`])", r"\\\1", text)


def identifier(value):
    value = unquote(value)
    if match := ARXIV.fullmatch(value):
        return "https://arxiv.org/abs/" + match[1]
    if match := DOI.fullmatch(value):
        return "https://doi.org/" + quote(match[1], safe="/:._+-")
    return ""


def paper_url(item, kind):
    values = (item.get("identifiers") or {}).get(kind) or []
    if isinstance(values, str):
        values = [values]
    links = item.get("see_also") or []
    prefix = "https://doi.org/" if kind == "doi" else "https://arxiv.org/abs/"
    for value in [*values, *(link.get("@id") for link in links)]:
        url = identifier(clean(value))
        if url.startswith(prefix):
            return url
    return ""


def localized(item, field, language):
    values = item.get(field) or {}
    return values.get(language) or values.get("en") or values.get("ja")


def citation(item, language, url, preprint=False):
    title = clean(localized(item, "paper_title", language))
    authors = [clean(author.get("name")) for author in localized(item, "authors", language) or []]
    if not title or not authors or not all(authors):
        raise ValueError(f"Missing title or authors for {item.get('@id', title)}")

    if not url:
        for link in item.get("see_also") or []:
            href = clean(link.get("@id"))
            if link.get("label") == "url" and re.match(r"https?://[^/ ]+", href):
                url = quote(href, safe=":/?&=+#%,@")
                break

    label = markdown(title)
    if url:
        label = f"[{label}]({url})"
    fields = [markdown(", ".join(authors)), label]
    if preprint:
        fields.append("arXiv:" + url.removeprefix("https://arxiv.org/abs/"))
    else:
        journal = markdown(clean(localized(item, "publication_name", language)))
        volume = markdown(clean(item.get("volume")))
        page = markdown(clean(item.get("starting_page")))
        if language == "ja" and not (volume and page):
            fields.reverse()  # Preserve the existing format for unnumbered articles.
        if volume:
            journal = f"{journal} **{volume}**".strip()
        fields.extend([journal, page])
    line = "- " + ", ".join(filter(None, fields))
    published = clean(item.get("publication_date"))
    if re.match(r"^\d{4}(-|$)", published):
        line += f" ({published[:4]})"
    return line, title, published


def known_links(page, posts):
    # Only prior publication announcements count. Conference reports also link to papers.
    lines = [line for line in page.splitlines() if PENDING not in line]
    for path in posts.glob("*.md"):
        text = path.read_text()
        if re.search(r"""^title:\s*["']?New (?:publication|preprint)\b""", text, re.M):
            lines.extend(text.splitlines())
    return {
        identifier(url).casefold()
        for line in lines
        for url in re.findall(r"\]\((https?://[^)]+)\)", line)
    }


def announcement(title, url, published, preprint, journal):
    kind = "preprint" if preprint else "publication"
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", title).strip("-")[:120]
    suffix = hashlib.sha256(url.casefold().encode()).hexdigest()[:10]
    filename = f"{published}-{slug or kind}-{suffix}.md"
    heading = json.dumps(f"New {kind}: {title}", ensure_ascii=False)
    if preprint:
        body = f'"{markdown(title)}" is now available on [arXiv]({url}).'
    elif journal:
        body = f'"{markdown(title)}" has been published in [{markdown(journal)}]({url}).'
    else:
        body = f'Our paper "[{markdown(title)}]({url})" has been published.'
    return filename, f"---\ntitle: {heading}\n---\n\n{body}\n"


def update(root, papers, misc, *, today=None):
    today = today or datetime.now(ZoneInfo("Asia/Tokyo")).date()
    page = root / "publications.md"
    posts = root / "_posts"
    previous = page.read_text()
    known = known_links(previous, posts)
    listed = set()
    news = {}
    sections = {"Peer-reviewed": [], "arXiv preprints": [], "解説/総説": []}

    def add_paper(item, url, preprint=False):
        if url and url.casefold() in listed:
            return
        listed.add(url.casefold())
        line, title, published = citation(item, "en", url, preprint)
        if url and url.casefold() not in known:
            try:
                day = date.fromisoformat(published)
            except ValueError:
                day = None
            if not day or day.isoformat() != published or day > today:
                # Jekyll ignores future posts. Recheck these and partial dates on the next run.
                line += " " + PENDING
            else:
                journal = clean(localized(item, "publication_name", "en"))
                name, content = announcement(title, url, published, preprint, journal)
                if (posts / name).exists() or name in news:
                    raise ValueError(f"Refusing to overwrite {name}")
                news[name] = content
                known.add(url.casefold())
        sections["arXiv preprints" if preprint else "Peer-reviewed"].append(line)

    for item in papers:
        add_paper(item, paper_url(item, "doi"))
    for item in misc:
        titles = item.get("paper_title") or {}
        if not (titles.get("en") or titles.get("ja")):
            raise ValueError(f"Missing misc title for {item.get('@id')}")
        if url := paper_url(item, "arxiv_id"):
            add_paper(item, url, preprint=True)
        if titles.get("ja"):
            line, _, _ = citation(item, "ja", paper_url(item, "doi"))
            sections["解説/総説"].append(line)

    lines = ["---", "layout: page", "title: Publications", "---"]
    for heading, entries in sections.items():
        if not entries and f"## {heading}\n\n- " in previous:
            raise ValueError(f"Refusing to empty section: {heading}")
        lines.extend(["", f"## {heading}", "", *entries])
    for name, content in news.items():
        with (posts / name).open("x") as post:
            post.write(content)
    page.write_text("\n".join(lines) + "\n")
    return (f"{len(sections['Peer-reviewed'])} papers, {len(sections['arXiv preprints'])} preprints, "
            f"{len(sections['解説/総説'])} articles, {len(news)} new posts.")


def main(root):
    try:
        papers = fetch("published_papers")
        misc = fetch("misc")
    except subprocess.CalledProcessError as error:
        if error.returncode != 75:
            raise
        message = ("ResearchMap unavailable after three attempts. Publications and news "
                   "were left unchanged. The next daily run will retry.")
        print("::warning::" + message)
    else:
        message = update(root, papers, misc)
        print(message)
    if summary := os.getenv("GITHUB_STEP_SUMMARY"):
        with open(summary, "a") as stream:
            print(message, file=stream)


if __name__ == "__main__":
    main(Path.cwd())
