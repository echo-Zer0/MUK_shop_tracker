(function (global) {
  'use strict';

  var DMY_RE = /^(\d{2})-(\d{2})-(\d{4})$/;
  var ISO_RE = /^(\d{4})-(\d{2})-(\d{2})$/;

  function pad2(n) {
    return String(n).padStart(2, '0');
  }

  function isValidYMD(year, month, day) {
    if (year < 1 || month < 1 || month > 12 || day < 1 || day > 31) {
      return false;
    }
    var dt = new Date(Date.UTC(year, month - 1, day));
    return (
      dt.getUTCFullYear() === year &&
      dt.getUTCMonth() === month - 1 &&
      dt.getUTCDate() === day
    );
  }

  function parseDDMMYYYY(value) {
    if (typeof value !== 'string') {
      return null;
    }
    var match = DMY_RE.exec(value.trim());
    if (!match) {
      return null;
    }
    var day = Number(match[1]);
    var month = Number(match[2]);
    var year = Number(match[3]);
    if (!isValidYMD(year, month, day)) {
      return null;
    }
    return {year: year, month: month, day: day};
  }

  function parseDateInput(value) {
    if (typeof value !== 'string') {
      return null;
    }
    var raw = value.trim();
    if (!raw) {
      return null;
    }
    var dmy = parseDDMMYYYY(raw);
    if (dmy) {
      return dmy;
    }
    var iso = ISO_RE.exec(raw);
    if (!iso) {
      return null;
    }
    var year = Number(iso[1]);
    var month = Number(iso[2]);
    var day = Number(iso[3]);
    if (!isValidYMD(year, month, day)) {
      return null;
    }
    return {year: year, month: month, day: day};
  }

  function formatDDMMYYYY(value) {
    var parsed = null;
    if (value instanceof Date && !Number.isNaN(value.getTime())) {
      parsed = {
        year: value.getFullYear(),
        month: value.getMonth() + 1,
        day: value.getDate(),
      };
    } else if (typeof value === 'string') {
      parsed = parseDateInput(value);
    }
    if (!parsed) {
      return '';
    }
    return pad2(parsed.day) + '-' + pad2(parsed.month) + '-' + String(parsed.year);
  }

  function todayDDMMYYYY() {
    return formatDDMMYYYY(new Date());
  }

  global.ShopTrackerDate = {
    parseDDMMYYYY: parseDDMMYYYY,
    parseDateInput: parseDateInput,
    formatDDMMYYYY: formatDDMMYYYY,
    todayDDMMYYYY: todayDDMMYYYY,
  };
})(window);
