"""Streaming-friendly CSV and spreadsheet export helpers."""
import csv
from io import StringIO
from django.http import HttpResponse
from django.core.exceptions import ValidationError

def csv_response(filename, headers, rows):
    if not filename.lower().endswith(".csv"):
        raise ValidationError("CSV exports must use a .csv filename.")
    buffer = StringIO()
    writer = csv.writer(buffer)
    writer.writerow(headers)
    for row in rows:
        writer.writerow(row)
    response = HttpResponse(buffer.getvalue(), content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response

def safe_spreadsheet_value(value):
    """Prevent spreadsheet formula execution for untrusted text fields."""
    if isinstance(value, str) and value.startswith(("=", "+", "-", "@")):
        return "'" + value
    return value

def excel_response(filename, headers, rows, sheet_name="Report"):
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill
    except ImportError as exc:
        raise RuntimeError("Install openpyxl to export Excel workbooks.") from exc
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = sheet_name[:31]
    sheet.append(list(headers))
    for cell in sheet[1]:
        cell.font = Font(bold=True)
        cell.freeze_panes = "A2"
    for row in rows:
        sheet.append([safe_spreadsheet_value(value) for value in row])
    for column in sheet.columns:
        letter = column[0].column_letter
        sheet.column_dimensions[letter].width = min(
            max((len(str(cell.value or "")) for cell in column), default=10) + 2, 42)
    from io import BytesIO
    stream = BytesIO()
    workbook.save(stream)
    response = HttpResponse(stream.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response
