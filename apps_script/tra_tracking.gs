/**
 * Tra tracking kho Mỹ – file "tra_tracking.gs", script DUY NHẤT trong dự án Apps Script của
 * file "Theo dõi chuyến" (bản 13 / Mã.gs đã bỏ, 05/12/2026).
 *
 * - Tự có onOpen (menu "Kho Mỹ"); không khai báo onEdit đơn giản. Tên khác đều có tiền tố khomyTra_.
 * - Trigger onEdit installable (hàm khomyTra_khiSua) do CHỦ FILE cài qua "Kho Mỹ → Cài đặt",
 *   nên chạy bằng quyền chủ file và ghi được vào cột B→K đã khóa.
 * - URL API và key lưu ở User Properties của chủ file (người sửa khác không đọc được).
 */

var khomyTra_TAB = 'Tra';
var khomyTra_TIEU_DE = ['Mã tra', 'Trạng thái', 'Note', 'NgayVeKho', 'Kho', 'Chuyến', 'Ngày đóng chuyến',
  'track đóng chuyến', 'repack 1', 'Thùng', 'Cập nhật lúc'];
var khomyTra_COT_API = ['note', 'ngay_ve_kho', 'kho', 'chuyen', 'ngay_dong', 'track_dong', 'repack1',
  'thung'];                                            // C→J (cột noname bỏ 05/12/2026)
var khomyTra_SO_COT = 10;                              // B→K
var khomyTra_COT_CU = 14;                              // bản cũ dùng tới cột N: xóa sạch khi làm lại tiêu đề
var khomyTra_LO = 2000;                                // tối đa mã mỗi lần gọi API
var khomyTra_MAU = {                                   // màu cột Trạng thái (theo hien_thi.mau của API)
  ve_vn: '#38761d', da_dong: '#c6efce', chua_xep: '#ffd8a8', noname: '#e1d5f5', khong_thay: '#f4a6a6', loi: '#e0e0e0'
};
var khomyTra_MUI_GIO = 'Asia/Ho_Chi_Minh';


// ---------------- menu ----------------
function onOpen() {
  khomyTra_themMenu();
}

function khomyTra_themMenu() {
  // onOpen đơn giản: người dùng gmail khác nhận email rỗng -> không thấy menu.
  // Sau lần Cài đặt đầu, chỉ đúng email chủ file (lưu ở Script Properties) mới thấy menu.
  try {
    var toi = Session.getActiveUser().getEmail();
    var chu = PropertiesService.getScriptProperties().getProperty('KHOMY_TRA_CHU');
    if (!toi || (chu && chu !== toi)) return;
  } catch (e) {
    return;
  }
  SpreadsheetApp.getUi().createMenu('Kho Mỹ')
    .addItem('Tra lại tất cả', 'khomyTra_traLaiTatCa')
    .addItem('Xóa kết quả', 'khomyTra_xoaKetQua')
    .addItem('Làm lại tiêu đề + tra lại tất cả', 'khomyTra_lamLaiTieuDe')
    .addSeparator()
    .addItem('Cài đặt (URL, key, trigger)', 'khomyTra_caiDat')
    .addItem('Cài bảo vệ tab Tra', 'khomyTra_caiBaoVe')
    .addToUi();
}

function khomyTra_laChu_() {
  var chu = SpreadsheetApp.getActive().getOwner();
  var toi = Session.getEffectiveUser().getEmail();
  if (!chu || !toi || chu.getEmail() !== toi) {
    throw new Error('Chỉ chủ file được chạy chức năng này.');
  }
  PropertiesService.getScriptProperties().setProperty('KHOMY_TRA_CHU', toi);   // để onOpen biết ai là chủ
}

function khomyTra_tab_(tao) {
  var ss = SpreadsheetApp.getActive();
  var sh = ss.getSheetByName(khomyTra_TAB);
  if (!sh && tao) {
    sh = ss.insertSheet(khomyTra_TAB);
    sh.getRange('A2:A').setNumberFormat('@');   // mã toàn số không bị đổi thành 9.4E+21
  }
  if (sh && !sh.getRange('A1').getValue()) {
    sh.getRange(1, 1, 1, khomyTra_TIEU_DE.length).setValues([khomyTra_TIEU_DE]).setFontWeight('bold');
    sh.setFrozenRows(1);
  }
  return sh;
}


// ---------------- Cài đặt: URL + key + trigger ----------------
function khomyTra_caiDat() {
  khomyTra_laChu_();
  var ui = SpreadsheetApp.getUi();
  var pr = PropertiesService.getUserProperties();
  var urlCu = pr.getProperty('KHOMY_URL') || '';

  var r = ui.prompt('Kho Mỹ – Cài đặt (1/2)',
    'URL web khomy (vd http://103.163.219.238:8092)' + (urlCu ? '\nĐang dùng: ' + urlCu + ' (để trống = giữ)' : ''),
    ui.ButtonSet.OK_CANCEL);
  if (r.getSelectedButton() !== ui.Button.OK) return;
  var url = r.getResponseText().trim().replace(/\/+$/, '') || urlCu;
  if (!/^https?:\/\//.test(url)) { ui.alert('URL phải bắt đầu bằng http:// hoặc https://'); return; }

  r = ui.prompt('Kho Mỹ – Cài đặt (2/2)',
    'API key (KHOMY_API_KEYS trong .env)' + (pr.getProperty('KHOMY_KEY') ? '\n(để trống = giữ key cũ)' : ''),
    ui.ButtonSet.OK_CANCEL);
  if (r.getSelectedButton() !== ui.Button.OK) return;
  var key = r.getResponseText().trim() || pr.getProperty('KHOMY_KEY') || '';
  if (!key) { ui.alert('Chưa có API key.'); return; }

  pr.setProperties({KHOMY_URL: url, KHOMY_KEY: key});

  // Trigger: chỉ xóa/cài trigger của chính script này (lọc theo tên hàm).
  ScriptApp.getProjectTriggers().forEach(function (t) {
    if (t.getHandlerFunction() === 'khomyTra_khiSua') ScriptApp.deleteTrigger(t);
  });
  ScriptApp.newTrigger('khomyTra_khiSua').forSpreadsheet(SpreadsheetApp.getActive()).onEdit().create();

  khomyTra_tab_(true).getRange('A2:A').setNumberFormat('@');   // văn bản thuần: dán bình thường không bị 9.4E+21
  try {
    var kq = khomyTra_goiApi_(['TEST']);
    ui.alert('Đã lưu cài đặt và cài trigger.\nKết nối API OK, dữ liệu cập nhật lúc ' +
      khomyTra_ngayGio_(kq.cap_nhat_luc) + '.\n\nTiếp theo: chạy "Kho Mỹ → Cài bảo vệ tab Tra".');
  } catch (e) {
    ui.alert('Đã lưu cài đặt và cài trigger, nhưng gọi API lỗi:\n' + e.message);
  }
}


// ---------------- Cài bảo vệ: chỉ khóa tab Tra, chừa A2:A ----------------
function khomyTra_caiBaoVe() {
  khomyTra_laChu_();
  var sh = khomyTra_tab_(true);
  sh.getProtections(SpreadsheetApp.ProtectionType.SHEET).forEach(function (p) { p.remove(); });
  sh.getRange('A2:A').setNumberFormat('@');
  var p = sh.protect().setDescription('khomyTra: chỉ sửa cột A (A2:A)');
  p.setUnprotectedRanges([sh.getRange('A2:A')]);
  p.addEditor(Session.getEffectiveUser());
  p.removeEditors(p.getEditors());               // chủ file luôn còn quyền
  if (p.canDomainEdit()) p.setDomainEdit(false);
  SpreadsheetApp.getUi().alert('Đã khóa tab "' + khomyTra_TAB + '": mọi người chỉ sửa được cột A từ dòng 2.\n' +
    'Các tab khác không thay đổi.');
}


// ---------------- trigger onEdit (installable) ----------------
function khomyTra_khiSua(e) {
  if (!e || !e.range) return;
  var rg = e.range, sh = rg.getSheet();
  if (sh.getName() !== khomyTra_TAB || rg.getColumn() !== 1) return;
  var r0 = Math.max(2, rg.getRow()), r1 = rg.getLastRow();
  if (r1 < r0) return;
  var lock = LockService.getDocumentLock();
  if (!lock.tryLock(60000)) return;
  try {
    for (var a = r0; a <= r1; a += khomyTra_LO) {
      var n = Math.min(khomyTra_LO, r1 - a + 1);
      khomyTra_traVaGhi_(sh, a, khomyTra_docCotA_(sh, a, n));
    }
  } finally {
    lock.releaseLock();
  }
}


// ---------------- menu: tra lại / xóa ----------------
function khomyTra_traLaiTatCa() {
  khomyTra_laChu_();
  var sh = khomyTra_tab_(true), cuoi = sh.getLastRow();
  if (cuoi < 2) return;
  for (var a = 2; a <= cuoi; a += khomyTra_LO) {
    var n = Math.min(khomyTra_LO, cuoi - a + 1);
    khomyTra_traVaGhi_(sh, a, khomyTra_docCotA_(sh, a, n));
  }
  SpreadsheetApp.getActive().toast('Đã tra lại ' + (cuoi - 1) + ' dòng.', 'Kho Mỹ');
}

function khomyTra_xoaKetQua() {
  khomyTra_laChu_();
  var sh = khomyTra_tab_(true), cuoi = sh.getLastRow();
  if (cuoi < 2) return;
  var rong = Math.max(khomyTra_COT_CU, sh.getLastColumn()) - 1;
  sh.getRange(2, 2, cuoi - 1, rong).clearContent().setBackground(null);
}

/** Đổi sang thứ tự cột mới: ghi lại dòng tiêu đề, xóa sạch kết quả cũ (tới cột N), rồi tra lại tất cả. */
function khomyTra_lamLaiTieuDe() {
  khomyTra_laChu_();
  var sh = khomyTra_tab_(true);
  var rong = Math.max(khomyTra_COT_CU, sh.getLastColumn());
  sh.getRange(1, 2, 1, rong - 1).clearContent();
  sh.getRange(1, 1, 1, khomyTra_TIEU_DE.length).setValues([khomyTra_TIEU_DE]).setFontWeight('bold');
  sh.setFrozenRows(1);
  var cuoi = sh.getLastRow();
  if (cuoi >= 2) sh.getRange(2, 2, cuoi - 1, rong - 1).clearContent().setBackground(null);
  sh.getRange('A2:A').setNumberFormat('@');
  khomyTra_traLaiTatCa();
}


// ---------------- lõi: gọi API, ghi B→K ----------------
/** Đọc cột A. Ô đã bị Sheets đổi thành số lớn (mất chữ số, vd 9.4E+21) -> trả {loi} để báo dán lại. */
function khomyTra_docCotA_(sh, r0, n) {
  var rg = sh.getRange(r0, 1, n, 1), v = rg.getValues(), hien = rg.getDisplayValues(), hong = false;
  var ra = v.map(function (x, i) {
    if (typeof x[0] === 'number') {
      if (Number.isSafeInteger(x[0])) return String(x[0]);
      hong = true;
      return {loi: 'Lỗi: Sheets đã đổi mã thành số (' + hien[i][0] + '), mất chữ số. Dán lại mã này.'};
    }
    return String(x[0]);
  });
  if (hong) rg.setNumberFormat('@');   // để lần dán lại giữ nguyên văn bản
  return ra;
}

function khomyTra_goiApi_(ds) {
  var pr = PropertiesService.getUserProperties();
  var url = pr.getProperty('KHOMY_URL'), key = pr.getProperty('KHOMY_KEY');
  if (!url || !key) throw new Error('Chủ file chưa chạy "Kho Mỹ → Cài đặt".');
  var res = UrlFetchApp.fetch(url + '/api/tra', {
    method: 'post', contentType: 'application/json', muteHttpExceptions: true,
    headers: {'X-API-Key': key}, payload: JSON.stringify({ma: ds})
  });
  var body = res.getContentText(), d;
  try { d = JSON.parse(body); } catch (e) { d = {loi: body.slice(0, 200)}; }
  if (res.getResponseCode() !== 200) throw new Error('API ' + res.getResponseCode() + ': ' + (d.loi || ''));
  return d;
}

function khomyTra_ngayGio_(iso) {
  return iso ? Utilities.formatDate(new Date(iso), khomyTra_MUI_GIO, 'dd/MM/yyyy HH:mm') : '';
}

/** Tra các mã ở cột A (từ dòng r0) rồi ghi B→K; ô A trống thì xóa kết quả dòng đó. */
function khomyTra_traVaGhi_(sh, r0, cotA) {
  var n = cotA.length, out = [], nen = [];
  var ma = cotA.map(function (x) { return typeof x === 'string' ? x : ''; });   // ô lỗi: gửi rỗng
  var vung = sh.getRange(r0, 2, n, khomyTra_SO_COT);
  if (!ma.some(function (m) { return m.trim(); }) && cotA.every(function (x) { return typeof x === 'string'; })) {
    vung.clearContent().setBackground(null).setFontColor(null);
    return;
  }
  var bay = Utilities.formatDate(new Date(), khomyTra_MUI_GIO, 'dd/MM/yyyy HH:mm');
  var kq;
  try {
    kq = khomyTra_goiApi_(ma);
  } catch (e) {
    for (var i = 0; i < n; i++) {
      var trong = !ma[i].trim() && typeof cotA[i] === 'string';
      var thongBao = typeof cotA[i] === 'string' ? 'Lỗi: ' + e.message : cotA[i].loi;
      out.push(khomyTra_dongTrong_(trong ? '' : thongBao, trong ? '' : bay));
      nen.push(khomyTra_nenDong_(trong ? null : khomyTra_MAU.loi));
    }
    vung.setNumberFormat('@').setValues(out).setBackgrounds(nen);
    vung.offset(0, 0, n, 1).setFontColor(null);
    return;
  }
  kq.ket_qua.forEach(function (x, i) {
    if (typeof cotA[i] !== 'string') {
      out.push(khomyTra_dongTrong_(cotA[i].loi, bay));
      nen.push(khomyTra_nenDong_(khomyTra_MAU.khong_thay));
      return;
    }
    if (!x.ma || !String(x.ma).trim()) {
      out.push(khomyTra_dongTrong_('', ''));
      nen.push(khomyTra_nenDong_(null));
      return;
    }
    var h = x.hien_thi;
    if (!h) {                                          // server chưa cập nhật bản có hien_thi
      out.push(khomyTra_dongTrong_('Lỗi: API cũ, cần cập nhật server khomy', bay));
      nen.push(khomyTra_nenDong_(khomyTra_MAU.loi));
      return;
    }
    var hang = [h.trang_thai];
    khomyTra_COT_API.forEach(function (c) { hang.push(h[c] || ''); });
    hang.push(bay);
    out.push(hang);
    nen.push(khomyTra_nenDong_(khomyTra_MAU[h.mau] || null));
  });
  vung.setNumberFormat('@').setValues(out).setBackgrounds(nen).setVerticalAlignment('top');
  vung.offset(0, 0, n, 1).setFontColors(nen.map(function (h) { return [h[0] === khomyTra_MAU.ve_vn ? '#ffffff' : null]; }));
  sh.getRange('A1').setNote('Dữ liệu cập nhật lúc ' + khomyTra_ngayGio_(kq.cap_nhat_luc) +
    ' (giờ VN). Tra lần cuối ' + bay + '.');
}

function khomyTra_dongTrong_(b, n) {
  var h = [b];
  for (var i = 0; i < khomyTra_SO_COT - 2; i++) h.push('');
  h.push(n);
  return h;
}

function khomyTra_nenDong_(mauB) {
  var h = [mauB];
  for (var i = 1; i < khomyTra_SO_COT; i++) h.push(null);
  return h;
}
