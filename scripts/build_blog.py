import datetime
import html
import os
import re
import xml.etree.ElementTree as ET
from pathlib import Path

BASE_URL = "https://www.digitalpractises.com"
POSTS_DIR = Path("content/posts")
OUT_DIR = Path("blog")
SITEMAP_PATH = Path("sitemap.xml")


def parse_frontmatter(raw: str):
    match = re.match(r"^---\s*\r?\n([\s\S]*?)\r?\n---\s*\r?\n?([\s\S]*)$", raw)
    if not match:
        return {}, raw
    meta = {}
    for line in match.group(1).splitlines():
        if ":" not in line:
            continue
        k, v = line.split(":", 1)
        meta[k.strip()] = v.strip().strip('"').strip("'")
    return meta, match.group(2)


def markdown_to_html(md: str) -> str:
    # Normalize relative CMS media paths for nested /blog/<slug>/ pages
    md = re.sub(r"\]\((?:\./)?(assests|public|images)/", r"](/\1/", md)

    lines = md.splitlines()
    out = []
    in_ul = False
    in_ol = False
    in_bq = False
    bq_lines = []
    para = []
    i = 0

    def flush_para():
        nonlocal para
        if para:
            text = " ".join(para).strip()
            if text:
                out.append(f"<p>{inline_md(text)}</p>")
            para = []

    def close_lists():
        nonlocal in_ul, in_ol
        if in_ul:
            out.append("</ul>")
            in_ul = False
        if in_ol:
            out.append("</ol>")
            in_ol = False

    def flush_bq():
        nonlocal in_bq, bq_lines
        if in_bq:
            raw_bq = " ".join(bq_lines).strip()
            cta_html = ""
            match = re.search(r"\s*\[([^\]]+)\]\(([^)]+)\)\s*$", raw_bq)
            if match:
                label, url = match.group(1), match.group(2)
                raw_bq = raw_bq[: match.start()].rstrip()
                cta_html = (
                    f'<div class="cta-row"><a class="btn" href="{html.escape(url)}" '
                    f'target="_blank" rel="noopener noreferrer">{inline_md(label)}</a></div>'
                )
            parts = []
            if raw_bq:
                parts.append(f"<blockquote>{inline_md(raw_bq)}</blockquote>")
            if cta_html:
                parts.append(cta_html)
            if parts:
                out.append("\n".join(parts))
            bq_lines = []
            in_bq = False


    def is_table_row(s: str) -> bool:
        return s.startswith("|") and s.endswith("|") and s.count("|") >= 2

    def is_table_sep(s: str) -> bool:
        cells = [c.strip() for c in s.strip("|").split("|")]
        return len(cells) >= 2 and all(re.fullmatch(r":?-{3,}:?", c) for c in cells)

    def inline_md(s: str) -> str:
        s = re.sub(r"!\[([^\]]*)\]\(([^)]+)\)", r'<img src="\2" alt="\1" loading="lazy" />', s)
        s = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r'<a href="\2" rel="noopener noreferrer">\1</a>', s)
        s = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", s)
        s = re.sub(r"\*([^*]+)\*", r"<em>\1</em>", s)
        s = re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
        return s

    while i < len(lines):
        stripped = lines[i].strip()

        if not stripped:
            flush_para()
            close_lists()
            flush_bq()
            i += 1
            continue

        # Blockquote lines
        if stripped.startswith(">"):
            flush_para()
            close_lists()
            in_bq = True
            bq_lines.append(re.sub(r"^>\s?", "", stripped))
            i += 1
            continue
        else:
            flush_bq()

        # Markdown pipe tables
        if is_table_row(stripped) and i + 1 < len(lines) and is_table_sep(lines[i + 1].strip()):
            flush_para()
            close_lists()
            headers = [c.strip() for c in stripped.strip("|").split("|")]
            i += 2
            rows = []
            while i < len(lines) and is_table_row(lines[i].strip()):
                rows.append([c.strip() for c in lines[i].strip("|").split("|")])
                i += 1

            th_html = "".join(f"<th>{inline_md(h)}</th>" for h in headers)
            tr_html = "".join(
                "<tr>" + "".join(f"<td>{inline_md(c)}</td>" for c in r) + "</tr>"
                for r in rows
            )
            out.append(
                f'<div class="table-wrap"><table><thead><tr>{th_html}</tr></thead><tbody>{tr_html}</tbody></table></div>'
            )
            continue

        # Standalone CTA link line -> styled button
        cta_match = re.fullmatch(r"\[([^\]]+)\]\(([^)]+)\)", stripped)
        if cta_match:
            flush_para()
            close_lists()
            label, url = cta_match.group(1), cta_match.group(2)
            out.append(
                f'<div class="cta-row"><a class="btn" href="{html.escape(url)}" target="_blank" rel="noopener noreferrer">{inline_md(label)}</a></div>'
            )
            i += 1
            continue

        h_match = re.match(r"^(#{1,4})\s+(.+)$", stripped)
        if h_match:
            flush_para()
            close_lists()
            level = len(h_match.group(1))
            out.append(f"<h{level}>{inline_md(h_match.group(2))}</h{level}>")
            i += 1
            continue

        ul_match = re.match(r"^[-*+]\s+(.+)$", stripped)
        if ul_match:
            flush_para()
            if in_ol:
                out.append("</ol>")
                in_ol = False
            if not in_ul:
                out.append("<ul>")
                in_ul = True
            out.append(f"<li>{inline_md(ul_match.group(1))}</li>")
            i += 1
            continue

        ol_match = re.match(r"^\d+\.\s+(.+)$", stripped)
        if ol_match:
            flush_para()
            if in_ul:
                out.append("</ul>")
                in_ul = False
            if not in_ol:
                out.append("<ol>")
                in_ol = True
            out.append(f"<li>{inline_md(ol_match.group(1))}</li>")
            i += 1
            continue

        para.append(stripped)
        i += 1

    flush_para()
    close_lists()
    flush_bq()
    return "\n".join(out)


def make_excerpt(body: str, limit: int = 155) -> str:
    plain = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", body)
    plain = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", plain)
    plain = re.sub(r"[#*_`>~-]+", " ", plain)
    plain = re.sub(r"\s+", " ", plain).strip()
    return plain[:limit].rsplit(" ", 1)[0] + ("…" if len(plain) > limit else "")


def render_page(title, description, category, date_str, canonical_url, og_image, body_html):
    esc_title = html.escape(title)
    esc_desc = html.escape(description)
    esc_cat = html.escape(category or "BLOG")
    esc_date = html.escape(date_str)
    og_tag = f'<meta property="og:image" content="{html.escape(og_image)}">' if og_image else ""
    cover_tag = (
        f'<figure class="cover"><img src="{html.escape(og_image)}" alt="{esc_title}" loading="eager" /></figure>'
        if og_image else ""
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{esc_title} — Digital Practises</title>
  <meta name="description" content="{esc_desc}" />
  <link rel="canonical" href="{canonical_url}" />
  <meta property="og:type" content="article" />
  <meta property="og:title" content="{esc_title}" />
  <meta property="og:description" content="{esc_desc}" />
  <meta property="og:url" content="{canonical_url}" />
  {og_tag}
  <link rel="preconnect" href="https://fonts.googleapis.com" />
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
  <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=Plus+Jakarta+Sans:wght@500;600;700&display=swap" rel="stylesheet" />
  <style>
    body {{ margin: 0; background: #050505; color: #f4f4f5; font-family: "Plus Jakarta Sans", "Inter", sans-serif; line-height: 1.75; }}
    .wrap {{ max-width: 820px; margin: 0 auto; padding: 48px 24px 96px; }}
    .topbar {{ display: flex; justify-content: space-between; align-items: center; gap: 16px; margin-bottom: 40px; font-size: 14px; }}
    .topbar a {{ color: #d6bceb; text-decoration: none; }}
    .badge {{ display: inline-block; border: 1px solid rgba(157,121,188,0.45); color: #e2c7fa; border-radius: 999px; padding: 4px 12px; font-size: 11px; font-weight: 600; letter-spacing: 0.06em; text-transform: uppercase; }}
    h1 {{ font-size: clamp(2rem, 4.5vw, 3rem); line-height: 1.12; letter-spacing: -0.03em; margin: 16px 0 12px; color: #fff; }}
    .meta {{ color: #a1a1aa; font-size: 13px; margin-bottom: 32px; }}
    .article {{ background: rgba(157,121,188,0.14); border: 1px solid rgba(157,121,188,0.32); border-radius: 16px; padding: 32px; }}
    .article h2, .article h3, .article h4 {{ color: #e2c7fa; margin-top: 28px; margin-bottom: 10px; line-height: 1.25; }}
    .article p, .article ul, .article ol {{ margin-bottom: 16px; }}
    .article img {{ max-width: 100%; height: auto; border-radius: 12px; margin: 16px 0; }}     .cover {{ margin: 0 0 24px; }}     .cover img {{ width: 100%; aspect-ratio: 16 / 9; object-fit: cover; border-radius: 16px; display: block; }}
    .article a {{ color: #fff; text-decoration: underline; text-underline-offset: 3px; }}
    .article blockquote {{ margin: 24px 0; padding: 18px 22px; border-left: 3px solid #9d79bc; background: rgba(157,121,188,0.12); border-radius: 0 12px 12px 0; color: #f4f4f5; }}
    .table-wrap {{ overflow-x: auto; margin: 20px 0 24px; border: 1px solid rgba(157,121,188,0.28); border-radius: 12px; }}
    .article table {{ width: 100%; border-collapse: collapse; font-size: 14px; text-align: left; }}
    .article th, .article td {{ padding: 12px 16px; border-bottom: 1px solid rgba(255,255,255,0.08); }}
    .article th {{ color: #e2c7fa; font-weight: 600; background: rgba(157,121,188,0.12); }}
    .article tr:last-child td {{ border-bottom: none; }}
    .cta-row {{ margin: 24px 0; text-align: center; }}
    .article a.btn {{ display: inline-block; text-decoration: none; }}
    .cta {{ margin-top: 36px; padding: 24px; border-radius: 12px; background: #0f0f0f; border: 1px solid rgba(255,255,255,0.14); display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 16px; }}
    .btn {{ background: #9d79bc; color: #050505; padding: 12px 20px; border-radius: 4px; text-decoration: none; font-weight: 600; font-size: 14px; }}
  </style>
</head>
<body>
  <main class="wrap">
    <div class="topbar">
      <a href="/">← Digital Practises Home</a>
      <a href="/#blog">All Articles</a>
    </div>
    <span class="badge">{esc_cat}</span>
    <h1>{esc_title}</h1>
        <div class="meta">{esc_date} • Doruk Adakoğlu</div>
    {cover_tag}
    <article class="article">
      {body_html}
      <div class="cta">
        <div>
          <strong>Want to apply this to your brand?</strong>
          <div style="font-size:13px;color:#a1a1aa;">Book a 60-minute strategy session on zcal.</div>
        </div>
        <a class="btn" href="https://zcal.co/digitalpractises/60min" target="_blank" rel="noopener noreferrer">Book Strategy Call ↗</a>
      </div>
    </article>
  </main>
</body>
</html>
"""


def main():
    urls = [(f"{BASE_URL}/", datetime.date.today().isoformat())]

    if POSTS_DIR.exists():
        for md_file in sorted(POSTS_DIR.glob("*.md")):
            raw = md_file.read_text(encoding="utf-8")
            meta, body = parse_frontmatter(raw)
            slug = md_file.stem
            title = meta.get("title") or slug.replace("-", " ").title()
            category = meta.get("category") or "BLOG"
            date_str = meta.get("date") or datetime.date.today().isoformat()
            description = meta.get("description") or meta.get("excerpt") or make_excerpt(body)
            thumb = (
                meta.get("thumbnail")
                or meta.get("image")
                or meta.get("cover")
                or meta.get("cover_image")
                or ""
            )
            if thumb and not thumb.startswith("http"):
                thumb = f"{BASE_URL}/{thumb.lstrip('./').lstrip('/')}"

            canonical = f"{BASE_URL}/blog/{slug}/"
            out_file = OUT_DIR / slug / "index.html"
            out_file.parent.mkdir(parents=True, exist_ok=True)
            out_file.write_text(
                render_page(title, description, category, date_str, canonical, thumb, markdown_to_html(body)),
                encoding="utf-8",
            )
            urls.append((canonical, datetime.date.today().isoformat()))

    urlset = ET.Element("urlset", xmlns="http://www.sitemaps.org/schemas/sitemap/0.9")
    for loc, lastmod in urls:
        u = ET.SubElement(urlset, "url")
        ET.SubElement(u, "loc").text = loc
        ET.SubElement(u, "lastmod").text = lastmod

    tree = ET.ElementTree(urlset)
    ET.indent(tree, space="  ")
    tree.write(SITEMAP_PATH, encoding="utf-8", xml_declaration=True)


if __name__ == "__main__":
    main()
