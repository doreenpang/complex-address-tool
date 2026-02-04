from __future__ import annotations

from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, File, UploadFile, Response
from fastapi.responses import HTMLResponse, StreamingResponse
import csv
import io

from address_classifier import infer_building_type

app = FastAPI(title="Address Type Classifier")


HTML_PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <title>Address Type Classifier</title>
  <style>
    body { font-family: system-ui, -apple-system, BlinkMacSystemFont, sans-serif; margin: 2rem; }
    h1 { color: #0053e2; }
    .card { border: 1px solid #ddd; border-radius: 8px; padding: 1.5rem; max-width: 640px; }
    .help { color: #555; font-size: 0.9rem; margin-bottom: 1rem; }
    button { background-color: #0053e2; color: white; border: none; border-radius: 4px; padding: 0.5rem 1rem; cursor: pointer; }
    button:hover { background-color: #1a63e8; }
    input[type=file] { margin-bottom: 1rem; }
  </style>
</head>
<body>
  <h1>Address Type Classifier</h1>
  <div class="card">
    <p class="help">
      Upload a CSV with columns like <code>CUST_RQ_ADDR_LINE_1_TXT</code>,
      <code>CUST_RQ_ADDR_LINE_2_TXT</code>, and <code>CUST_RQ_CITY_NM</code>.
      We'll add a <code>building_type</code> column (apartment, single_family, business, etc.)
      using simple text heuristics.
    </p>
    <form action="/classify" method="post" enctype="multipart/form-data">
      <input type="file" name="file" accept=".csv" required />
      <br />
      <button type="submit">Classify Addresses</button>
    </form>
  </div>
</body>
</html>
"""


@app.get("/", response_class=HTMLResponse)
async def index() -> str:
    return HTML_PAGE


@app.post("/classify")
async def classify(file: Annotated[UploadFile, File(...)]):
    # Read uploaded CSV into memory
    contents = await file.read()
    input_io = io.StringIO(contents.decode("utf-8"))
    reader = csv.DictReader(input_io)

    fieldnames = reader.fieldnames or []
    if "building_type" not in fieldnames:
        fieldnames = fieldnames + ["building_type"]

    output_io = io.StringIO()
    writer = csv.DictWriter(output_io, fieldnames=fieldnames)
    writer.writeheader()

    for row in reader:
        line1 = row.get("CUST_RQ_ADDR_LINE_1_TXT", "")
        line2 = row.get("CUST_RQ_ADDR_LINE_2_TXT", "")
        city = row.get("CUST_RQ_CITY_NM", "")
        row["building_type"] = infer_building_type(line1, line2, city)
        writer.writerow(row)

    output_io.seek(0)

    filename = Path(file.filename or "addresses.csv").stem + "_with_types.csv"
    headers = {
        "Content-Disposition": f"attachment; filename={filename}",
        "Content-Type": "text/csv; charset=utf-8",
    }

    return StreamingResponse(output_io, headers=headers, media_type="text/csv")
