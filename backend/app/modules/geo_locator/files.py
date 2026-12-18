"""Bounded upload parsing. Column mappings use canonical field -> original header."""

import csv
import re
from dataclasses import dataclass, field
from io import BytesIO, StringIO
from pathlib import Path
from zipfile import ZipFile, is_zipfile

import defusedxml.ElementTree as safe_xml
from openpyxl import load_workbook
from openpyxl.utils.cell import coordinate_to_tuple

from .clean import Row
from .config import GeoSettings

FIELDS = {
    "ipAddress": ("ip", "clientip", "remoteaddr", "visitorip"),
    "status": ("statuscode", "httpstatus"),
    "host": ("hostname",),
    "request": ("path", "pageurl", "url"),
    "userAgent": ("browser", "ua"),
    "countryCode": ("country",),
    "sizeBytes": ("bytes", "responsesize"),
    "durationMs": ("duration",),
    "timestamp": ("eventtime", "datetime", "time"),
}


def norm(value):
    return re.sub(r"[\s_-]", "", value.casefold())


@dataclass
class Upload:
    rows: list[Row] = field(repr=False)
    headers: list[str]
    sheets: list[str]
    mapping: dict[str, str]

    @property
    def log(self):
        return len(self.mapping) > 1


class MappingRequired(ValueError):
    def __init__(self, headers):
        super().__init__("Select the IP address column or choose a headerless list")
        self.headers = headers


def excel(data, cfg, sheet, sheets):
    stream = BytesIO(data)
    with ZipFile(stream) as archive:
        entries = archive.infolist()
        if len(entries) > 2000 or sum(e.file_size for e in entries) > cfg.max_expanded_bytes:
            raise ValueError("Expanded workbook exceeds limit")
        if len(set(archive.namelist())) != len(entries):
            raise ValueError("Duplicate workbook parts")
        for entry in entries:
            name = entry.filename.lower()
            if name.endswith(".bin") or name.startswith("xl/externallinks/"):
                raise ValueError("Macros and linked workbooks are unsupported")
            if name == "[content_types].xml":
                if b"macroenabled" in archive.read(entry).lower():
                    raise ValueError("Macros are unsupported")
            if name.startswith("xl/worksheets/") and name.endswith(".xml"):
                with archive.open(entry) as xml:
                    for _, element in safe_xml.iterparse(xml, forbid_dtd=True):
                        if element.tag.endswith("}f"):
                            raise ValueError("Use values only, without formulas")
                        if element.tag.endswith("}c") and "r" in element.attrib:
                            row, col = coordinate_to_tuple(element.attrib["r"])
                            if col > cfg.max_columns or row > cfg.max_rows + 1:
                                raise ValueError("Too many rows or columns")
                        element.clear()
    book = load_workbook(stream, read_only=True, keep_links=False)
    try:
        sheets.extend(ws.title for ws in book.worksheets)
        if not sheets or len(sheets) > cfg.max_sheets:
            raise ValueError("Invalid worksheet count")
        if sheet is None and len(sheets) > 1:
            raise MappingRequiredSheets(sheets)
        if sheet is not None and sheet not in sheets:
            raise ValueError("Unknown worksheet")
        ws = book[sheet or sheets[0]]
        ws.reset_dimensions()
        for row in ws.iter_rows():
            if any(cell.data_type == "f" for cell in row):
                raise ValueError("Use values only, without formulas")
            yield ["" if cell.value is None else str(cell.value) for cell in row]
    finally:
        book.close()


class MappingRequiredSheets(ValueError):
    def __init__(self, sheets):
        super().__init__("Select a worksheet")
        self.sheets = sheets


def table(data, suffix, cfg, sheet, sheets):
    if suffix == ".xlsx":
        try:
            yield from excel(data, cfg, sheet, sheets)
        except (MappingRequiredSheets, ValueError) as error:
            if type(error) in (MappingRequiredSheets, ValueError):
                raise
            raise ValueError("Unsafe or invalid workbook") from None
        except Exception:
            raise ValueError("Invalid XLSX workbook") from None
        return
    if is_zipfile(BytesIO(data)) or b"\0" in data:
        raise ValueError("Expected a UTF-8 text file")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeError:
        raise ValueError("Save the file as UTF-8") from None
    first = text.partition("\n")[0]
    delimiter = max((",", "\t", ";"), key=first.count)
    try:
        yield from csv.reader(StringIO(text, newline=""), delimiter=delimiter, strict=True)
    except csv.Error as exc:
        raise ValueError("Invalid delimited file") from exc


def parse_file(
    filename: str, data: bytes, cfg: GeoSettings, *, mapping=None, sheet=None, header=None
) -> Upload:
    suffix = Path(filename).suffix.lower()
    if suffix not in (".txt", ".csv", ".xlsx") or not 0 < len(data) <= cfg.max_bytes:
        raise ValueError("Select a nonempty CSV, TXT or XLSX within the size limit")
    sheets, records = [], []
    source = table(data, suffix, cfg, sheet, sheets)
    try:
        for number, cells in enumerate(source, 1):
            if number > cfg.max_rows + 1 or len(cells) > cfg.max_columns:
                raise ValueError("Too many rows or columns")
            if any(len(c) > cfg.max_cell for c in cells):
                raise ValueError("Cell too long")
            records.append([c.strip() for c in cells])
    finally:
        source.close()
    if not records:
        raise ValueError("Empty file")
    first = records[0]
    names = [norm(c) for c in first]
    indices = {}
    for key, aliases in FIELDS.items():
        matches = [i for i, name in enumerate(names) if name in (norm(key), *aliases)]
        if len(matches) == 1:
            indices[key] = matches[0]
        elif matches and header is not False and key not in (mapping or {}):
            raise MappingRequired(first)
    if header is None:
        # A lone unrecognized value may be a malformed IP. Never discard it as a header.
        header = bool(indices or mapping) or (
            len(first) > 1 and all(re.fullmatch(r"[A-Za-z_][\w -]*", c) for c in first)
        )
    rows = []
    if header:
        if len(names) != len(set(names)):
            raise ValueError("Duplicate column names")
        if mapping:
            indices = {k: i for k, i in indices.items() if first[i] not in mapping.values()}
        for key, column in (mapping or {}).items():
            if key not in FIELDS or column not in first:
                raise ValueError("Unknown mapping")
            indices[key] = first.index(column)
        if "ipAddress" not in indices or len(set(indices.values())) != len(indices):
            raise MappingRequired(first)
        for number, cells in enumerate(records[1:], 2):
            values = {k: cells[i] if i < len(cells) else "" for k, i in indices.items()}
            rows.append(Row(number, values, "extra_columns" if len(cells) > len(first) else None))
    else:
        indices = {}
        for number, cells in enumerate(records, 1):
            for cell in cells or [""]:
                for value in cell.split() or [""]:
                    rows.append(Row(number, {"ipAddress": value}))
                    if len(rows) > cfg.max_rows:
                        raise ValueError("Too many addresses")
    if not rows:
        raise ValueError("No data rows")
    return Upload(rows, first if header else [], sheets, {k: first[i] for k, i in indices.items()})
