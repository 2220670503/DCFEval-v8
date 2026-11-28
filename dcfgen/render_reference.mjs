import fs from "node:fs/promises";
import path from "node:path";
import { Workbook, SpreadsheetFile } from "@oai/artifact-tool";

const [manifestPath, previewDir] = process.argv.slice(2);
const jobs = JSON.parse(await fs.readFile(manifestPath, "utf8"));
const amount = '#,##0.00;(#,##0.00);0.00';

for (const job of jobs) {
  const book = Workbook.create();
  for (const name of Object.keys(job.sheets)) book.worksheets.add(name);

  for (const [name, cells] of Object.entries(job.sheets)) {
    const sheet = book.worksheets.getItem(name);
    const scalars = Object.entries(cells).filter(([, value]) => !String(value).startsWith("="));
    const rows = Math.max(...Object.keys(cells).map(cell => Number(cell.slice(1))));
    const width = Math.max(...Object.keys(cells).map(cell => cell.charCodeAt(0) - 64));
    const lastCol = String.fromCharCode(64 + width);
    sheet.showGridLines = false;
    sheet.getRange(`A1:${lastCol}${rows}`).format.font = { name: "Arial", size: 10 };
    sheet.getRange(`A1:A${rows}`).format.columnWidthPx =
      name === "Controls" || (name === "Results" && cells.A51) || cells.A52 === "Finite transition period" ? 360 : 302;
    sheet.getRange(`B1:${lastCol}${rows}`).format.columnWidthPx = name === "Footnotes" ? 242 : name === "Results" ? 161 : 123;
    sheet.getRange(`B1:${lastCol}${rows}`).setNumberFormat(amount);
    sheet.getRange("A2").format.font = { name: "Arial", size: 14, bold: true, color: "#172D47" };

    for (const [cell, value] of scalars) sheet.getRange(cell).values = [[value]];
    for (const [cell, value] of Object.entries(cells)) {
      if (String(value).startsWith("=")) sheet.getRange(cell).formulas = [[value]];
    }

    const sections = job.layout === "concession" ? []
      : name === "Results" ? [5, 20, 30, 41, ...(cells.A51 ? [51] : [])]
      : name === "Footnotes" ? [5, 19, 27] : name.startsWith("Inputs") ? [5, 27, 46]
      : name === "Financing" ? [9] : name === "Currency" ? [8]
      : name.startsWith("Segment") ? [5, 28, ...(cells.A52 === "Finite transition period" ? [52] : [])] : [];
    for (const row of sections) {
      const band = sheet.getRange(`A${row}:${lastCol}${row}`);
      band.format.fill = "#183451";
      band.format.font = { name: "Arial", size: 10, bold: true, color: "#FFFFFF" };
      band.format.rowHeight = 19;
    }
    if (name === "Results" && job.layout !== "concession") {
      sheet.tabColor = "#183451";
      sheet.getRange(`B5:${lastCol}5`).setNumberFormat("0");
      sheet.getRange(`B21:${lastCol}21`).setNumberFormat("0.00%");
      if (cells.B47) sheet.getRange("B47").setNumberFormat("0.00%");
      if (cells.C54) {
        sheet.getRange("A53:A55").setNumberFormat("0.00%");
        sheet.getRange("B52:D52").setNumberFormat('0.00"x"');
        sheet.getRange("C54").format.fill = "#DFEAF4";
      }
      if (cells.A58 === "Valuation-date market debt") sheet.getRange("B57").setNumberFormat("0.00%");
      if (cells.A58 === "Year-end USD per LCR") {
        sheet.getRange("B52:B53").setNumberFormat("0.00%");
        sheet.getRange(`B58:${lastCol}58`).setNumberFormat("0.0000");
      }
      for (const row of [14, 28, 31, 32, 33]) {
        sheet.getRange(`A${row}:${lastCol}${row}`).format.fill = "#DFEAF4";
        sheet.getRange(`A${row}:${lastCol}${row}`).format.font.bold = true;
      }
    } else if (name === "Controls") {
      sheet.tabColor = "#426B92";
      sheet.getRange("A2").format.font = { name: "Arial", size: 10, bold: true };
      const inputEnd = cells.B16 ? 6 : 5;
      sheet.getRange(`B2:B${inputEnd}`).format.fill = "#FBF1D3";
      sheet.getRange(`B2:B${inputEnd}`).format.font.color = "#214C99";
      if (cells.B16) {
        sheet.getRange("B6").setNumberFormat(cells.A6 === "Spot USD per LCR" ? "0.0000" : "0.00%");
        sheet.getRange("B16").setNumberFormat("0");
      }
      sheet.getRange("B4:B5").setNumberFormat("0.0000");
      sheet.getRange("B2").setNumberFormat('0.000"x"');
      sheet.getRange("B3").setNumberFormat("0.00%");
    } else if (name === "Footnotes") {
      sheet.getRange("A6:A14").setNumberFormat("0");
      sheet.getRange("A20:A22").setNumberFormat("0");
      sheet.getRange("A28:A39").setNumberFormat("0");
      sheet.getRange("E20:E22").setNumberFormat("0");
    } else if (name === "Financing") {
      sheet.getRange(`B9:${lastCol}9`).setNumberFormat("0");
      sheet.getRange("B19:B20").setNumberFormat("0.00%");
    } else if (name === "Currency") {
      sheet.getRange(`B8:${lastCol}8`).setNumberFormat("0");
      sheet.getRange(`B9:${lastCol}9`).setNumberFormat("0.0000");
      sheet.getRange("B14:B15").setNumberFormat("0.0000");
    } else if (name.startsWith("Segment")) {
      sheet.getRange(`B5:${lastCol}5`).setNumberFormat("0");
      sheet.getRange("B28").setNumberFormat("0.00%");
    } else if (name.startsWith("Inputs") && job.layout !== "concession") {
      for (const [key, value] of scalars) {
        if (key.startsWith("A") && /^(da rate|maintenance capex rate|nwc rate|ebitda margin|churn rate|utilization|first year factor|variable cost rate|growth|tax rate|risk free|erp|pretax debt cost|debt weight|terminal growth|terminal margin|terminal da rate|terminal capex rate|terminal nwc rate|terminal roic|nol cap|fade (growth|roic) year [12]|inflation (local|usd))$/.test(String(value))) {
          const row = key.slice(1);
          sheet.getRange(`B${row}:${lastCol}${row}`).setNumberFormat("0.00%");
        }
        if (key.startsWith("A") && value === "spot usd per lcr") sheet.getRange(`B${key.slice(1)}`).setNumberFormat("0.0000");
      }
      sheet.getRange(`B6:${lastCol}6`).setNumberFormat("0");
      sheet.getRange("B47:C47").setNumberFormat("0");
    }
    if (job.layout === "concession") {
      const cellsInColumnA = sheet.getRange(`A1:A${rows}`);
      cellsInColumnA.format.columnWidthPx = name === "Results" ? 440 : 255;
      const header = ["Inputs", "Tape", "Notices"].includes(name) ? 4 : 5;
      if (name !== "Controls") {
        const strip = sheet.getRange(`A${header}:${lastCol}${header}`);
        strip.format.fill = "#183451";
        strip.format.font = { name: "Arial", size: 10, bold: true, color: "#FFFFFF" };
        strip.format.wrapText = true;
        strip.format.verticalAlignment = "center";
        strip.format.rowHeight = name === "Paths" ? 44 : 24;
      }
      if (name === "Controls") {
        sheet.getRange("B2:B7").format.fill = "#FBF1D3";
        sheet.getRange("B2:B7").format.font.color = "#214C99";
        sheet.getRange("B2:B6").setNumberFormat("0.0000");
        sheet.getRange("B7").setNumberFormat("0");
      } else if (name === "Results") {
        sheet.tabColor = "#183451";
        sheet.getRange("A4").format.font.italic = true;
        sheet.getRange("B17:B20").setNumberFormat("0.0000");
        sheet.getRange("B13").setNumberFormat("$0.00");
        for (const row of [6, 9, 13]) {
          sheet.getRange(`A${row}:B${row}`).format.fill = "#DFEAF4";
          sheet.getRange(`A${row}:B${row}`).format.font.bold = true;
        }
      } else if (name === "Evidence") {
        sheet.getRange(`B6:B${rows}`).setNumberFormat("0");
        sheet.getRange(`C6:C${rows}`).setNumberFormat("0.0000");
        sheet.getRange(`D6:D${rows}`).setNumberFormat("0");
      } else if (name === "Paths") {
        sheet.getRange(`B6:B${rows}`).setNumberFormat("0.00%");
        sheet.getRange(`C6:E${rows}`).setNumberFormat("0");
      } else if (name === "Notices") {
        sheet.getRange(`D5:E${rows}`).setNumberFormat("0");
        sheet.getRange(`H5:H${rows}`).setNumberFormat("0");
        sheet.getRange(`I5:I${rows}`).setNumberFormat("0.0000");
      } else if (name === "Inputs") {
        sheet.getRange("B5").setNumberFormat("0");
        sheet.getRange("B6").setNumberFormat("0.000");
        for (const row of [7, 11, 13, 14]) sheet.getRange(`B${row}`).setNumberFormat("0.0%");
      } else if (name === "Tape") {
        sheet.getRange(`B5:B${rows}`).setNumberFormat("0");
        for (const col of ["C", "D", "F", "J"]) sheet.getRange(`${col}5:${col}${rows}`).setNumberFormat("0.00%");
      }
    }
  }

  book.recalculate();
  const result = book.worksheets.getItem("Results");
  for (const [address, expected] of Object.entries(job.expected)) {
    const actual = result.getRange(address).values[0][0];
    if (typeof actual !== "number" || Math.abs(actual - expected) > Math.max(1e-7, Math.abs(expected) * 1e-9)) {
      throw new Error(`${job.id} Results!${address} expected ${expected} got ${actual}`);
    }
  }
  const file = await SpreadsheetFile.exportXlsx(book);
  await file.save(job.path);
  const previewIds = job.layout === "concession" ? ["01", "06", "11"] : ["05", "09", "11", "12", "13", "14", "15"];
  if (previewDir && previewIds.includes(job.id.slice(0, 2))) {
    for (const [sheetName, cells] of Object.entries(job.sheets)) {
      const maxCol = String.fromCharCode(Math.max(...Object.keys(cells).map(cell => cell.charCodeAt(0))));
      const maxRow = Math.max(...Object.keys(cells).map(cell => Number(cell.slice(1))));
      const blob = await book.render({ sheetName, range: `A1:${maxCol}${maxRow}`, scale: 1, format: "png" });
      await fs.writeFile(path.join(previewDir, `${job.id.slice(0, 2)}-${sheetName}.png`), new Uint8Array(await blob.arrayBuffer()));
    }
  }
}
