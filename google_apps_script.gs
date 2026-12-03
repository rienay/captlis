// Tempel kode ini ke Google Sheet -> Ekstensi (Extensions) -> Apps Script
// Lalu klik Deploy -> New deployment -> Type: Web app -> Who has access: Anyone
// Salin Web App URL-nya dan masukkan ke Environment Variable: GSHEET_WEBHOOK_URL

const SHEET_NAME = "BankLink";
const HEADERS = ["ID", "Tanggal", "Link Produk", "Nama Produk", "Deskripsi", "Status", "Tanggal Selesai"];

function getSheet_() {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  let sheet = ss.getSheetByName(SHEET_NAME);
  if (!sheet) {
    sheet = ss.insertSheet(SHEET_NAME);
    sheet.appendRow(HEADERS);
    sheet.setFrozenRows(1);
  } else if (sheet.getLastRow() === 0) {
    sheet.appendRow(HEADERS);
    sheet.setFrozenRows(1);
  }
  return sheet;
}

function readItems_(sheet) {
  const lastRow = sheet.getLastRow();
  if (lastRow <= 1) return [];
  const rows = sheet.getRange(2, 1, lastRow - 1, HEADERS.length).getValues();
  const items = [];
  for (let i = rows.length - 1; i >= 0; i--) {
    const r = rows[i];
    if (!r[2]) continue;
    items.push({
      id: String(r[0]),
      createdAt: String(r[1] || ""),
      url: String(r[2] || "").trim(),
      title: String(r[3] || ""),
      description: String(r[4] || ""),
      done: String(r[5] || "").toUpperCase() === "SUDAH",
      doneAt: String(r[6] || "")
    });
  }
  return items;
}

function jsonOut_(obj) {
  return ContentService
    .createTextOutput(JSON.stringify(obj))
    .setMimeType(ContentService.MimeType.JSON);
}

function doGet() {
  const sheet = getSheet_();
  return jsonOut_({ ok: true, items: readItems_(sheet) });
}

function doPost(e) {
  const sheet = getSheet_();
  const body = JSON.parse((e && e.postData && e.postData.contents) || "{}");
  const action = body.action || "";
  const now = new Date().toISOString();

  if (action === "add") {
    const existing = new Set(readItems_(sheet).map(x => x.url));
    const list = Array.isArray(body.items) ? body.items : [];
    let added = 0;
    for (const item of list) {
      const u = String(item.url || "").trim();
      if (!u || !u.startsWith("http") || existing.has(u)) continue;
      existing.add(u);
      const id = item.id || (Date.now().toString(36) + Math.random().toString(36).slice(2, 6));
      sheet.appendRow([id, now, u, item.title || "", item.description || "", "BELUM", ""]);
      added++;
    }
    return jsonOut_({ ok: true, added: added, items: readItems_(sheet) });
  }

  const lastRow = sheet.getLastRow();
  if (lastRow > 1) {
    const data = sheet.getRange(2, 1, lastRow - 1, HEADERS.length).getValues();
    if (action === "mark_done") {
      const targetUrl = String(body.url || "").trim();
      for (let i = 0; i < data.length; i++) {
        if (String(data[i][2]).trim() === targetUrl) {
          const rowNum = i + 2;
          if (body.title && !data[i][3]) sheet.getRange(rowNum, 4).setValue(body.title);
          if (body.description && !data[i][4]) sheet.getRange(rowNum, 5).setValue(body.description);
          sheet.getRange(rowNum, 6).setValue("SUDAH");
          sheet.getRange(rowNum, 7).setValue(now);
          break;
        }
      }
    } else if (action === "toggle") {
      const targetId = String(body.id || "");
      for (let i = 0; i < data.length; i++) {
        if (String(data[i][0]) === targetId) {
          const rowNum = i + 2;
          const isDone = String(data[i][5]).toUpperCase() === "SUDAH";
          sheet.getRange(rowNum, 6).setValue(isDone ? "BELUM" : "SUDAH");
          sheet.getRange(rowNum, 7).setValue(isDone ? "" : now);
          break;
        }
      }
    } else if (action === "delete") {
      const targetId = String(body.id || "");
      for (let i = 0; i < data.length; i++) {
        if (String(data[i][0]) === targetId) {
          sheet.deleteRow(i + 2);
          break;
        }
      }
    }
  }

  return jsonOut_({ ok: true, items: readItems_(sheet) });
}
