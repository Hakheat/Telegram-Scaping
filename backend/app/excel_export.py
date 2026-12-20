"""Lightweight pure-stdlib OOXML (.xlsx) workbook generator."""

import io
import re
import zipfile
from typing import Dict, Iterable, List, Optional, Sequence, Tuple
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape

_INVALID_XML_CHARS = {
    i: None
    for i in list(range(0x00, 0x09)) + [0x0B, 0x0C] + list(range(0x0E, 0x20))
}


def _clean_text(value: object) -> str:
    if value is None:
        return ""
    return escape(str(value).translate(_INVALID_XML_CHARS))


def _col_letter(index: int) -> str:
    """Convert 1-based column index to Excel column letters (A, B, ..., Z, AA...)."""
    result = ""
    while index > 0:
        index, rem = divmod(index - 1, 26)
        result = chr(65 + rem) + result
    return result


def build_xlsx_bytes(
    headers: Sequence[str],
    rows: Iterable[Sequence[object]],
    sheet_name: str = "Members",
    col_widths: Optional[Sequence[float]] = None,
) -> bytes:
    """Build a valid Microsoft Excel (.xlsx) workbook using inline strings.

    Using inline strings preserves long Telegram User IDs as exact text
    (avoiding Excel scientific notation like 6.41E+09) and handles UTF-8
    Khmer/Unicode names cleanly without extra dependencies.
    """
    safe_sheet = escape(sheet_name[:31] or "Sheet1")
    num_cols = max(1, len(headers))

    cols_xml = ""
    if col_widths:
        col_items = []
        for idx, width in enumerate(col_widths, start=1):
            col_items.append(
                f'<col min="{idx}" max="{idx}" width="{width:.1f}" customWidth="1"/>'
            )
        cols_xml = f"<cols>{''.join(col_items)}</cols>"

    sheet_rows: List[str] = []

    def make_row(row_num: int, values: Sequence[object], style_id: int) -> str:
        cells = []
        for col_idx, val in enumerate(values, start=1):
            ref = f"{_col_letter(col_idx)}{row_num}"
            text = _clean_text(val)
            cells.append(
                f'<c r="{ref}" s="{style_id}" t="inlineStr"><is><t xml:space="preserve">{text}</t></is></c>'
            )
        return f'<row r="{row_num}">{"".join(cells)}</row>'

    sheet_rows.append(make_row(1, headers, style_id=1))
    last_row = 1
    for row_idx, row_vals in enumerate(rows, start=2):
        sheet_rows.append(make_row(row_idx, row_vals, style_id=0))
        last_row = row_idx

    last_ref = f"{_col_letter(num_cols)}{last_row}"
    sheet_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'<dimension ref="A1:{last_ref}"/>'
        f"{cols_xml}"
        f'<sheetData>{"".join(sheet_rows)}</sheetData>'
        f'<autoFilter ref="A1:{_col_letter(num_cols)}1"/>'
        "</worksheet>"
    )

    content_types_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
        "</Types>"
    )

    rels_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
        "</Relationships>"
    )

    workbook_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        f'<sheets><sheet name="{safe_sheet}" sheetId="1" r:id="rId1"/></sheets>'
        "</workbook>"
    )

    workbook_rels_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
        '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
        "</Relationships>"
    )

    styles_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<fonts count="2">'
        '<font><sz val="11"/><name val="Calibri"/></font>'
        '<font><b/><sz val="11"/><color rgb="FFFFFFFF"/><name val="Calibri"/></font>'
        "</fonts>"
        '<fills count="3">'
        '<fill><patternFill patternType="none"/></fill>'
        '<fill><patternFill patternType="gray125"/></fill>'
        '<fill><patternFill patternType="solid"><fgColor rgb="FF0284C7"/><bgColor indexed="64"/></patternFill></fill>'
        "</fills>"
        '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
        '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
        '<cellXfs count="2">'
        '<xf numFmtId="49" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>'
        '<xf numFmtId="49" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1" applyNumberFormat="1"/>'
        "</cellXfs>"
        "</styleSheet>"
    )

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types_xml)
        zf.writestr("_rels/.rels", rels_xml)
        zf.writestr("xl/workbook.xml", workbook_xml)
        zf.writestr("xl/_rels/workbook.xml.rels", workbook_rels_xml)
        zf.writestr("xl/styles.xml", styles_xml)
        zf.writestr("xl/worksheets/sheet1.xml", sheet_xml)
    return buffer.getvalue()


_ID_RE = re.compile(r"^\d{5,15}$")
_USERNAME_RE = re.compile(r"^@?([A-Za-z][A-Za-z0-9_]{3,31})$")


def _normalize_id_token(raw: str) -> Optional[int]:
    """Extract a valid numeric Telegram user ID from a cell string."""
    cleaned = raw.strip().replace(",", "").replace(" ", "")
    if not cleaned:
        return None
    # Handle Excel float representation like "6407352392.0"
    if re.fullmatch(r"\d+\.0+", cleaned):
        cleaned = cleaned.split(".", 1)[0]
    if _ID_RE.fullmatch(cleaned):
        return int(cleaned)
    return None


def _normalize_username(raw: Optional[str]) -> Optional[str]:
    if not raw:
        return None
    match = _USERNAME_RE.match(raw.strip())
    return match.group(1) if match else None


def _col_index_from_ref(cell_ref: str) -> int:
    """Convert cell reference like 'B12' to 0-based column index."""
    letters = "".join(ch for ch in cell_ref if ch.isalpha()).upper()
    idx = 0
    for ch in letters:
        idx = idx * 26 + (ord(ch) - 64)
    return max(0, idx - 1)


def _read_xlsx_rows(data: bytes) -> List[List[str]]:
    """Read the first worksheet of an .xlsx file into a list of string rows."""
    ns = {"main": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    with zipfile.ZipFile(io.BytesIO(data), mode="r") as zf:
        names = set(zf.namelist())
        shared_strings: List[str] = []
        if "xl/sharedStrings.xml" in names:
            ss_root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in ss_root.findall("main:si", ns):
                parts = [t.text or "" for t in si.findall(".//main:t", ns)]
                shared_strings.append("".join(parts))

        sheet_name = None
        for candidate in ("xl/worksheets/sheet1.xml",):
            if candidate in names:
                sheet_name = candidate
                break
        if sheet_name is None:
            for name in sorted(names):
                if name.startswith("xl/worksheets/sheet") and name.endswith(".xml"):
                    sheet_name = name
                    break
        if sheet_name is None:
            raise ValueError("No worksheet found inside Excel file.")

        root = ET.fromstring(zf.read(sheet_name))
        rows: List[List[str]] = []
        for row_el in root.findall(".//main:sheetData/main:row", ns):
            row_map: Dict[int, str] = {}
            max_col = -1
            for cell in row_el.findall("main:c", ns):
                ref = cell.attrib.get("r", "")
                col_idx = _col_index_from_ref(ref) if ref else max_col + 1
                max_col = max(max_col, col_idx)
                cell_type = cell.attrib.get("t", "")
                value = ""
                if cell_type == "s":
                    v_el = cell.find("main:v", ns)
                    if v_el is not None and v_el.text is not None:
                        ss_idx = int(v_el.text)
                        if 0 <= ss_idx < len(shared_strings):
                            value = shared_strings[ss_idx]
                elif cell_type == "inlineStr":
                    parts = [t.text or "" for t in cell.findall(".//main:t", ns)]
                    value = "".join(parts)
                else:
                    v_el = cell.find("main:v", ns)
                    if v_el is not None and v_el.text is not None:
                        value = v_el.text
                row_map[col_idx] = value.strip()
            if max_col >= 0:
                rows.append([row_map.get(i, "") for i in range(max_col + 1)])
        return rows


def parse_ids_from_rows(
    rows: Sequence[Sequence[str]],
) -> Tuple[List[Dict[str, Optional[str]]], int, int]:
    """Extract deduplicated {telegram_user_id, username} records from table rows.

    Returns (records, duplicates_count, invalid_count).
    """
    if not rows:
        return [], 0, 0

    header_row_idx: Optional[int] = None
    id_col: Optional[int] = None
    user_col: Optional[int] = None

    first_row_lower = [c.strip().lower() for c in rows[0]]
    for idx, cell in enumerate(first_row_lower):
        if any(tok in cell for tok in ("user id", "userid", "telegram_user_id", "telegram id", "account id", "id")):
            if id_col is None and "group" not in cell:
                id_col = idx
                header_row_idx = 0
        if "username" in cell or "user name" in cell:
            user_col = idx
            header_row_idx = 0

    data_rows = rows[1:] if header_row_idx == 0 else rows

    seen: set[int] = set()
    records: List[Dict[str, Optional[str]]] = []
    duplicates = 0
    invalid = 0

    for row in data_rows:
        if not any(cell.strip() for cell in row):
            continue
        uid: Optional[int] = None
        if id_col is not None and id_col < len(row):
            uid = _normalize_id_token(row[id_col])
        else:
            for cell in row:
                uid = _normalize_id_token(cell)
                if uid is not None:
                    break
        if uid is None:
            invalid += 1
            continue
        if uid in seen:
            duplicates += 1
            continue
        seen.add(uid)
        username = (
            _normalize_username(row[user_col])
            if user_col is not None and user_col < len(row)
            else None
        )
        records.append({"telegram_user_id": uid, "username": username})

    return records, duplicates, invalid


def parse_ids_from_xlsx_bytes(
    data: bytes,
) -> Tuple[List[Dict[str, Optional[str]]], int, int]:
    """Parse Telegram User IDs (and optional usernames) from an .xlsx file."""
    try:
        rows = _read_xlsx_rows(data)
    except zipfile.BadZipFile as exc:
        raise ValueError("Invalid Excel (.xlsx) file. Please upload a valid .xlsx workbook.") from exc
    return parse_ids_from_rows(rows)


def parse_ids_from_text(
    text: str,
) -> Tuple[List[Dict[str, Optional[str]]], int, int]:
    """Parse Telegram User IDs from CSV/TSV/plain text lines."""
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if not lines:
        return [], 0, 0

    rows: List[List[str]] = []
    for line in lines:
        if "," in line or ";" in line or "\t" in line:
            parts = [p.strip() for p in re.split(r"[,;\t]+", line) if p.strip()]
            # If a line contains multiple bare numeric IDs (e.g. "12345678, 87654321"),
            # treat each one as its own entry instead of one table row.
            if len(parts) > 1 and all(_normalize_id_token(p) is not None for p in parts):
                for p in parts:
                    rows.append([p])
            else:
                rows.append(parts)
        else:
            for token in line.split():
                rows.append([token])
    return parse_ids_from_rows(rows)
