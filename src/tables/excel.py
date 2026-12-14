import io

import openpyxl


def excel(rows: list[list[str | int]]):
    book = openpyxl.Workbook(write_only=True)
    sheet = book.create_sheet()
    for row in rows:
        cells = []
        for x in row:
            cell = openpyxl.cell.WriteOnlyCell(sheet, value=x)
            if isinstance(x, str):
                cell.data_type = "s"
            cells.append(cell)
        sheet.append(cells)
    data = io.BytesIO()
    book.save(data)
    return data.getvalue()
