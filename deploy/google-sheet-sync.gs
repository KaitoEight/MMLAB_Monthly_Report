/**
 * MMLab Report → Google Sheet.
 * Dán toàn bộ file này vào Extensions → Apps Script của sheet. Hướng dẫn cài: deploy/README-google-sheet.md.
 *
 * Script properties (Project Settings → Script properties):
 *   APP_URL     https://mmlab.uit.edu.vn/reporter     (không có dấu / cuối)
 *   SYNC_TOKEN  nội dung file secrets/sheet_sync_token.txt
 *
 * Tab được ghi: "MMYYYY" (kết quả, cột H:R), "MMYYYY-will" (kế hoạch Sẽ làm, cột H:N), "ALL" (cột A:J).
 * Chỉ ghi vào các cột dữ liệu; công thức đếm ở A:F và công thức tách tác giả ở cột T trở đi không bị đụng tới.
 * Tab đã có dữ liệu mà script không phải người ghi gần nhất (sửa tay, hoặc tab cũ) sẽ được GIỮ NGUYÊN và báo lại,
 * trừ khi chọn "Ghi đè tất cả". Google Sheets luôn lưu lịch sử phiên bản (File → Lịch sử phiên bản).
 */
const TEMPLATE = 'Template';
const TEMPLATE_WILL = 'Template-will';

function cfg_(name) {
  const value = PropertiesService.getScriptProperties().getProperty(name);
  if (!value) throw new Error('Thiếu Script property ' + name);
  return value;
}

function spreadsheet_() {
  return SpreadsheetApp.getActiveSpreadsheet() || SpreadsheetApp.openById(cfg_('SHEET_ID'));
}

function onOpen() {
  SpreadsheetApp.getUi().createMenu('MMLab')
    .addItem('Sync ngay', 'menuSync')
    .addItem('Ghi đè tab đang mở (kể cả phần đã sửa tay)', 'menuForceActive')
    .addItem('Ghi đè tất cả (kể cả phần đã sửa tay)', 'menuForce')
    .addItem('Bật tự động (mỗi 5 phút)', 'installTrigger')
    .addToUi();
}

function menuSync() { notify_(runSync_(false, false)); }

function menuForceActive() {
  const ui = SpreadsheetApp.getUi();
  const name = spreadsheet_().getActiveSheet().getName();
  const answer = ui.alert('Ghi đè tab ' + name,
    'Dữ liệu của tab "' + name + '" sẽ được thay bằng dữ liệu từ MMLab Report, kể cả phần bạn đã sửa tay. ' +
    'Các tab khác không bị đụng tới. Có thể khôi phục từ Lịch sử phiên bản. Tiếp tục?', ui.ButtonSet.YES_NO);
  if (answer !== ui.Button.YES) return;
  const summary = runSync_(true, false, name);
  if (summary.updated.length + summary.same.length + summary.skipped.length === 0) {
    ui.alert('Tab "' + name + '" không nằm trong các tab MMLab quản lý (MMYYYY, MMYYYY-will, ALL từ tháng được cấu hình).');
  } else {
    notify_(summary);
  }
}

function menuForce() {
  const ui = SpreadsheetApp.getUi();
  const answer = ui.alert('Ghi đè tất cả',
    'Dữ liệu các tab MMYYYY, MMYYYY-will và ALL sẽ được thay bằng dữ liệu từ MMLab Report, kể cả phần bạn đã sửa tay. ' +
    'Có thể khôi phục từ Lịch sử phiên bản. Tiếp tục?', ui.ButtonSet.YES_NO);
  if (answer === ui.Button.YES) notify_(runSync_(true, false));
}

/** Time trigger: chỉ tải dữ liệu đầy đủ khi app báo có thay đổi. */
function autoSync() { runSync_(false, true); }

function installTrigger() {
  ScriptApp.getProjectTriggers().filter(function (t) { return t.getHandlerFunction() === 'autoSync'; })
    .forEach(function (t) { ScriptApp.deleteTrigger(t); });
  ScriptApp.newTrigger('autoSync').timeBased().everyMinutes(5).create();
  spreadsheet_().toast('Đã bật tự động đồng bộ mỗi 5 phút.', 'MMLab', 6);
}

/** Nút "Sync ngay" trong app gọi vào đây (Deploy → Web app, Execute as: Me, Who has access: Anyone). */
function doPost(e) {
  let result;
  try {
    const body = JSON.parse(e.postData.contents);
    if (body.token !== cfg_('SYNC_TOKEN')) throw new Error('Token không hợp lệ.');
    result = runSync_(false, false);
  } catch (error) {
    result = { ok: false, error: String(error.message || error) };
  }
  return ContentService.createTextOutput(JSON.stringify(result)).setMimeType(ContentService.MimeType.JSON);
}

function fetchData_(known) {
  const url = cfg_('APP_URL').replace(/\/$/, '') + '/api/sheet-export' + (known ? '?known=' + encodeURIComponent(known) : '');
  const response = UrlFetchApp.fetch(url, { headers: { Authorization: 'Bearer ' + cfg_('SYNC_TOKEN') }, muteHttpExceptions: true });
  if (response.getResponseCode() !== 200) {
    throw new Error('App trả về ' + response.getResponseCode() + ': ' + response.getContentText().slice(0, 200));
  }
  return JSON.parse(response.getContentText());
}

/** onlyTab (tùy chọn): chỉ xử lý đúng tab có tên này. */
function runSync_(force, onlyIfChanged, onlyTab) {
  const lock = LockService.getScriptLock();
  if (!lock.tryLock(30000)) throw new Error('Đang có một lượt đồng bộ khác chạy.');
  try {
    const props = PropertiesService.getScriptProperties();
    const data = fetchData_(onlyIfChanged ? props.getProperty('version') : null);
    const summary = { ok: true, updated: [], same: [], skipped: [], version: data.version };
    if (data.unchanged && !onlyTab) return summary;
    const ss = spreadsheet_();
    Object.keys(data.months).sort().forEach(function (period) {
      const tab = period.slice(5) + period.slice(0, 4);
      writeTab_(ss, { name: tab, template: TEMPLATE, startCol: 8, headers: data.headers.results, rows: data.months[period].results }, force, summary, onlyTab);
      writeTab_(ss, { name: tab + '-will', template: TEMPLATE_WILL, startCol: 8, headers: data.headers.plans, rows: data.months[period].plans }, force, summary, onlyTab);
    });
    writeTab_(ss, { name: 'ALL', template: null, startCol: 1, headers: data.headers.all, rows: data.all }, force, summary, onlyTab);
    if (!onlyTab) props.setProperty('version', data.version);  // ghi một phần thì để lượt tự động sau kiểm tra lại các tab khác
    return summary;
  } finally {
    lock.releaseLock();
  }
}

function hash_(rows) {
  return Utilities.base64Encode(Utilities.computeDigest(Utilities.DigestAlgorithm.SHA_256, JSON.stringify(rows), Utilities.Charset.UTF_8));
}

/** Dữ liệu hiện có trong khối cột của tab, bỏ các dòng trống ở cuối. */
function readBlock_(sheet, startCol, width) {
  const rows = sheet.getRange(2, startCol, Math.max(1, sheet.getMaxRows() - 1), width).getValues();
  while (rows.length && rows[rows.length - 1].every(function (cell) { return cell === ''; })) rows.pop();
  return rows;
}

function createTab_(ss, spec) {
  const template = spec.template && ss.getSheetByName(spec.template);
  const sheet = template ? template.copyTo(ss) : ss.insertSheet();
  sheet.setName(spec.name);
  if (!template) sheet.getRange(1, spec.startCol, 1, spec.headers.length + 1).setValues([['STT'].concat(spec.headers)]);
  if (spec.template) {  // chỉ tab tháng: tháng mới nằm bên trái, giống các tab hiện có; ALL giữ vị trí mặc định
    ss.setActiveSheet(sheet);
    ss.moveActiveSheet(1);
  }
  return sheet;
}

function writeTab_(ss, spec, force, summary, onlyTab) {
  if (onlyTab && spec.name !== onlyTab) return;
  const props = PropertiesService.getScriptProperties();
  const desired = spec.rows.map(function (cells, i) { return [i + 1].concat(cells); });
  const width = spec.headers.length + 1;
  let sheet = ss.getSheetByName(spec.name);
  if (!sheet) {
    if (!desired.length) return;
    sheet = createTab_(ss, spec);
    // Bản sao từ Template mang theo dòng mẫu; coi như tab trống.
    sheet.getRange(2, spec.startCol, Math.max(1, sheet.getMaxRows() - 1), width).clearContent();
  }
  const current = readBlock_(sheet, spec.startCol, width);
  const key = 'hash:' + spec.name;
  if (JSON.stringify(current) === JSON.stringify(desired)) {
    props.setProperty(key, hash_(current));  // đã khớp: nhận tab này là do script quản lý
    summary.same.push(spec.name);
    return;
  }
  if (!force && current.length && props.getProperty(key) !== hash_(current)) {
    summary.skipped.push({ name: spec.name, reason: 'đã có dữ liệu không phải do đồng bộ ghi (sửa tay hoặc tab cũ)' });
    return;
  }
  const missing = desired.length - (sheet.getMaxRows() - 1);
  if (missing > 0) sheet.insertRowsAfter(sheet.getMaxRows(), missing);
  sheet.getRange(2, spec.startCol, Math.max(1, sheet.getMaxRows() - 1), width).clearContent();
  if (desired.length) {
    // Định dạng văn bản để "=…" không thành công thức và ngày không bị đổi kiểu; cột STT giữ là số.
    sheet.getRange(2, spec.startCol + 1, desired.length, width - 1).setNumberFormat('@');
    sheet.getRange(2, spec.startCol, desired.length, width).setValues(desired);
  }
  props.setProperty(key, hash_(readBlock_(sheet, spec.startCol, width)));
  summary.updated.push(spec.name);
}

function notify_(summary) {
  const parts = ['Đã ghi: ' + (summary.updated.join(', ') || 'không có'), 'Không đổi: ' + summary.same.length];
  if (summary.skipped.length) {
    parts.push('GIỮ NGUYÊN: ' + summary.skipped.map(function (s) { return s.name; }).join(', ') + ' (đã có dữ liệu khác; dùng "Ghi đè tất cả" nếu muốn thay).');
  }
  spreadsheet_().toast(parts.join(' · '), 'MMLab', 12);
}
