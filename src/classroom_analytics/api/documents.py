"""Read text out of an uploaded document. Runs in its own short-lived process.

A document comes from a person's computer and can be built to exhaust memory or never
finish. The API therefore starts this module as a child with a time and memory limit.
It uses the standard library plus pypdf and never opens another file.
"""

from __future__ import annotations

import io
import json
import re
import sys
import zipfile
from typing import Any
from xml.etree import ElementTree

MAX_BYTES = 25 * 1024 * 1024
MAX_UNZIPPED = 80 * 1024 * 1024
MAX_PAGES = 300
MAX_CHARS = 400_000
CHILD_MEMORY = 900 * 1024 * 1024
CHILD_CPU_S = 60
KINDS = {".pdf": "pdf", ".pptx": "pptx", ".docx": "docx", ".txt": "text", ".md": "text"}
_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_FALLBACK = "{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback"


class MaterialError(ValueError):
    """The document cannot be used. The message is safe to show."""


def extract(filename: str, data: bytes) -> dict[str, Any]:
    """Return ``{kind, pages: [(locator, text)], outline}`` for a supported document."""
    suffix = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if suffix in {".ppt", ".doc"}:
        raise MaterialError("Old Office formats are not supported. Save the file as .pptx, .docx, or PDF.")
    if suffix not in KINDS:
        raise MaterialError("Upload a PDF, PPTX, DOCX, TXT, or MD file.")
    if not data:
        raise MaterialError("The file is empty.")
    kind = KINDS[suffix]
    outline: list[str] = []
    try:
        if kind == "pdf":
            pages = _pdf(data)
        elif kind == "pptx":
            pages, outline = _pptx(data)
        elif kind == "docx":
            pages, outline = _docx(data)
        else:
            encoding = "utf-16" if data[:2] in {b"\xff\xfe", b"\xfe\xff"} else "utf-8-sig"
            pages = [("text", data.decode(encoding, errors="replace"))]
            outline = [line.lstrip("# ").strip() for line in pages[0][1].splitlines() if line.startswith("#")]
    except MaterialError:
        raise
    except Exception as exc:  # noqa: BLE001 - malformed documents fail in many ways
        raise MaterialError("The document could not be read. It may be damaged or password protected.") from exc
    pages = [(locator, _clean(text)) for locator, text in pages]
    pages = [(locator, text) for locator, text in pages if text]
    _check_size(sum(len(text) for _, text in pages))
    if sum(len(text) for _, text in pages) < 40:
        raise MaterialError("No selectable text was found. Scanned pages need text recognition first.")
    seen: list[str] = []
    for title in outline:
        title = _clean(title)[:120]
        if title and title not in seen:
            seen.append(title)
    return {"kind": kind, "pages": pages, "outline": seen[:60]}


def _check_size(characters: int) -> None:
    if characters > MAX_CHARS:
        raise MaterialError("The document is too long. Split it into smaller files.")


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("\x00", " ")).strip()


def _pdf(data: bytes) -> list[tuple[str, str]]:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    if len(reader.pages) > MAX_PAGES:
        raise MaterialError(f"The PDF has more than {MAX_PAGES} pages. Split it into smaller files.")
    pages, size = [], 0
    for number, page in enumerate(reader.pages, start=1):
        text = page.extract_text() or ""
        size += len(text)
        _check_size(size)
        pages.append((f"p. {number}", text))
    return pages


def _archive(data: bytes) -> zipfile.ZipFile:
    archive = zipfile.ZipFile(io.BytesIO(data))
    if sum(info.file_size for info in archive.infolist()) > MAX_UNZIPPED:
        raise MaterialError("The document is too large when unpacked.")
    return archive


class _OfficeText:
    """
    Paragraphs of Word or PowerPoint XML, read as a stream without building a tree.

    Each piece of text belongs to its innermost paragraph only. A text box inside a
    paragraph is therefore not repeated, and neither is its copy for older programs.
    """

    def __init__(self, namespace: str) -> None:
        self.paragraph, self.text = namespace + "p", namespace + "t"
        self.breaks = {namespace + "br", namespace + "tab"}
        self.found: list[tuple[str, str]] = []  # (style, text)
        self._open: list[tuple[list[str], list[str]]] = []  # (style, parts) of each unfinished paragraph
        self._title_shape = False
        self._reading = False
        self._skipping = 0
        self._size = 0

    def doctype(self, *_args: Any) -> None:
        raise MaterialError("The document could not be read. It may be damaged or password protected.")

    def start(self, tag: str, attributes: dict[str, str]) -> None:
        if self._skipping or tag == _FALLBACK:
            self._skipping += 1
        elif tag == self.paragraph:
            self._open.append((["title"] if self._title_shape else [], []))
        elif tag == self.text:
            self._reading = True
        elif tag in self.breaks and self._open:
            self._open[-1][1].append(" ")
        elif tag == f"{_W}pStyle" and self._open:
            self._open[-1][0].append(attributes.get(f"{_W}val", "").lower())
        elif tag == f"{_P}ph":
            self._title_shape = attributes.get("type") in {"title", "ctrTitle"}

    def data(self, text: str) -> None:
        if self._reading and self._open:
            self._size += len(text)
            _check_size(self._size)
            self._open[-1][1].append(text)

    def end(self, tag: str) -> None:
        if self._skipping:
            self._skipping -= 1
        elif tag == self.text:
            self._reading = False
        elif tag == self.paragraph and self._open:
            style, parts = self._open.pop()
            text = "".join(parts).strip()
            if text:
                self.found.append((style[-1] if style else "", text))
        elif tag == f"{_P}sp":
            self._title_shape = False

    def close(self) -> list[tuple[str, str]]:
        return self.found


def _paragraphs(xml: bytes, namespace: str) -> list[tuple[str, str]]:
    parser = ElementTree.XMLParser(target=_OfficeText(namespace))
    parser.feed(xml)
    return parser.close()


def _pptx(data: bytes) -> tuple[list[tuple[str, str]], list[str]]:
    archive = _archive(data)
    names = [n for n in archive.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)]
    names.sort(key=lambda n: int(re.sub(r"\D", "", n)))
    if len(names) > MAX_PAGES:
        raise MaterialError(f"The deck has more than {MAX_PAGES} slides.")
    pages, titles, size = [], [], 0
    for number, name in enumerate(names, start=1):
        found = _paragraphs(archive.read(name), _A)
        size += sum(len(text) for _, text in found)
        _check_size(size)
        title = " ".join(text for style, text in found if style == "title")
        if title:
            titles.append(title)
        pages.append((f"slide {number}", " ".join(text for _, text in found)))
    return pages, titles


def _docx(data: bytes) -> tuple[list[tuple[str, str]], list[str]]:
    sections: list[tuple[str, list[str]]] = [("start", [])]
    titles: list[str] = []
    for style, text in _paragraphs(_archive(data).read("word/document.xml"), _W):
        if style.startswith(("heading", "title")):
            titles.append(text)
            sections.append((f"section {len(titles)}", []))
        sections[-1][1].append(text)
    return [(locator, " ".join(lines)) for locator, lines in sections if lines], titles


def _limit_child() -> None:
    try:
        import resource
    except ImportError:  # Windows development machines have the time limit only
        return
    resource.setrlimit(resource.RLIMIT_AS, (CHILD_MEMORY, CHILD_MEMORY))
    resource.setrlimit(resource.RLIMIT_CPU, (CHILD_CPU_S, CHILD_CPU_S))


def main() -> None:
    _limit_child()
    try:
        answer = {"document": extract(sys.argv[1], sys.stdin.buffer.read(MAX_BYTES + 1))}
    except MaterialError as exc:
        answer = {"error": str(exc)}
    sys.stdout.write(json.dumps(answer))


if __name__ == "__main__":
    main()
