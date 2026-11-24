import csv
import io
import json
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path
from zipfile import ZipFile


@dataclass(frozen=True)
class Document:
    id: str
    name: str
    text: str


class HTMLText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
        self.hidden = 0

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style"}:
            self.hidden += 1

    def handle_endtag(self, tag):
        if tag in {"script", "style"} and self.hidden:
            self.hidden -= 1

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


class DatasetLoader:
    extensions = {".txt", ".md", ".csv", ".tsv", ".json", ".html", ".htm", ".pdf", ".docx"}
    max_bytes = 25 * 1024 * 1024

    def from_path(self, path):
        root = Path(path).expanduser()
        if root.is_file():
            paths = [(root.name, root)]
        elif root.is_dir():
            paths = [
                (file.relative_to(root).as_posix(), file)
                for file in root.rglob("*")
                if file.is_file() and file.suffix.lower() in self.extensions
            ]
        else:
            raise ValueError("That file or folder could not be found.")
        if sum(file.stat().st_size for _, file in paths) > self.max_bytes:
            raise ValueError("The dataset exceeds the 25 MB limit.")
        return self.from_files((name, file.read_bytes()) for name, file in paths)

    def from_files(self, files):
        files = list(files)
        if not files:
            raise ValueError("No supported documents were found.")
        if sum(len(data) for _, data in files) > self.max_bytes:
            raise ValueError("The dataset exceeds the 25 MB limit.")
        documents = []
        for name, data in sorted(files, key=lambda item: self.sort_key(item[0])):
            try:
                content = self.extract(name, data)
                if not content.strip() and Path(name).suffix.lower() == ".pdf":
                    raise ValueError("No extractable text was found. Scanned PDFs require OCR.")
            except Exception as error:
                raise ValueError(f"{name}: {error}") from error
            documents.append(Document(f"d{len(documents) + 1}", name, content))
        if not any(document.text.strip() for document in documents):
            raise ValueError("The dataset contains no searchable text.")
        return documents

    @staticmethod
    def sort_key(name):
        return tuple(int(part) if part.isdigit() else part for part in re.split(r"([0-9]+)", name.casefold()))

    def extract(self, name, data):
        suffix = Path(name).suffix.lower()
        if suffix not in self.extensions:
            raise ValueError("Unsupported file format.")
        if suffix == ".pdf":
            from pypdf import PdfReader

            return "\n".join(page.extract_text() or "" for page in PdfReader(io.BytesIO(data)).pages)
        if suffix == ".docx":
            with ZipFile(io.BytesIO(data)) as archive:
                entry = archive.getinfo("word/document.xml")
                if entry.file_size > self.max_bytes:
                    raise ValueError("The document text exceeds the 25 MB limit.")
                root = ET.fromstring(archive.read(entry))
            return "\n".join(
                "".join(node.text or "" for node in paragraph.iterfind(".//{*}t"))
                for paragraph in root.iterfind(".//{*}p")
            )
        text = data.decode("utf-16" if data.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig")
        if suffix in {".csv", ".tsv"}:
            delimiter = "\t" if suffix == ".tsv" else ","
            return "\n".join(" ".join(row) for row in csv.reader(io.StringIO(text), delimiter=delimiter))
        if suffix == ".json":
            return " ".join(self.json_values(json.loads(text)))
        if suffix in {".html", ".htm"}:
            parser = HTMLText()
            parser.feed(text)
            return " ".join(parser.parts)
        return text

    def json_values(self, value):
        if isinstance(value, dict):
            value = value.values()
        elif not isinstance(value, list):
            if value is not None:
                yield str(value)
            return
        for item in value:
            yield from self.json_values(item)
