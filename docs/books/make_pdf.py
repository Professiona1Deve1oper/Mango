"""Makes the PDFs from the Markdown. Needs `pip install markdown playwright` and Chromium.
Run it in this folder: python make_pdf.py
"""

import os
import re
from pathlib import Path

import markdown
from playwright.sync_api import sync_playwright

HERE = Path(__file__).parent
STYLE = """
@page { size: A4; margin: 18mm 17mm 20mm; }
body { font: 10.5pt/1.5 "Inter", "Segoe UI", "Liberation Sans", sans-serif; color: #232836; }
h1 { font-size: 23pt; line-height: 1.2; margin: 0 0 12pt; }
h1:not(:first-child) { font-size: 17pt; margin-top: 26pt; padding-top: 10pt; border-top: 2px solid #f0a020; }
h2 { font-size: 14pt; margin: 20pt 0 6pt; }
h3 { font-size: 11.5pt; margin: 14pt 0 4pt; }
h1, h2, h3 { break-after: avoid; }
p, li { orphans: 3; widows: 3; }
table { border-collapse: collapse; margin: 8pt 0; font-size: 9.5pt; }
th, td { border-bottom: 1px solid #d9dee8; padding: 4pt 9pt 4pt 0; text-align: left; vertical-align: top; }
thead:not(:has(th:not(:empty))) { display: none; }
tr, img, pre, blockquote { break-inside: avoid; }
img { display: block; max-width: 100%; max-height: 135mm; margin: 10pt auto; border-radius: 4px; }
pre { background: #f4f6fa; padding: 8pt 10pt; border-radius: 4px; font-size: 8.6pt; line-height: 1.4; white-space: pre-wrap; }
code { font-family: "JetBrains Mono", "DejaVu Sans Mono", Consolas, monospace; font-size: .9em; background: #f4f6fa; padding: 0 2px; }
pre code { padding: 0; font-size: 1em; }
blockquote { margin: 10pt 0; padding: 4pt 12pt; background: #fff7e6; border-left: 3px solid #f0a020; }
blockquote p { margin: 4pt 0; }
.answer { margin: 4pt 0 10pt; padding: 2pt 12pt; border-left: 3px solid #cdd5e3; color: #4a5268; }
a { color: #2457b5; text-decoration: none; }
"""


def to_html(text: str) -> str:
    text = re.sub(r"<details><summary>Answer</summary>(.*?)</details>",
                  r'<div class="answer" markdown="1">\1</div>', text, flags=re.S)  # fmt: skip
    text = text.replace("```rust,wrong", "```rust")
    body = markdown.markdown(text, extensions=["tables", "fenced_code", "md_in_html", "sane_lists"])
    # Links to other books go to their PDFs. The others only work on a computer with the code.
    body = re.sub(r'href="(\d\d-[^"#]+)\.md"', r'href="\1.pdf"', body)
    body = re.sub(r'<a href="(?!https?:|\d\d-)[^"]*">(.*?)</a>', r"\1", body)
    return f'<!doctype html><meta charset="utf-8"><style>{STYLE}</style>{body}'


def main() -> None:
    (HERE / "pdf").mkdir(exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.environ.get("CHROMIUM"))
        page = browser.new_page()
        for book in sorted(HERE.glob("[0-9]*.md")):
            text = book.read_text(encoding="utf-8")
            title = text.splitlines()[0].lstrip("# ")
            work = HERE / f"{book.stem}.tmp.html"  # here, so that it finds the pictures
            work.write_text(to_html(text), encoding="utf-8")
            page.goto(work.as_uri())
            page.pdf(
                path=HERE / "pdf" / f"{book.stem}.pdf", prefer_css_page_size=True, print_background=True,
                display_header_footer=True, header_template="<span></span>",
                footer_template='<div style="font:8px sans-serif;color:#888;width:100%;padding:0 17mm;display:flex;'
                f'justify-content:space-between"><span>{title}</span><span class="pageNumber"></span></div>',
            )  # fmt: skip
            work.unlink()
        browser.close()


if __name__ == "__main__":
    main()
