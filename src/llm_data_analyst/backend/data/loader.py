"""Reads the raw bytes of an uploaded CSV into a typed DataFrame."""

import io
import re

import pandas as pd

from llm_data_analyst.backend.data.parsing import parse_column
from llm_data_analyst.backend.domain.errors import DatasetTooLargeError, InvalidCsvError

_ENCODINGS = ("utf-8-sig", "cp1251")
_DELIMITERS = (",", ";", "\t")
_DEFAULT_DELIMITER = ","
_BAD_ENCODING = "The file encoding is not supported. Save it as UTF-8 and upload again."
_NO_DATA_ROWS = "The file has a header but no data rows."
_EMPTY_FILE = "The file is empty."


def load_csv(raw: bytes, max_bytes: int) -> pd.DataFrame:
    """Decode, split and type a CSV. Raises DatasetTooLargeError or InvalidCsvError."""
    if len(raw) > max_bytes:
        raise DatasetTooLargeError
    text = _decode(raw)
    delimiter = _pick_delimiter(text)
    table = _read_table(text, delimiter)
    return _apply_kinds(table, decimal_comma=delimiter != _DEFAULT_DELIMITER)


def _decode(raw: bytes) -> str:
    for encoding in _ENCODINGS:
        decoded = _try_decode(raw, encoding)
        if decoded is not None:
            return decoded
    raise InvalidCsvError(_BAD_ENCODING)


def _try_decode(raw: bytes, encoding: str) -> str | None:
    try:
        return raw.decode(encoding)
    except UnicodeDecodeError:
        return None


def _pick_delimiter(text: str) -> str:
    """The delimiter that appears most in the header line; a tie or none means a comma."""
    header = next((line for line in text.splitlines() if line.strip()), "")
    counts = {delimiter: header.count(delimiter) for delimiter in _DELIMITERS}
    top = max(counts.values())
    winners = [delimiter for delimiter, count in counts.items() if count == top]
    return winners[0] if top > 0 and len(winners) == 1 else _DEFAULT_DELIMITER


def _read_table(text: str, delimiter: str) -> pd.DataFrame:
    """All cells as trimmed text, empty cells as nulls, with clean unique column names."""
    rows = _read_rows(text, delimiter)
    body = rows.iloc[1:]
    if body.empty:
        raise InvalidCsvError(_NO_DATA_ROWS)
    body.columns = _clean_names(rows.iloc[0].tolist())
    return _trim(body).reset_index(drop=True)


def _read_rows(text: str, delimiter: str) -> pd.DataFrame:
    try:
        return pd.read_csv(
            io.StringIO(text), sep=delimiter, header=None, dtype=str, keep_default_na=False, na_values=[]
        )
    except pd.errors.EmptyDataError:
        raise InvalidCsvError(_EMPTY_FILE) from None
    except pd.errors.ParserError as error:
        raise InvalidCsvError(_describe_parse_error(error)) from None


def _describe_parse_error(error: pd.errors.ParserError) -> str:
    line = re.search(r"line (\d+)", str(error))
    if line:
        return f"The row at line {line.group(1)} has more fields than the header."
    return "The file is malformed. Check the quotes and the number of fields in each row."


def _clean_names(raw_names: list[str]) -> list[str]:
    used: set[str] = set()
    names: list[str] = []
    for position, raw in enumerate(raw_names, start=1):
        name = _unique(raw.strip() or f"column_{position}", used)
        used.add(name)
        names.append(name)
    return names


def _unique(name: str, used: set[str]) -> str:
    candidate, suffix = name, 2
    while candidate in used:
        candidate = f"{name}_{suffix}"
        suffix += 1
    return candidate


def _trim(table: pd.DataFrame) -> pd.DataFrame:
    stripped = table.apply(lambda column: column.str.strip())
    trimmed: pd.DataFrame = stripped.mask(stripped == "")
    return trimmed


def _apply_kinds(table: pd.DataFrame, *, decimal_comma: bool) -> pd.DataFrame:
    typed = {name: parse_column(table[name], decimal_comma=decimal_comma) for name in table.columns}
    return pd.DataFrame(typed)
