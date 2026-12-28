
// ---------------------------------------------------------------------------
// html/rfcXXXX.html

document.addEventListener('DOMContentLoaded', function () {
  const rfc = new RfcUi();
  rfc.dispInit();
});


class RfcIndexJsonElem {
  static OBSOLETES = 'obs'
  static OBSOLETED_BY = 'obs_by'
  static UPDATES = 'upd'
  static UPDATED_BY = 'upd_by'
  static CURRENT_STATUS = 'st'
  static WG = 'wg'
  static DATE = 'date'
}

// "2018-08" を "2018年8月" に変換する（発行年月が不明なときは null を返す）
function formatRfcDate(date) {
  const m = (date || '').match(/^(\d+)-(\d+)$/);
  return m ? `${parseInt(m[1])}年${parseInt(m[2])}月` : null;
}

class RfcSummaryJsonElem {
  static SUMMARY = 'summary'
}

// RFCステータスに対応するBootstrapのバッジ色
const RFC_STATUS_BADGE_CLASS = {
  // 'Unknown': '',
  'Draft': 'danger', // red
  'Informational': 'warning', // orange
  'Experimental': 'warning', // yellow
  'Best Common Practice': 'danger', // pink
  'Best Current Practice': 'danger', // pink
  'Proposed Standard': 'info', // purple
  'Draft Standard': 'info', // skyblue
  'Internet Standard': 'success', // green
  'Historic': 'secondary', // gray
  // 'Obsolete': '', // brown
};

class RfcUi {
  // RFCのページ表示時に取得する追加情報のファイル（RFC番号の千の位ごとに分割したもの）
  static FETCH_SHARD_DIR = "data-rfc-list";
  // 全RFCの追加情報（改訂の流れのグラフを開いたときだけ取得する）
  static FETCH_FILENAME = "data-rfc-list.json";
  // 誤訳の報告先
  static ISSUE_URL = "https://github.com/tex2e/rfc-translater/issues/new";
  // 報告に含める原文・訳文の最大文字数（URLが長くなりすぎないようにする）
  static ISSUE_TEXT_MAX = 1200;

  constructor() {
    this.domRfcDraft = null;
    this.rfcNumber = null;
  }

  dispInit() {
    // RFCがドラフト版かの判定
    this.domRfcDraft = this._isDraft();
    const domRfcNumber = document.getElementById('rfc_number');
    this.rfcNumber = domRfcNumber ? domRfcNumber.innerText.trim() : null;

    // 編集ページの設定
    const domFooter = this._getFooterHtmlDomElem();
    if (!this.domRfcDraft && domFooter) {
      this._addEventToShowEditPage();
    }

    // 廃止RFCの表示、WGの表示
    this._fetchDataRfcListJson();

    // Errata（正誤表）の件数のバッジと、Errataがある節の見出しの印
    if (!this.domRfcDraft && this.rfcNumber) {
      new RfcErrataUi(parseInt(this.rfcNumber)).setup();
    }

    // ダークモードへの切り替えボタンの表示
    this._dispDarkmodeButton();

    if (this.rfcNumber) {
      this._setBodyLanguages();
      // 段落ごとの操作ボタン（リンクのコピー・原文・誤訳の報告）
      this._setupRowTools();
      // 目次と現在の節名の表示
      this.sectionNav = new RfcSectionNavUi();
      this.sectionNav.setup();
      this._setupReadingMode();
      // 本文中の「Section 4.2」「[BBK17]」を、節・参考文献へのページ内リンクにする
      new RfcInPageLinkUi().setup();
      // 本文中のRFC・節・参考文献へのリンクにマウスを乗せたときの概要表示
      new RfcLinkPreviewUi(this.rfcNumber).setup();
    }
  }

  // 生成済みの旧ページにも、本文の実際の言語を指定する。
  _setBodyLanguages() {
    const paired = document.querySelectorAll('.container > .row > .col-md-6 > :is(.text, .mono-render):not([lang])');
    for (const text of paired) {
      text.lang = text.parentElement.matches(':first-child') ? 'en' : 'ja';
    }
    const originals = document.querySelectorAll('.container > .row > .col-md-12 > pre.text:not([lang])');
    for (const text of originals) {
      text.lang = 'en';
    }
  }

  _setupReadingMode() {
    const container = document.querySelector('.container');
    const bar = this.sectionNav.bar;
    if (!container || !bar) {
      return;
    }
    let hasPairs = false;
    for (const row of container.querySelectorAll(':scope > .row')) {
      const columns = row.querySelectorAll(':scope > .col-md-6');
      if (columns.length !== 2) {
        continue;
      }
      hasPairs = true;
      row.classList.add('rfc-reading-pair');
      if (!columns[1].textContent.trim()) {
        row.classList.add('rfc-reading-untranslated');
      }
    }
    if (!hasPairs) {
      return;
    }

    const select = document.createElement('select');
    select.className = 'rfc-reading-select';
    select.setAttribute('aria-label', '本文の表示');
    select.add(new Option('対訳', 'parallel'));
    select.add(new Option('日本語', 'ja'));
    select.add(new Option('原文', 'en'));
    bar.appendChild(select);
    let saved = null;
    try { saved = localStorage.getItem('rfcReadingMode'); } catch (e) { /* 保存不可 */ }
    select.value = saved === 'ja' || saved === 'en' ? saved : 'parallel';
    container.dataset.rfcReading = select.value;
    this.sectionNav.setReadingMode(select.value);
    select.addEventListener('change', () => {
      // 固定バーで切り替えたときは、表示中の段落の位置を保つ。
      const row = document.elementFromPoint(window.innerWidth / 2, bar.getBoundingClientRect().bottom + 16)
        ?.closest('.row[id], .sec-row');
      const top = row?.getBoundingClientRect().top;
      container.dataset.rfcReading = select.value;
      if (row) {
        window.scrollBy(0, row.getBoundingClientRect().top - top);
      }
      this.sectionNav.setReadingMode(select.value);
      try { localStorage.setItem('rfcReadingMode', select.value); } catch (e) { /* 保存不可 */ }
    });
  }

  _isDraft() {
    return document.getElementById('rfc_draft');
  }

  _getFooterHtmlDomElem() {
    return document.getElementById('rfc_footer')
  }

  _addEventToShowEditPage() {
    // 画面を4回連続クリックで編集ページへ移動
    const rfcNumber = parseInt(this.rfcNumber);
    window.addEventListener('click', function (evt) {
      if (evt.detail === 4) {
        const result = window.confirm("編集ページに移動します");
        if (result) {
          window.location.href = `edit.html?rfc=${rfcNumber}`;
        }
      }
    });
  }

  _fetchDataRfcListJson() {
    // ドラフト版には廃止・ステータス等の情報がない
    if (this.domRfcDraft || !this.rfcNumber) {
      return;
    }
    const rfcNumber = parseInt(this.rfcNumber);
    // 全RFC分（約1MB）ではなく、このRFCを含む千件分だけを取得する
    const shardUrl = `${RfcUi.FETCH_SHARD_DIR}/${Math.floor(rfcNumber / 1000)}.json`;
    fetch(shardUrl)
      .then(res => res.ok ? res.json() : Promise.reject(res.status))
      .catch(() => fetch(RfcUi.FETCH_FILENAME).then(res => res.json()))  // 分割ファイルがない環境向け
      .then(data => {
        const datum = data[rfcNumber];
        this._showAlertWhenObsoleted(rfcNumber, datum);
        this._showAlertWhenUpdated(rfcNumber, datum);
        this._showDate(rfcNumber, datum);
        this._showWg(rfcNumber, datum);

        // RFCの変遷グラフ表示ボタンの設定（グラフの描画に必要な全RFC分は開いたときに取得する）
        new RfcHistoryGraphUi(rfcNumber, data).setup();
      })
      .catch(err => console.warn('data-rfc-list:', err));
  }

  _getAlertHtmlDomElem() {
    return document.getElementById('rfc_alert');
  }

  _showAlertWhenObsoleted(_rfcNumber, datum) {
    // 対象RFCが廃止されたか確認し、廃止なら修正版RFCへのリンクを表示する。
    const domRfcAlert = this._getAlertHtmlDomElem();
    if (!this.domRfcDraft && domRfcAlert) {
      // RFCの廃止と修正版の表示
      if (datum && datum[RfcIndexJsonElem.OBSOLETED_BY]) {
        domRfcAlert.classList.remove("hidden");

        const domRfcAlertObsoletedBy = document.getElementById('rfc_alert_obsoleted_by');
        let rfc_links = "";
        if (datum[RfcIndexJsonElem.OBSOLETED_BY].length >= 1) {
          for (let i = 0; i < datum[RfcIndexJsonElem.OBSOLETED_BY].length; i++) {
            let rfcNumber = datum[RfcIndexJsonElem.OBSOLETED_BY][i];
            rfc_links += `<a href="./rfc${rfcNumber}.html">RFC ${rfcNumber}</a>`;
            if (i + 1 < datum[RfcIndexJsonElem.OBSOLETED_BY].length) {
              rfc_links += ", ";
            }
          }
        }
        if (rfc_links !== "") {
          domRfcAlertObsoletedBy.innerHTML = `このRFCは廃止されました。修正版は <span>${rfc_links}</span> です。`;
        }
      }

      // RFCステータスの表示
      if (datum && datum[RfcIndexJsonElem.CURRENT_STATUS]) {
        const domRfcStatus = document.getElementById('rfc_status');
        const status = datum[RfcIndexJsonElem.CURRENT_STATUS];
        const badge_class = RFC_STATUS_BADGE_CLASS[status];

        domRfcStatus.innerHTML = `<a href="https://www.rfc-editor.org/rfc/rfc2026#section-4.1" class="badge badge-pill badge-${badge_class}">${status}</a>`;
      }
    }
  }

  // 対象RFCが他のRFCで更新されていれば、ステータスの右隣に「更新あり」のバッジを出す。
  // 更新したRFCの一覧は常には表示せず、バッジを押したときだけ廃止の警告の下に開く。
  _showAlertWhenUpdated(_rfcNumber, datum) {
    const domRfcAlert = this._getAlertHtmlDomElem();
    const domRfcStatus = document.getElementById('rfc_status');
    const updatedBy = datum ? datum[RfcIndexJsonElem.UPDATED_BY] : null;
    if (this.domRfcDraft || !domRfcAlert || !domRfcStatus || !updatedBy || updatedBy.length === 0) {
      return;
    }
    const domDetail = document.createElement('div');
    domDetail.id = 'rfc_alert_updated_by';
    domDetail.className = 'alert alert-warning';
    domDetail.setAttribute('role', 'note');
    domDetail.hidden = true;
    domDetail.append('このRFCは ');
    updatedBy.forEach((rfcNumber, i) => {
      if (i > 0) {
        domDetail.append(', ');
      }
      const link = document.createElement('a');
      // RFC 2220 未満は翻訳対象外のため、IETFのサイトへリンクする
      link.href = (parseInt(rfcNumber) < 2220)
        ? `https://datatracker.ietf.org/doc/html/rfc${rfcNumber}` : `./rfc${rfcNumber}.html`;
      link.textContent = `RFC ${rfcNumber}`;
      domDetail.appendChild(link);
    });
    domDetail.append(' によって更新されています。あわせて参照してください。');
    domRfcAlert.after(domDetail);

    const badge = document.createElement('button');
    badge.type = 'button';
    badge.id = 'rfc_updated_badge';
    badge.className = 'badge badge-pill badge-warning';
    badge.textContent = `更新あり ${updatedBy.length}`;
    badge.title = 'このRFCを更新したRFCの一覧を表示します';
    badge.setAttribute('aria-expanded', 'false');
    badge.setAttribute('aria-controls', domDetail.id);
    badge.addEventListener('click', () => {
      domDetail.hidden = !domDetail.hidden;
      badge.setAttribute('aria-expanded', String(!domDetail.hidden));
    });
    domRfcStatus.insertAdjacentElement('afterend', badge);
  }

  _showDate(_rfcNumber, datum) {
    // RFCの発行年月を、ステータスの左隣に表示する
    const domRfcStatus = document.getElementById('rfc_status');
    if (this.domRfcDraft || !domRfcStatus || !datum) {
      return;
    }
    const date = formatRfcDate(datum[RfcIndexJsonElem.DATE]);
    if (!date) {
      return;
    }
    const domRfcDate = document.createElement('span');
    domRfcDate.id = 'rfc_date';
    domRfcDate.textContent = `, 発行 : ${date}`;
    domRfcStatus.insertAdjacentElement('beforebegin', domRfcDate);
  }

  _getWgHtmlDomElem() {
    return document.getElementById('rfc_wg');
  }

  _showWg(_rfc_number, datum) {
    // 対象RFCがWorkingGroupによって発行されたRFCの場合、WorkingGroupへのリンクを表示する。
    const domRfcWg = this._getWgHtmlDomElem();
    if (!this.domRfcDraft && domRfcWg && datum) {
      const wg = datum[RfcIndexJsonElem.WG];
      if (wg) {
        domRfcWg.innerHTML = `<a href="https://datatracker.ietf.org/wg/${wg}/documents/" class="badge badge-primary">${wg}</a>`;
      }
    }
  }

  _dispDarkmodeButton() {
    const darkModeHTML = {
      'Light': '<svg viewBox="0 0 24 24" width="24" height="24" class="lightToggleIcon"><path fill="currentColor" d="M12,9c1.65,0,3,1.35,3,3s-1.35,3-3,3s-3-1.35-3-3S10.35,9,12,9 M12,7c-2.76,0-5,2.24-5,5s2.24,5,5,5s5-2.24,5-5 S14.76,7,12,7L12,7z M2,13l2,0c0.55,0,1-0.45,1-1s-0.45-1-1-1l-2,0c-0.55,0-1,0.45-1,1S1.45,13,2,13z M20,13l2,0c0.55,0,1-0.45,1-1 s-0.45-1-1-1l-2,0c-0.55,0-1,0.45-1,1S19.45,13,20,13z M11,2v2c0,0.55,0.45,1,1,1s1-0.45,1-1V2c0-0.55-0.45-1-1-1S11,1.45,11,2z M11,20v2c0,0.55,0.45,1,1,1s1-0.45,1-1v-2c0-0.55-0.45-1-1-1C11.45,19,11,19.45,11,20z M5.99,4.58c-0.39-0.39-1.03-0.39-1.41,0 c-0.39,0.39-0.39,1.03,0,1.41l1.06,1.06c0.39,0.39,1.03,0.39,1.41,0s0.39-1.03,0-1.41L5.99,4.58z M18.36,16.95 c-0.39-0.39-1.03-0.39-1.41,0c-0.39,0.39-0.39,1.03,0,1.41l1.06,1.06c0.39,0.39,1.03,0.39,1.41,0c0.39-0.39,0.39-1.03,0-1.41 L18.36,16.95z M19.42,5.99c0.39-0.39,0.39-1.03,0-1.41c-0.39-0.39-1.03-0.39-1.41,0l-1.06,1.06c-0.39,0.39-0.39,1.03,0,1.41 s1.03,0.39,1.41,0L19.42,5.99z M7.05,18.36c0.39-0.39,0.39-1.03,0-1.41c-0.39-0.39-1.03-0.39-1.41,0l-1.06,1.06 c-0.39,0.39-0.39,1.03,0,1.41s1.03,0.39,1.41,0L7.05,18.36z"></path></svg>',
      'Dark': '<svg viewBox="0 0 24 24" width="24" height="24" class="darkToggleIcon"><path fill="currentColor" d="M9.37,5.51C9.19,6.15,9.1,6.82,9.1,7.5c0,4.08,3.32,7.4,7.4,7.4c0.68,0,1.35-0.09,1.99-0.27C17.45,17.19,14.93,19,12,19 c-3.86,0-7-3.14-7-7C5,9.07,6.81,6.55,9.37,5.51z M12,3c-4.97,0-9,4.03-9,9s4.03,9,9,9s9-4.03,9-9c0-0.46-0.04-0.92-0.1-1.36 c-0.98,1.37-2.58,2.26-4.4,2.26c-2.98,0-5.4-2.42-5.4-5.4c0-1.81,0.89-3.42,2.26-4.4C12.92,3.04,12.46,3,12,3L12,3z"></path></svg>',
    }
    const root = document.documentElement;
    const themeToggleButton = document.createElement('button');
    const navbarText = document.querySelector('#navbarText .navbar-nav:last-child');
    const buttonToOriginal = navbarText.childNodes[0];
    // 表示中のテーマに合わせて、切り替え先のアイコンと説明を設定する
    const render = () => {
      const isDark = root.classList.contains('dark-theme');
      themeToggleButton.innerHTML = isDark ? darkModeHTML['Light'] : darkModeHTML['Dark'];
      const label = isDark ? 'ライトテーマに切り替え' : 'ダークテーマに切り替え';
      themeToggleButton.setAttribute('aria-label', label);
      themeToggleButton.title = label;
    };
    themeToggleButton.type = 'button';
    themeToggleButton.classList.add('btn', 'btn-light', 'btn-sm', 'darkModeToggleIcon');
    themeToggleButton.addEventListener('click', function () {
      const isDark = root.classList.toggle('dark-theme');
      try {
        localStorage.setItem('isDarkMode', isDark.toString());
      } catch (e) { /* 保存できなくても表示は切り替える */ }
      render();
    });
    // 明示的に選んでいないときは、OSの設定の変更に追従する
    const media = window.matchMedia('(prefers-color-scheme: dark)');
    media.addEventListener('change', (evt) => {
      let saved = null;
      try { saved = localStorage.getItem('isDarkMode'); } catch (e) { /* 無視 */ }
      if (saved === null) {
        root.classList.toggle('dark-theme', evt.matches);
        render();
      }
    });
    render();
    navbarText.insertBefore(themeToggleButton, buttonToOriginal);
  }

  // 本文の見出し（英語側。data-section に章節番号を持つ）
  _getSectionHeadings() {
    if (!this.sectionHeadings) {
      this.sectionHeadings = Array.from(document.querySelectorAll('.sec-row .text[id]'));
    }
    return this.sectionHeadings;
  }

  // 指定した要素が属する節の見出し（なければ null）
  _findSectionHeadingOf(elem) {
    const headings = this._getSectionHeadings();
    let found = null;
    for (const h of headings) {
      if (h.compareDocumentPosition(elem) & Node.DOCUMENT_POSITION_FOLLOWING || h === elem) {
        found = h;
      } else {
        break;
      }
    }
    return found;
  }

  // 原文の該当節へのURL（"4.1.2" → #section-4.1.2、"A.1" → #appendix-A.1）
  _getOrigUrl(heading) {
    const origLink = document.querySelector('.URL a');
    const base = origLink ? origLink.href : null;
    if (!base) {
      return null;
    }
    const section = heading ? heading.dataset.section : null;
    if (!section) {
      return base;
    }
    const kind = /^\d/.test(section) ? 'section' : 'appendix';
    return `${base}#${kind}-${section}`;
  }

  // 段落にマウスを乗せたとき、左側に操作ボタンを表示する
  _setupRowTools() {
    const container = document.querySelector('.container');
    if (!container) {
      return;
    }
    container.classList.add('row-tools-enabled');
    const tools = document.createElement('div');
    tools.classList.add('row-tools');
    tools.innerHTML = `
      <a href="#" class="row-tool-link" title="この段落へのリンクをコピー">リンク</a>
      <a href="#" class="row-tool-orig" target="_blank" rel="noopener" title="この節の原文を開く">原文</a>
      <a href="#" class="row-tool-report" target="_blank" rel="noopener" title="この段落の誤訳をGitHubで報告">報告</a>
    `;
    let currentRow = null;
    const show = (row) => {
      if (row === currentRow) {
        return;
      }
      currentRow = row;
      const anchorId = this._getRowAnchorId(row);
      const heading = this._findSectionHeadingOf(row);
      tools.querySelector('.row-tool-link').href = `#${anchorId}`;
      tools.querySelector('.row-tool-orig').href = this._getOrigUrl(heading);
      const report = tools.querySelector('.row-tool-report');
      report.classList.toggle('hidden', !!this.domRfcDraft);
      report.href = this._makeIssueUrl(row, anchorId, heading);
      row.appendChild(tools);
    };
    // スクロールだけで別の段落へ移動させず、ボタンへマウスを動かして操作できるようにする。
    container.addEventListener('pointermove', (evt) => {
      const row = evt.target.closest('.row[id], .sec-row');
      if (row) {
        show(row);
      }
    });
    tools.querySelector('.row-tool-link').addEventListener('click', (evt) => {
      evt.preventDefault();
      const anchorId = this._getRowAnchorId(currentRow);
      const url = `${location.origin}${location.pathname}#${anchorId}`;
      // replaceState では :target が更新されないため、強調表示はクラスで行う
      history.replaceState(null, '', `#${anchorId}`);
      document.querySelectorAll('.rt-highlight').forEach(el => el.classList.remove('rt-highlight'));
      currentRow.classList.add('rt-highlight');
      this._copyToClipboard(url);
    });
  }

  // 段落または見出しのID
  _getRowAnchorId(row) {
    if (row.classList.contains('sec-row')) {
      const h = row.querySelector('.text[id]');
      return h ? h.id : '';
    }
    return row.id;
  }

  _copyToClipboard(text) {
    const done = () => this._toast('リンクをコピーしました');
    if (navigator.clipboard && window.isSecureContext) {
      navigator.clipboard.writeText(text).then(done, () => window.prompt('リンク', text));
    } else {
      window.prompt('リンク', text);
    }
  }

  _toast(message) {
    if (!this.toastElem) {
      this.toastElem = document.createElement('div');
      this.toastElem.classList.add('rt-toast');
      this.toastElem.setAttribute('role', 'status');
      document.body.appendChild(this.toastElem);
    }
    this.toastElem.textContent = message;
    this.toastElem.classList.add('rt-toast-show');
    clearTimeout(this.toastTimer);
    this.toastTimer = setTimeout(() => this.toastElem.classList.remove('rt-toast-show'), 1600);
  }

  _truncate(text) {
    text = text.trim().replace(/\n{3,}/g, '\n\n');
    return text.length > RfcUi.ISSUE_TEXT_MAX ? text.slice(0, RfcUi.ISSUE_TEXT_MAX) + ' …(省略)' : text;
  }

  // 段落の誤訳報告用のGitHub Issue作成URL
  _makeIssueUrl(row, anchorId, heading) {
    const pageUrl = `${location.origin}${location.pathname}`;
    const sectionLabel = heading && heading.dataset.section ? ` §${heading.dataset.section}` : '';
    const texts = row.querySelectorAll('.text');
    const en = texts[0]?.innerText || texts[0]?.textContent || '';
    const ja = texts[1]?.innerText || texts[1]?.textContent || '';
    const title = `RFC ${this.rfcNumber}${sectionLabel} の翻訳の誤り`;
    const lines = [];
    lines.push(`対象: ${pageUrl}#${anchorId}`, '');
    lines.push('## 原文', '```', this._truncate(en), '```', '');
    if (ja.trim()) {
      lines.push('## 現在の訳', '```', this._truncate(ja), '```', '');
    }
    lines.push('## 問題点・修正案', '');
    const params = new URLSearchParams({ title: title, body: lines.join('\n') });
    return `${RfcUi.ISSUE_URL}?${params.toString()}`;
  }

}


// ---------------------------------------------------------------------------
// html/rfcXXXX.html : 本文中の節・参考文献の参照をページ内リンクにする

// RFC Editor に報告されたErrata（正誤表）を表示する。
// データは html/data-rfc-errata/N.json（RFC番号の千の位ごと）にあり、1件は [ID, 状態, 種類, 対象の節, [節番号...]]。
// 未確認（Reported）と却下（Rejected）のものはデータに含めていない。
class RfcErrataUi {
  static FETCH_SHARD_DIR = 'data-rfc-errata';
  static STATUS = {
    V: { label: '確認済み', title: 'Verified: 誤りと確認されたもの', cls: 'verified' },
    H: { label: '改訂時に対応', title: 'Held for Document Update: 次の改訂で検討するもの', cls: 'held' },
  };
  static TYPE = { T: '技術的', E: '編集上' };
  // バッジの色: 確認済み（Verified）の修正が1件でもあれば赤、改訂時に対応（Held）だけなら黄
  static badgeClass(errata) {
    return errata.some(e => e[1] === 'V') ? 'badge-danger rfc-errata-badge-verified' : 'badge-warning rfc-errata-badge-held';
  }
  // 原文と修正文の差分を強調する上限（単語数の積）。これを超える長さでは強調せずにそのまま出す
  static DIFF_MAX_CELLS = 4000000;

  constructor(rfcNumber) {
    this.rfcNumber = rfcNumber;
    this.details = null;  // 原文・修正文・補足（data/N000/rfcNXXX-errata.json）は開いたときだけ取得する
  }

  // 各Errataの原文・修正文・補足を取得する（ID → 内容）
  _fetchDetails() {
    if (!this.details) {
      const dir = String(Math.floor(this.rfcNumber / 1000) * 1000).padStart(4, '0');
      this.details = fetch(`../data/${dir}/rfc${this.rfcNumber}-errata.json`)
        .then(res => res.ok ? res.json() : Promise.reject(res.status))
        .then(data => new Map(data.errata.map(e => [e.id, e])))
        .catch(err => {
          console.warn('rfc-errata:', err);
          this.details = null;  // 次に開いたときに取得し直す
          return new Map();
        });
    }
    return this.details;
  }

  setup() {
    fetch(`${RfcErrataUi.FETCH_SHARD_DIR}/${Math.floor(this.rfcNumber / 1000)}.json`)
      .then(res => res.ok ? res.json() : Promise.reject(res.status))
      .then(data => {
        const errata = data[this.rfcNumber];
        if (errata && errata.length > 0) {
          this._collectSections();
          this._showBadge(errata);
          this._markSections(errata);
        }
      })
      .catch(err => console.warn('data-rfc-errata:', err));
  }

  _collectSections() {
    this.sections = new Map();  // 節番号 → 見出しの要素
    document.querySelectorAll('.container .sec-row [data-section][id]').forEach(el => {
      if (!this.sections.has(el.dataset.section)) {
        this.sections.set(el.dataset.section, el);
      }
    });
  }

  // ステータスの並び（WGのバッジの左）に「Errata N」のバッジを出し、押すと一覧を開く
  _showBadge(errata) {
    const domRfcAlert = document.getElementById('rfc_alert');
    const domRfcWg = document.getElementById('rfc_wg');
    if (!domRfcAlert || !domRfcWg) {
      return;
    }
    const domDetail = document.createElement('div');
    domDetail.id = 'rfc_errata_list';
    domDetail.className = 'alert alert-info rfc-errata-panel';
    domDetail.setAttribute('role', 'note');
    domDetail.hidden = true;
    const head = document.createElement('div');
    head.append(`このRFCには、${errata.length}件の Errata（正誤表）が報告されています。`);
    const linkAll = document.createElement('a');
    linkAll.href = `https://www.rfc-editor.org/errata/rfc${this.rfcNumber}`;
    linkAll.textContent = 'RFC Editor の一覧';
    linkAll.target = '_blank';
    linkAll.rel = 'noopener';
    head.append('（', linkAll, '）');
    domDetail.append(head, this._makeList(errata, true));
    domRfcAlert.after(domDetail);

    const counts = { V: 0, H: 0 };
    errata.forEach(e => { counts[e[1]] = (counts[e[1]] || 0) + 1; });
    const badge = document.createElement('button');
    badge.type = 'button';
    badge.id = 'rfc_errata_badge';
    badge.className = `badge badge-pill ${RfcErrataUi.badgeClass(errata)}`;
    badge.textContent = `Errata ${errata.length}`;
    badge.title = 'Errata（正誤表）の一覧を表示します\n' +
      Object.entries(RfcErrataUi.STATUS).map(([k, v]) => `${v.label}: ${counts[k] || 0}件`).join(' / ');
    badge.setAttribute('aria-expanded', 'false');
    badge.setAttribute('aria-controls', domDetail.id);
    badge.addEventListener('click', () => {
      domDetail.hidden = !domDetail.hidden;
      badge.setAttribute('aria-expanded', String(!domDetail.hidden));
    });
    domRfcWg.insertAdjacentElement('beforebegin', badge);
  }

  // Errataの一覧（1件1行: 状態・種類・対象の節・ID）
  _makeList(errata, withSection) {
    const list = document.createElement('ul');
    list.className = 'rfc-errata-list';
    errata.forEach(([id, status, type, label, sections]) => {
      const item = document.createElement('li');
      const st = RfcErrataUi.STATUS[status] || { label: status, title: '', cls: '' };
      const domStatus = document.createElement('span');
      domStatus.className = `rfc-errata-status rfc-errata-${st.cls}`;
      domStatus.textContent = st.label;
      domStatus.title = st.title;
      item.append(domStatus, ` ${RfcErrataUi.TYPE[type] || ''}`);
      if (withSection) {
        item.append(' ', this._makeSectionLabel(label, sections));
      }
      const link = document.createElement('a');
      link.href = `https://www.rfc-editor.org/errata/eid${id}`;
      link.textContent = `Errata ID ${id}`;
      link.target = '_blank';
      link.rel = 'noopener';
      item.append(' — ', link, ' ', this._makeDetailToggle(id, item));
      list.appendChild(item);
    });
    return list;
  }

  // 「内容」ボタン。押すと原文・修正文・補足をその項目の下に開く
  _makeDetailToggle(id, item) {
    const toggle = document.createElement('button');
    toggle.type = 'button';
    toggle.className = 'btn btn-link btn-sm rfc-errata-toggle';
    toggle.textContent = '内容を見る';
    toggle.setAttribute('aria-expanded', 'false');
    let domDetail = null;
    toggle.addEventListener('click', () => {
      const open = toggle.getAttribute('aria-expanded') !== 'true';
      toggle.setAttribute('aria-expanded', String(open));
      toggle.textContent = open ? '内容を閉じる' : '内容を見る';
      if (domDetail) {
        domDetail.hidden = !open;
        return;
      }
      domDetail = document.createElement('div');
      domDetail.className = 'rfc-errata-detail';
      domDetail.textContent = '読み込み中…';
      item.appendChild(domDetail);
      this._fetchDetails().then(details => {
        domDetail.textContent = '';
        const detail = details.get(id);
        if (!detail) {
          domDetail.append('内容を取得できませんでした。RFC Editor のページを参照してください。');
          return;
        }
        this._fillDetail(domDetail, detail);
      });
    });
    return toggle;
  }

  // 原文・修正文（変わった単語を強調）・補足・報告日。原文は英語のまま表示する
  _fillDetail(domDetail, detail) {
    const [origMarked, correctMarked] = this._diffWords(detail.orig, detail.correct);
    const addBlock = (title, nodes, cls) => {
      if (nodes.length === 0) {
        return;
      }
      const domTitle = document.createElement('div');
      domTitle.className = 'rfc-errata-detail-title';
      domTitle.textContent = title;
      const domBody = document.createElement('pre');
      domBody.className = `rfc-errata-detail-text ${cls}`;
      domBody.append(...nodes);
      domDetail.append(domTitle, domBody);
    };
    addBlock('誤り（Original Text）', origMarked, 'rfc-errata-orig');
    addBlock('修正（Corrected Text）', correctMarked, 'rfc-errata-correct');
    addBlock('補足（Notes）', detail.notes ? [detail.notes] : [], 'rfc-errata-notes');
    if (detail.date) {
      const domDate = document.createElement('div');
      domDate.className = 'rfc-errata-detail-date';
      domDate.textContent = `報告日: ${detail.date}`;
      domDetail.appendChild(domDate);
    }
  }

  // 原文と修正文を単語（空白を含む）単位で比べ、消えた語を <del>、加わった語を <ins> で囲む
  _diffWords(orig, correct) {
    const a = orig ? orig.split(/(\s+)/) : [];
    const b = correct ? correct.split(/(\s+)/) : [];
    const plain = (tokens) => tokens.length > 0 ? [tokens.join('')] : [];
    if (a.length === 0 || b.length === 0 || a.length * b.length > RfcErrataUi.DIFF_MAX_CELLS) {
      return [plain(a), plain(b)];
    }
    // 最長共通部分列（LCS）の長さの表
    const n = a.length, m = b.length;
    const lcs = Array.from({ length: n + 1 }, () => new Uint32Array(m + 1));
    for (let i = n - 1; i >= 0; i--) {
      for (let j = m - 1; j >= 0; j--) {
        lcs[i][j] = (a[i] === b[j]) ? lcs[i + 1][j + 1] + 1 : Math.max(lcs[i + 1][j], lcs[i][j + 1]);
      }
    }
    const outA = [], outB = [];
    const push = (out, tag, token) => {
      const last = out[out.length - 1];
      if (tag === null) {
        if (typeof last === 'string') {
          out[out.length - 1] = last + token;
        } else {
          out.push(token);
        }
      } else if (last && last.tagName === tag.toUpperCase()) {
        last.textContent += token;
      } else {
        const el = document.createElement(tag);
        el.textContent = token;
        out.push(el);
      }
    };
    // 空白だけの違いは強調しない
    const isSpace = (t) => /^\s*$/.test(t);
    let i = 0, j = 0;
    while (i < n && j < m) {
      if (a[i] === b[j]) {
        push(outA, null, a[i++]);
        push(outB, null, b[j++]);
      } else if (lcs[i + 1][j] >= lcs[i][j + 1]) {
        push(outA, isSpace(a[i]) ? null : 'del', a[i]);
        i++;
      } else {
        push(outB, isSpace(b[j]) ? null : 'ins', b[j]);
        j++;
      }
    }
    for (; i < n; i++) push(outA, isSpace(a[i]) ? null : 'del', a[i]);
    for (; j < m; j++) push(outB, isSpace(b[j]) ? null : 'ins', b[j]);
    return [outA, outB];
  }

  // 対象の節。ページ内にある節は見出しへのリンクにする（"GLOBAL" のような自由記述はそのまま出す）
  _makeSectionLabel(label, sections) {
    const domLabel = document.createElement('span');
    domLabel.className = 'rfc-errata-section';
    const linked = sections.filter(sec => this.sections.has(sec));
    if (linked.length === 0) {
      domLabel.textContent = label ? `（${label}）` : '';
      return domLabel;
    }
    domLabel.append('（');
    linked.forEach((sec, i) => {
      if (i > 0) {
        domLabel.append(', ');
      }
      const link = document.createElement('a');
      link.href = `#${this.sections.get(sec).id}`;
      link.textContent = /^[A-Z]/.test(sec) ? `付録${sec}` : `${sec}節`;
      domLabel.appendChild(link);
    });
    domLabel.append('）');
    return domLabel;
  }

  // Errataがある節の見出しに印を付け、押すとその節のErrataを見出しの下に開く。
  // 印は見出し（.text）の外に置く（見出しの文字列を目次やリンクの概要表示が使うため）
  _markSections(errata) {
    const bySection = new Map();
    errata.forEach(e => {
      for (const sec of e[4]) {
        if (this.sections.has(sec)) {
          if (!bySection.has(sec)) {
            bySection.set(sec, []);
          }
          bySection.get(sec).push(e);
        }
      }
    });
    bySection.forEach((items, sec) => {
      const heading = this.sections.get(sec);
      const row = heading.closest('.sec-row');
      const cols = row ? row.querySelectorAll(':scope > div') : [];
      const col = cols[cols.length - 1];
      if (!col) {
        return;
      }
      const panel = document.createElement('div');
      panel.id = `errata-${heading.id}`;
      panel.className = 'alert alert-info rfc-errata-panel rfc-errata-section-panel';
      panel.hidden = true;
      const domMessage = document.createElement('div');
      domMessage.textContent = `この節には、${items.length}件の Errata が報告されています。`;
      panel.append(domMessage, this._makeList(items, false));
      row.after(panel);

      const mark = document.createElement('button');
      mark.type = 'button';
      mark.className = `badge badge-pill ${RfcErrataUi.badgeClass(items)} rfc-errata-mark`;
      mark.textContent = `Errata ${items.length}`;
      mark.title = 'この節のErrata（正誤表）を表示します';
      mark.setAttribute('aria-expanded', 'false');
      mark.setAttribute('aria-controls', panel.id);
      mark.addEventListener('click', () => {
        panel.hidden = !panel.hidden;
        mark.setAttribute('aria-expanded', String(!panel.hidden));
        // 節の中のErrataは件数が少ないため、原文と修正文を最初から開いておく
        if (!panel.hidden && !panel.dataset.opened) {
          panel.dataset.opened = '1';
          panel.querySelectorAll('.rfc-errata-toggle[aria-expanded="false"]').forEach(btn => btn.click());
        }
      });
      col.classList.add('rfc-errata-marked');
      col.appendChild(mark);
    });
  }
}

class RfcInPageLinkUi {
  static CSSCLASS_LINK = 'rfc-inpage-link';
  static KIND_SECTION = 'section';
  static KIND_REF = 'ref';
  // 節番号（"4.4.2", "A", "B.1"）。"4.e" や "4a" のように続きがあるものは節番号とみなさない
  static NUM = '(?:[A-Z]|\\d+)(?:\\.\\d+)*(?![A-Za-z0-9]|\\.[A-Za-z0-9])';
  // 英語: "Section 4.2", "Appendix A.1", "Sections 3 and 4.1", "Sections 4.1, 4.2, and 4.3"（古いRFCの小文字の "section 14.9" も含む）
  static RE_EN = new RegExp(
    `\\b([Ss]ections|[Aa]ppendices|[Ss]ection|[Aa]ppendix)\\s+(${RfcInPageLinkUi.NUM})` +
    `((?:,?\\s*(?:,|and|or|through|to)\\s+${RfcInPageLinkUi.NUM})*)`, 'g');
  // 日本語: "セクション4.2", "付録A", "4.2節", "第4節", "4.2.1項"
  static RE_JA = new RegExp(
    `(?:セクション|付録)\\s?(${RfcInPageLinkUi.NUM})|第?(${RfcInPageLinkUi.NUM})\\s?節|(\\d+(?:\\.\\d+)+)\\s?項`, 'g');
  // 参考文献の引用（"[BBK17]", "[I-D.ietf-tls-esni]"）
  static RE_REF = /\[([A-Za-z0-9][^\[\]\s]{0,63})\]/g;
  // 直後が次の形なら他の文書の節を指している
  //   「of [RFC5246]」「in RFC 5246」「from [RFC9843]」「, of [TLS1.0]」「in STD 10」「in the [RFC2911] document」「in the IPFIX protocol [RFC5101]」
  //   「of CMS [RFC5652]」「of the DNS specification [RFC1035]」（文書名の後に引用が続く）
  //   「of the RTP specification」「of that document」「of the RFC」（引用のない文書）
  //   「of ICE」「of the TLP」「of Unicode Technical Standard #35」（大文字で始まる文書名）
  //   「(as described in Section 3 of stringprep)」（括弧を閉じる直前の1語の文書名）
  //   「of "The Internet Standards Process"」「of RFC-1787」「of the RFC 3102」「of <http://...>」
  // 「of this document」「of the present document」はこの文書の節なので除く
  // 「in」は「in the "Foo" registry」のようにこの文書の節でも続くことが多いため、引用とRFC番号だけを見る
  // 「from」は変更履歴の「Changed text in Section 3.1.3 from "..."」があるため、引用とRFC番号だけを見る
  static RE_OTHER_DOC_AFTER = new RegExp(
    '^\\s*(?:' +
      ',\\s*of\\s+\\[' +
      '|of\\s+(?:\\[|(?:the\\s+)?[Rr][Ff][Cc][-\\s]?\\d|(?:the\\s+)?["\u201c<]' +
        '|(?!this\\b|these\\b|the present\\b)(?:[^.;:\\[\\]()"\\n]|\\.(?=\\d)|\\([^()\\n]{0,40}\\)|"[^"\\n]{0,60}"){1,80}?\\[' +
        '|(?:the|that|those)\\s+(?:same\\s+)?(?:document(?!\\s+body)|RFC|specification|spec|paper|memo|draft|standard|report)s?\\b' +
        '|the\\s+(?!present\\b)(?:[^.;:\\[\\]()\\n]|\\.(?=\\d)){1,40}?\\s(?:specification|spec|document|standard|draft|protocol)\\b' +
        '|(?:the\\s+)?(?!This\\b|These\\b)[A-Z]' +
        '|[A-Za-z][\\w-]*\\s*\\))' +
      '|in\\s+(?:\\[|(?:the\\s+)?RFC[-\\s]?\\d|["\u201c<]|(?:STD|BCP)\\s?\\d|the\\s+\\[|the\\s+(?:[\\w-]+\\s+){0,3}document\\b' +
        '|the\\s+(?!IANA\\b)[A-Z][\\w-]*(?:\\s+[A-Z][\\w-]*)*(?:\\s+[a-z]+)?\\s+\\[' +
        '|(?!this\\b|these\\b|the\\b)(?:[^.;:\\[\\]()\\n]|\\.(?=\\d)){1,60}?\\[)' +
      '|from\\s+(?:\\[|(?:the\\s+)?RFC[-\\s]?\\d)' +
    ')');
  // 直前が次の形なら他の文書の節を指している
  //   「[RFC5246], 」「RFC 5246 の」「[RFC5246]の」「[RFC6749]（OAuth 2.0）の」「「RFC8723」の」
  //   「stringprep's Section 6」「RFC 793's Section 3」「[BEEP]'s Section 9」（「This document's」は除く）
  //   「RFC 7613 (this document), Section 3.2」は、この文書の節なので除く
  //   「DNS仕様の」「RTP仕様書の」「法的規定の」（「本仕様の」「このドキュメントの」はこの文書なので除く）
  //   「（StringPrepの」「[QUIC-TLSの」（括弧の直後の英字の文書名。崩れた引用も含む）
  //   「[RFC7926]のセクション1.1の」（他の文書の節に続く節。崩れた訳文に多い）
  //   「Trust Legal Provisionsの」「TLPの」（著作権表示が参照する IETF Trust の規定）
  //   「<https://.../FAQ.pdf>の」「（https://.../sp800-63b.html）の」（URLで示した文書）
  static RE_OTHER_DOC_BEFORE = new RegExp(
    '(?:' +
      '(?:\\]|RFC\\s?\\d+)[）)」"\u201d]*\\s*(?:[（(](?![Tt]his\\b|この|本)[^（）()]{0,40}[）)])?,?\\s*(?:の\\s*)?' +
      '|(?:(?<![Tt]his |the present |[Tt]his document|[Tt]his specification)\\b[A-Za-z0-9][\\w.-]*|\\])\'s\\s*' +
      '|(?<!本|この|当|同)(?:仕様書?|文書|ドキュメント|規格|規定|契約)\\s*の\\s*' +
      '|[\\[（(「"][A-Za-z][\\w.-]*\\s*の\\s*' +
      '|(?:\\]|RFC\\s?\\d+)[）)」]*\\s*の\\s*(?:セクション|付録)\\s?[0-9A-Z.]+\\s*の\\s*' +
      '|(?:Provisions|TLP)\\s*の\\s*' +
      '|(?:>|\\.(?:pdf|html?|txt))[）)]?\\s*の\\s*' +
    ')$');

  setup() {
    this.sections = new Map();  // 節番号 → 見出しのid
    document.querySelectorAll('.container [data-section][id]').forEach(el => {
      if (!this.sections.has(el.dataset.section)) {
        this.sections.set(el.dataset.section, el.id);
      }
    });
    this.refs = new Map();      // 引用ラベル → 参考文献の段落のid
    this.refRows = new Set();
    this._collectReferences();

    const texts = document.querySelectorAll('.container .row:not(.sec-row) p.text');
    texts.forEach(el => {
      if (!this.refRows.has(el.closest('.row'))) {
        this._linkify(el);
      }
    });
  }

  // 「References」の節にある「[ラベル] 著者, ...」で始まる段落を参考文献の項目とする
  _collectReferences() {
    let inReferences = false;
    document.querySelectorAll('.container > .row').forEach(row => {
      if (row.classList.contains('sec-row')) {
        const heading = row.querySelector('.text');
        inReferences = !!heading && /References|Bibliography/i.test(heading.textContent);
        return;
      }
      if (!inReferences || !row.id) {
        return;
      }
      const textEn = row.querySelector('.text');
      const m = textEn && textEn.textContent.trim().match(/^\[([^\[\]\s]{1,64})\]/);
      if (m) {
        this.refRows.add(row);
        if (!this.refs.has(m[1])) {
          this.refs.set(m[1], row.id);
        }
      }
    });
  }

  // 要素内の文字列を走査し、参照をリンクに置き換える（既存のリンクや強調の中身はそのまま）
  _linkify(root) {
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, {
      acceptNode: node => node.parentElement.closest('a') ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT,
    });
    const nodes = [];
    while (walker.nextNode()) {
      nodes.push(walker.currentNode);
    }
    nodes.forEach(node => this._linkifyTextNode(node));
  }

  _linkifyTextNode(node) {
    const text = node.nodeValue;
    const matches = [...this._findSections(node, text), ...this._findRefs(text)]
      .sort((a, b) => a.start - b.start);
    if (matches.length === 0) {
      return;
    }
    const frag = document.createDocumentFragment();
    let pos = 0;
    for (const m of matches) {
      if (m.start < pos) {
        continue;  // 重なる一致は先のものを優先する
      }
      frag.append(text.slice(pos, m.start));
      const link = document.createElement('a');
      link.href = `#${m.id}`;
      link.className = RfcInPageLinkUi.CSSCLASS_LINK;
      link.dataset.preview = m.kind;
      link.textContent = text.slice(m.start, m.end);
      frag.appendChild(link);
      pos = m.end;
    }
    frag.append(text.slice(pos));
    node.replaceWith(frag);
  }

  // 前後の兄弟ノードも含めた文脈（直前・直後の文字列）
  _contextOf(node, text, start, end) {
    let before = text.slice(0, start);
    for (let n = node.previousSibling; n && before.length < 100; n = n.previousSibling) {
      before = n.textContent + before;
    }
    let after = text.slice(end);
    for (let n = node.nextSibling; n && after.length < 100; n = n.nextSibling) {
      after = after + n.textContent;
    }
    return { before, after };
  }

  _findSections(node, text) {
    const found = [];
    const add = (start, end, number) => {
      const id = this.sections.get(number.replace(/\.$/, ''));
      if (id) {
        found.push({ start, end, id, kind: RfcInPageLinkUi.KIND_SECTION });
      }
    };
    const isOtherDoc = (start, end) => {
      const { before, after } = this._contextOf(node, text, start, end);
      return RfcInPageLinkUi.RE_OTHER_DOC_BEFORE.test(before) || RfcInPageLinkUi.RE_OTHER_DOC_AFTER.test(after);
    };

    for (const m of text.matchAll(RfcInPageLinkUi.RE_EN)) {
      const start = m.index;
      const end = start + m[0].length;
      if (isOtherDoc(start, end)) {
        continue;
      }
      // 先頭の番号は「Section 4.2」全体をリンクにする
      const firstEnd = start + m[0].indexOf(m[2], m[1].length) + m[2].length;
      add(start, firstEnd, m[2]);
      // 複数形のときは「and 4.3」などの後続の番号もそれぞれリンクにする
      if (m[3] && /s$|ices$/.test(m[1])) {
        const numRe = new RegExp(RfcInPageLinkUi.NUM, 'g');
        for (const n of m[3].matchAll(numRe)) {
          const s = firstEnd + n.index;
          add(s, s + n[0].length, n[0]);
        }
      }
    }
    for (const m of text.matchAll(RfcInPageLinkUi.RE_JA)) {
      const start = m.index;
      const end = start + m[0].length;
      if (isOtherDoc(start, end)) {
        continue;
      }
      add(start, end, m[1] || m[2] || m[3]);
    }
    return found;
  }

  _findRefs(text) {
    const found = [];
    for (const m of text.matchAll(RfcInPageLinkUi.RE_REF)) {
      // [RFCxxxx] はRFCのページへのリンクになっているため対象外
      const id = /^RFC\d+$/.test(m[1]) ? null : this.refs.get(m[1]);
      if (id) {
        found.push({ start: m.index, end: m.index + m[0].length, id, kind: RfcInPageLinkUi.KIND_REF });
      }
    }
    return found;
  }
}


// ---------------------------------------------------------------------------
// html/rfcXXXX.html : RFCへのリンクにマウスを乗せたときの概要表示

class RfcLinkPreviewUi {
  // 日本語タイトル・追加情報（千件ごとに分割したもの）のディレクトリ
  static TITLE_SHARD_DIR = 'data-rfc-title';
  static LIST_SHARD_DIR = 'data-rfc-list';
  // マウスを乗せてから表示するまでの時間（通り過ぎただけでは出さない）
  static SHOW_DELAY_MS = 250;
  // マウスが離れてから消すまでの時間（カードへ移動する間に消えないようにする）
  static HIDE_DELAY_MS = 150;
  // 要約は最初の何文までを表示するか
  static SUMMARY_SENTENCES = 2;
  // 節の最初の段落は何文字まで表示するか
  static SECTION_TEXT_MAX = 160;

  constructor(currentRfcNumber) {
    this.currentRfcNumber = String(parseInt(currentRfcNumber));
    // データの場所は index.js と同じディレクトリを基準にする（ドラフト版のページは1階層下にあるため）
    const script = document.querySelector('script[src$="index.js"]');
    this.baseUrl = new URL('.', script ? script.src : window.location.href);
    this.shards = new Map();     // `${dir}/${n}` → Promise<object>
    this.summaries = new Map();  // RFC番号 → Promise<string|null>
    this.activeLink = null;
    this.showTimer = null;
    this.hideTimer = null;
    this.card = null;
  }

  setup() {
    // タッチ操作ではホバーがないため表示しない（タップでそのままリンク先へ移動する）
    if (!window.matchMedia('(hover: hover)').matches) {
      return;
    }
    document.addEventListener('mouseover', evt => this._onEnter(evt.target));
    document.addEventListener('mouseout', evt => this._onLeave(evt.target, evt.relatedTarget));
    document.addEventListener('focusin', evt => this._onEnter(evt.target));
    document.addEventListener('focusout', evt => this._onLeave(evt.target, evt.relatedTarget));
    document.addEventListener('keydown', evt => {
      if (evt.key === 'Escape') {
        this._hide();
      }
    });
    window.addEventListener('scroll', () => this._hide(), { passive: true });
  }

  // リンク先のRFC番号（RFCへのリンクでなければnull）
  _rfcNumberOf(link) {
    if (!link || link.tagName !== 'A' || !link.closest('.container')) {
      return null;
    }
    const href = link.getAttribute('href') || '';
    const m = href.match(/(?:^|\/)rfc(\d+)\.html$/) || href.match(/^https:\/\/datatracker\.ietf\.org\/doc\/html\/rfc(\d+)$/);
    if (!m) {
      return null;
    }
    const number = String(parseInt(m[1]));
    return number === this.currentRfcNumber ? null : number;
  }

  // RfcInPageLinkUi が付けた、節・参考文献へのページ内リンクか
  _isInPageLink(link) {
    return !!(link && link.classList.contains(RfcInPageLinkUi.CSSCLASS_LINK));
  }

  _onEnter(target) {
    if (this.card && this.card.contains(target)) {
      clearTimeout(this.hideTimer);
      return;
    }
    const link = target.closest ? target.closest('a') : null;
    const inPage = this._isInPageLink(link);
    const rfcNumber = inPage ? null : this._rfcNumberOf(link);
    if (!inPage && !rfcNumber) {
      return;
    }
    clearTimeout(this.hideTimer);
    if (link === this.activeLink) {
      return;
    }
    clearTimeout(this.showTimer);
    this.showTimer = setTimeout(() => {
      if (inPage) {
        this._showInPage(link);
      } else {
        this._show(link, rfcNumber);
      }
    }, RfcLinkPreviewUi.SHOW_DELAY_MS);
  }

  _onLeave(target, relatedTarget) {
    const link = target.closest ? target.closest('a') : null;
    const fromCard = this.card && this.card.contains(target);
    if (!fromCard && !this._isInPageLink(link) && !this._rfcNumberOf(link)) {
      return;
    }
    // リンクとカードの間を移動しているときは消さない
    if (relatedTarget && ((link && link.contains(relatedTarget)) || (this.card && this.card.contains(relatedTarget)))) {
      return;
    }
    clearTimeout(this.showTimer);
    this.hideTimer = setTimeout(() => this._hide(), RfcLinkPreviewUi.HIDE_DELAY_MS);
  }

  async _show(link, rfcNumber) {
    this.activeLink = link;
    this._render(link, rfcNumber, null);
    const info = await this._fetchInfo(rfcNumber);
    // 取得中に別のリンクへ移っていたら上書きしない
    if (this.activeLink === link) {
      this._render(link, rfcNumber, info);
    }
  }

  // 節・参考文献へのページ内リンクは、ページ内の見出し・段落・文献の項目から表示する
  _showInPage(link) {
    const target = document.getElementById(link.getAttribute('href').slice(1));
    const row = target ? target.closest('.row') : null;
    if (!row) {
      return;
    }
    this.activeLink = link;
    const card = this._ensureCard();
    card.innerHTML = `
      <div class="rfc-link-preview-title"></div>
      <div class="rfc-link-preview-sub"></div>
      <div class="rfc-link-preview-summary"></div>
    `;
    const domTitle = card.querySelector('.rfc-link-preview-title');
    const domSub = card.querySelector('.rfc-link-preview-sub');
    const domBody = card.querySelector('.rfc-link-preview-summary');
    const [textEn, textJa] = Array.from(row.querySelectorAll('.text'), el => el.textContent.trim());

    if (link.dataset.preview === RfcInPageLinkUi.KIND_SECTION) {
      // 見出し（日本語訳がなければ原文）と、節の最初の段落の訳
      domTitle.textContent = textJa || textEn || '';
      if (textJa && textEn && textJa !== textEn) {
        domSub.textContent = textEn;
      }
      domBody.textContent = this._truncate(this._firstParagraphOf(row), RfcLinkPreviewUi.SECTION_TEXT_MAX);
    } else {
      // 参考文献は著者名・文献名を原文のまま残す規約のため、原文の項目を表示する
      const m = (textEn || '').match(/^(\[[^\]]+\])\s*([\s\S]*)$/);
      domTitle.textContent = m ? m[1] : '';
      domBody.textContent = m ? m[2] : (textEn || '');
    }
    for (const elem of [domTitle, domSub, domBody]) {
      elem.hidden = !elem.textContent;
    }
    card.hidden = false;
    link.setAttribute('aria-describedby', card.id);
    this._place(link, card);
  }

  // 見出しの次から始まる最初の文章の段落（訳文があれば訳文）
  _firstParagraphOf(headingRow) {
    for (let row = headingRow.nextElementSibling; row; row = row.nextElementSibling) {
      if (row.classList.contains('sec-row')) {
        return '';
      }
      const texts = row.querySelectorAll('p.text');
      if (texts.length > 0) {
        return texts[texts.length - 1].textContent.trim() || texts[0].textContent.trim();
      }
    }
    return '';
  }

  _truncate(text, max) {
    const normalized = text.replace(/\s+/g, ' ');
    return normalized.length > max ? normalized.slice(0, max) + '…' : normalized;
  }

  _hide() {
    clearTimeout(this.showTimer);
    clearTimeout(this.hideTimer);
    if (this.activeLink) {
      this.activeLink.removeAttribute('aria-describedby');
    }
    this.activeLink = null;
    if (this.card) {
      this.card.hidden = true;
    }
  }

  _fetchShard(dir, rfcNumber) {
    const key = `${dir}/${Math.floor(parseInt(rfcNumber) / 1000)}`;
    if (!this.shards.has(key)) {
      this.shards.set(key, fetch(new URL(`${key}.json`, this.baseUrl))
        .then(res => res.ok ? res.json() : {})
        .catch(() => ({})));
    }
    return this.shards.get(key);
  }

  _fetchSummary(rfcNumber) {
    // RFC 2220 未満は翻訳の対象外のため、要約もない
    if (parseInt(rfcNumber) < 2220) {
      return Promise.resolve(null);
    }
    if (!this.summaries.has(rfcNumber)) {
      const dir = String(Math.floor(parseInt(rfcNumber) / 1000) * 1000).padStart(4, '0');
      this.summaries.set(rfcNumber, fetch(new URL(`../data/${dir}/rfc${rfcNumber}-summary.json`, this.baseUrl))
        .then(res => res.ok ? res.json() : null)
        .then(obj => (obj && Array.isArray(obj[RfcSummaryJsonElem.SUMMARY])) ? obj[RfcSummaryJsonElem.SUMMARY] : null)
        .catch(() => null));
    }
    return this.summaries.get(rfcNumber);
  }

  async _fetchInfo(rfcNumber) {
    const [titles, list, summary] = await Promise.all([
      this._fetchShard(RfcLinkPreviewUi.TITLE_SHARD_DIR, rfcNumber),
      this._fetchShard(RfcLinkPreviewUi.LIST_SHARD_DIR, rfcNumber),
      this._fetchSummary(rfcNumber),
    ]);
    return {
      // カード見出しにRFC番号を表示するため、タイトル先頭の「RFC XXXX - 」は省く
      title: (titles[rfcNumber] || '').replace(/^RFC\s*\d+\s*-\s*/, ''),
      datum: list[rfcNumber] || {},
      summary: summary ? summary.slice(0, RfcLinkPreviewUi.SUMMARY_SENTENCES).join('') : null,
    };
  }

  _ensureCard() {
    if (!this.card) {
      this.card = document.createElement('div');
      this.card.id = 'rfc_link_preview';
      this.card.className = 'rfc-link-preview';
      this.card.setAttribute('role', 'tooltip');
      this.card.hidden = true;
      document.body.appendChild(this.card);
    }
    return this.card;
  }

  _render(link, rfcNumber, info) {
    const card = this._ensureCard();
    card.innerHTML = `
      <div class="rfc-link-preview-head">
        <strong class="rfc-link-preview-number"></strong>
        <span class="rfc-link-preview-badges"></span>
        <span class="rfc-link-preview-date"></span>
      </div>
      <div class="rfc-link-preview-title"></div>
      <div class="rfc-link-preview-obsoleted"></div>
      <div class="rfc-link-preview-summary"></div>
    `;
    card.querySelector('.rfc-link-preview-number').textContent = `RFC ${rfcNumber}`;
    const domTitle = card.querySelector('.rfc-link-preview-title');
    const domSummary = card.querySelector('.rfc-link-preview-summary');
    const domObsoleted = card.querySelector('.rfc-link-preview-obsoleted');

    if (!info) {
      domSummary.textContent = '読み込み中...';
      domSummary.classList.add('rfc-link-preview-note');
    } else {
      const status = info.datum[RfcIndexJsonElem.CURRENT_STATUS];
      if (status) {
        const badge = document.createElement('span');
        badge.className = `badge badge-pill badge-${RFC_STATUS_BADGE_CLASS[status] || 'light'}`;
        badge.textContent = status;
        card.querySelector('.rfc-link-preview-badges').appendChild(badge);
      }
      const date = formatRfcDate(info.datum[RfcIndexJsonElem.DATE]);
      if (date) {
        card.querySelector('.rfc-link-preview-date').textContent = `${date}発行`;
      }
      const obsBy = info.datum[RfcIndexJsonElem.OBSOLETED_BY];
      if (obsBy && obsBy.length) {
        domObsoleted.textContent = `廃止（後継: ${obsBy.map(n => `RFC ${n}`).join(', ')}）`;
      }
      domTitle.textContent = info.title;
      if (info.summary) {
        domSummary.textContent = info.summary;
      } else if (/^https?:\/\//.test(link.getAttribute('href') || '')) {
        // 本文を翻訳していないRFCは、タイトルだけを表示してリンク先がIETFのサイトであることを添える
        domSummary.textContent = '本文の日本語訳はありません（リンク先はIETFのサイトです）';
        domSummary.classList.add('rfc-link-preview-note');
      }
    }
    for (const elem of [domTitle, domSummary, domObsoleted]) {
      elem.hidden = !elem.textContent;
    }

    card.hidden = false;
    link.setAttribute('aria-describedby', card.id);
    this._place(link, card);
  }

  // リンクの下に表示する（下に収まらないときは上）。画面の左右からはみ出さないようにする
  _place(link, card) {
    const margin = 8;
    const gap = 6;
    // 折り返したリンクでは、マウスに近い最初の行の矩形を基準にする
    const rect = link.getClientRects()[0] || link.getBoundingClientRect();
    const viewW = document.documentElement.clientWidth;
    const viewH = window.innerHeight;
    card.style.left = '0px';
    card.style.top = '0px';
    const w = card.offsetWidth;
    const h = card.offsetHeight;
    let left = Math.min(Math.max(rect.left, margin), viewW - w - margin);
    let top = rect.bottom + gap;
    if (top + h > viewH - margin && rect.top - gap - h >= margin) {
      top = rect.top - gap - h;
    }
    card.style.left = `${Math.max(left, margin) + window.scrollX}px`;
    card.style.top = `${top + window.scrollY}px`;
  }
}


// ---------------------------------------------------------------------------
// html/rfcXXXX.html : 目次と現在の節名の表示

class RfcSectionNavUi {
  // 画面上端からこの距離より上にある最後の見出しを「表示中の節」とする
  static CURRENT_THRESHOLD_PX = 72;

  constructor() {
    this.entries = [];
    this.current = null;
    this.listeners = [];
    this.bar = null;
    this.dialog = null;
  }

  setup() {
    this.entries = this._collectEntries();
    this._setupScrollTracking();
    if (this.entries.length === 0) {
      return;
    }
    this._createBar();
    this._createDialog();
    this._update();
  }

  // 表示中の節が変わったときに呼ぶ関数を登録する（登録時にも現在の値で1回呼ぶ）
  onChange(listener) {
    this.listeners.push(listener);
    listener(this.current);
  }

  // 見出し（章節の見出しと、冒頭の定型見出し）の一覧
  _collectEntries() {
    return Array.from(document.querySelectorAll('.sec-row, .row.front-heading')).map(row => {
      const texts = row.querySelectorAll('.text');
      const heading = row.classList.contains('sec-row') ? row.querySelector('.text[id]') : null;
      const en = texts[0] ? texts[0].textContent.trim() : '';
      const ja = texts[1] ? texts[1].textContent.trim() : '';
      const m = row.className.match(/\bsec-level-(\d)\b/);
      return {
        row: row,
        heading: heading,
        anchorId: heading ? heading.id : row.id,
        level: m ? parseInt(m[1]) : 1,
        en: en,
        ja: ja,
      };
    }).filter(entry => entry.anchorId);
  }

  _setupScrollTracking() {
    let scheduled = false;
    const schedule = () => {
      if (!scheduled) {
        scheduled = true;
        requestAnimationFrame(() => { scheduled = false; this._update(); });
      }
    };
    window.addEventListener('scroll', schedule, { passive: true });
    window.addEventListener('resize', schedule);
  }

  // 表示中の節を二分探索で求め、変化していれば通知する
  _update() {
    let lo = 0, hi = this.entries.length - 1, current = null;
    while (lo <= hi) {
      const mid = (lo + hi) >> 1;
      if (this.entries[mid].row.getBoundingClientRect().top <= RfcSectionNavUi.CURRENT_THRESHOLD_PX) {
        current = this.entries[mid];
        lo = mid + 1;
      } else {
        hi = mid - 1;
      }
    }
    if (this.bar) {
      this._updateBar(current);
    }
    if (current !== this.current) {
      this.current = current;
      this.listeners.forEach(listener => listener(current));
    }
  }

  // 画面上部に固定表示する「目次ボタン＋現在の節名」
  _createBar() {
    const bar = document.createElement('div');
    bar.classList.add('rfc-section-bar');
    bar.innerHTML = `
      <button type="button" class="rfc-section-bar-toc" aria-haspopup="dialog" title="目次を開く">&#9776; 目次</button>
      <a class="rfc-section-bar-current" href="#"></a>
    `;
    bar.querySelector('.rfc-section-bar-toc').addEventListener('click', () => this._openDialog());
    document.body.appendChild(bar);
    this.bar = bar;
    this.barCurrent = bar.querySelector('.rfc-section-bar-current');
  }

  _updateBar(current) {
    // ページ冒頭（タイトルや要約が見えている間）は表示しない
    const container = document.querySelector('.container');
    const firstRow = this.entries[0].row;
    const visible = firstRow.getBoundingClientRect().top < window.innerHeight * 0.5 && window.scrollY > 0;
    this.bar.classList.toggle('rfc-section-bar-show', visible);
    if (container) {
      const rect = container.getBoundingClientRect();
      this.bar.style.left = `${Math.max(rect.left + 15, 8)}px`;
      this.bar.style.width = `${rect.width - 30}px`;
    }
    if (current !== this.barEntry) {
      this.barEntry = current;
      if (current) {
        this._setEntryTitle(this.barCurrent, current);
      } else {
        this.barCurrent.textContent = '';
        this.barCurrent.removeAttribute('lang');
      }
      this.barCurrent.title = current ? current.en : '';
      this.barCurrent.href = current ? `#${current.anchorId}` : '#';
    }
  }

  _setEntryTitle(link, entry) {
    const showEnglish = this.readingMode === 'en' || !entry.ja;
    link.textContent = showEnglish ? entry.en : entry.ja;
    link.lang = showEnglish ? 'en' : 'ja';
  }

  setReadingMode(mode) {
    this.readingMode = mode;
    this.entries.forEach(entry => {
      if (entry.tocItem) {
        this._setEntryTitle(entry.tocItem, entry);
      }
    });
    if (this.bar) {
      this.barEntry = undefined;
      this._update();
    }
  }

  // 目次（左側から引き出すダイアログ）
  _createDialog() {
    const dialog = document.createElement('dialog');
    dialog.classList.add('rfc-toc-dialog');
    dialog.setAttribute('aria-label', '目次');
    dialog.innerHTML = `
      <div class="rfc-toc-head">
        <strong>目次</strong>
        <button type="button" class="rfc-toc-close" title="閉じる" aria-label="閉じる">&times;</button>
      </div>
      <input type="search" class="form-control form-control-sm rfc-toc-filter" placeholder="見出しを絞り込む（日本語・英語）" aria-label="見出しを絞り込む">
      <nav class="rfc-toc-list"></nav>
    `;
    const list = dialog.querySelector('.rfc-toc-list');
    this.entries.forEach(entry => {
      const a = document.createElement('a');
      a.href = `#${entry.anchorId}`;
      a.classList.add('rfc-toc-item', `rfc-toc-level-${entry.level}`);
      this._setEntryTitle(a, entry);
      a.title = entry.en;
      a.dataset.search = `${entry.ja} ${entry.en}`.normalize('NFKC').toLowerCase();
      entry.tocItem = a;
      list.appendChild(a);
    });
    // 項目を選んだら閉じて移動する（移動はリンクの既定の動作に任せる）
    list.addEventListener('click', (evt) => {
      if (evt.target.closest('.rfc-toc-item')) {
        dialog.close();
      }
    });
    const filter = dialog.querySelector('.rfc-toc-filter');
    filter.addEventListener('input', () => {
      const words = filter.value.normalize('NFKC').toLowerCase().split(/\s+/).filter(x => x);
      this.entries.forEach(entry => {
        const show = words.every(word => entry.tocItem.dataset.search.includes(word));
        entry.tocItem.classList.toggle('hidden', !show);
      });
    });
    // 絞り込み中にEnterで先頭の項目へ移動する。
    // Escは検索欄の「入力の消去」に使われてダイアログに届かないため、明示的に閉じる
    filter.addEventListener('keydown', (evt) => {
      if (evt.key === 'Escape') {
        evt.preventDefault();
        dialog.close();
      } else if (evt.key === 'Enter') {
        const first = list.querySelector('.rfc-toc-item:not(.hidden)');
        if (first) {
          evt.preventDefault();
          dialog.close();
          location.hash = first.getAttribute('href');
        }
      }
    });
    dialog.querySelector('.rfc-toc-close').addEventListener('click', () => dialog.close());
    // 背景（ダイアログの外側）をクリックしたら閉じる
    dialog.addEventListener('click', (evt) => {
      if (evt.target === dialog) {
        dialog.close();
      }
    });
    document.body.appendChild(dialog);
    this.dialog = dialog;
    this.filter = filter;
  }

  _openDialog() {
    // 前回の絞り込みを解除し、現在の節を強調する
    this.filter.value = '';
    this.entries.forEach(entry => {
      entry.tocItem.classList.remove('hidden');
      entry.tocItem.classList.toggle('rfc-toc-current', entry === this.current);
      entry.tocItem.toggleAttribute('aria-current', entry === this.current);
    });
    this.dialog.showModal();
    this.filter.focus();
    const target = this.current ? this.current.tocItem : null;
    if (target && !target.classList.contains('hidden')) {
      target.scrollIntoView({ block: 'center' });
    }
  }
}

// ---------------------------------------------------------------------------
// html/rfcXXXX.html : RFCの変遷グラフ

class RfcHistoryGraphUi {
  // 全RFCの日本語タイトルを格納したファイル名（概要パネルの初回表示時に取得する）
  static FETCH_TITLE_FILENAME = 'data-rfc-title.json';
  // 描画する最大ノード数（念のための上限。現在RFCから関係の近い順に採用する）
  static MAX_NODES = 250;
  // ノードの大きさ・間隔
  static NODE_W = 96;
  static NODE_H = 34;
  static MIN_H_GAP = 12;
  static V_GAP = 72;
  static MARGIN = 48;
  // グラフ全体の横幅の下限・上限
  static MIN_GRAPH_W = 720;
  static MAX_GRAPH_W = 12000;
  // 横軸の年の目盛りの間隔の候補（細かい順）と、ラベルが重ならないための最小間隔
  static YEAR_STEPS = [1, 5, 10, 20, 50];
  static YEAR_LABEL_MIN_PX = 60;
  // 横の距離が縦の距離のこの倍率を超えたら、矢印を上下ではなく左右の辺につなぐ
  static SIDE_ATTACH_RATIO = 1.5;
  // ズームの範囲
  static SCALE_MIN = 0.2;
  static SCALE_MAX = 2.5;

  static SVG_NS = 'http://www.w3.org/2000/svg';

  constructor(rfcNumber, data) {
    this.rfcNumber = String(rfcNumber);
    this.data = data;
    this.dialog = null;
    this.panGroup = null;
    this.view = { tx: 0, ty: 0, scale: 1 };
    this.layoutResult = null;
    // 概要パネル用の取得済みデータ（同じRFCを何度も取得しないように保持する）
    this.titles = null;
    this.summaries = new Map();
    this.detailRfcNumber = null;
  }

  // 指定したRFCの発行年月（"2018-08" 形式。不明なときは undefined）
  _getDate(rfcNumber) {
    return (this.data[rfcNumber] || {})[RfcIndexJsonElem.DATE];
  }

  setup() {
    const datum = this.data[this.rfcNumber];
    if (!datum) {
      return;
    }
    // 廃止・更新の関係を1つも持たないRFCではボタンを表示しない
    const relationKeys = [
      RfcIndexJsonElem.OBSOLETES, RfcIndexJsonElem.OBSOLETED_BY,
      RfcIndexJsonElem.UPDATES, RfcIndexJsonElem.UPDATED_BY,
    ];
    const hasRelation = relationKeys.some(key => (datum[key] || []).length > 0);
    if (!hasRelation) {
      return;
    }
    this._addShowGraphButton();
  }

  // WorkingGroupの右隣に、変遷グラフを表示するボタンを追加する
  _addShowGraphButton() {
    const domRfcWg = document.getElementById('rfc_wg');
    if (!domRfcWg) {
      return;
    }
    const button = document.createElement('button');
    button.type = 'button';
    button.classList.add('btn', 'btn-light', 'btn-sm', 'rfc-history-open');
    button.title = 'このRFCがどのように改訂されてきたかをグラフで表示します';
    button.textContent = '改訂の流れを見る';
    button.addEventListener('click', () => this._openDialog());
    domRfcWg.insertAdjacentElement('afterend', button);
  }

  _openDialog() {
    // ページ表示時は千件分のデータしか取得していないため、系譜を辿る前に全RFC分を取得する
    if (!this.hasFullData) {
      if (this.loadingFullData) {
        return;
      }
      this.loadingFullData = true;
      fetch(RfcUi.FETCH_FILENAME)
        .then(res => res.json())
        .then(data => {
          this.data = data;
          this.hasFullData = true;
          this._openDialog();
        })
        .catch(err => console.warn('data-rfc-list:', err))
        .finally(() => { this.loadingFullData = false; });
      return;
    }
    if (!this.dialog) {
      this._createDialog();
    }
    this.dialog.showModal();
    this._hideDetail();
    this._resetView();
  }

  _createDialog() {
    const dialog = document.createElement('dialog');
    dialog.classList.add('rfc-history-dialog');

    // タイトルバー（凡例と閉じるボタン）
    const titlebar = document.createElement('div');
    titlebar.classList.add('rfc-history-titlebar');
    titlebar.innerHTML = `
      <strong>RFC ${this.rfcNumber} の改訂の流れ</strong>
      <span class="rfc-history-legend">
        <svg width="30" height="10" viewBox="0 0 30 10"><line x1="0" y1="5" x2="26" y2="5" stroke="#d9534f" stroke-width="1.5"></line><path d="M 30 5 L 22 1 L 22 9 z" fill="#d9534f"></path></svg>廃止
        <svg width="30" height="10" viewBox="0 0 30 10"><line x1="0" y1="5" x2="26" y2="5" stroke="#4a89dc" stroke-width="1.5" stroke-dasharray="4 3"></line><path d="M 30 5 L 22 1 L 22 9 z" fill="#4a89dc"></path></svg>更新
        <span class="rfc-history-legend-note">（ドラッグで移動・ホイールで拡大縮小）</span>
      </span>
      <button type="button" class="rfc-history-close" title="閉じる">&times;</button>
    `;
    dialog.appendChild(titlebar);

    // グラフ描画領域
    const canvas = document.createElement('div');
    canvas.classList.add('rfc-history-canvas');
    dialog.appendChild(canvas);

    // グラフの計算と描画
    const { nodes, edges, truncated } = this._buildGraph();
    this.layoutResult = this._computeLayout(nodes, edges);
    canvas.appendChild(this._renderSvg(this.layoutResult, edges));

    // ノードをクリックしたときに表示する概要パネル。
    // パネル内の操作でグラフが移動・拡大縮小しないように、イベントの伝播を止める
    this.detailPanel = document.createElement('div');
    this.detailPanel.classList.add('rfc-history-detail', 'hidden');
    this.detailPanel.addEventListener('pointerdown', (evt) => {
      this.suppressClick = false;  // 直前のドラッグ操作でパネル内のクリックを無視しない
      evt.stopPropagation();
    });
    this.detailPanel.addEventListener('wheel', (evt) => evt.stopPropagation());
    canvas.appendChild(this.detailPanel);

    if (truncated) {
      const note = document.createElement('div');
      note.classList.add('rfc-history-truncated');
      note.innerText = '※ 関係するRFCが多いため、現在のRFCと関係の近いものだけ表示しています。';
      dialog.appendChild(note);
    }

    // 閉じる操作（×ボタン、背景クリック。Escは<dialog>標準機能）
    titlebar.querySelector('.rfc-history-close').addEventListener('click', () => dialog.close());
    dialog.addEventListener('click', (evt) => {
      if (evt.target === dialog) {
        // ドラッグ操作の終了直後は閉じない
        if (this.suppressClick) {
          this.suppressClick = false;
          return;
        }
        dialog.close();
      }
    });

    this._setupPanZoom(canvas);

    document.body.appendChild(dialog);
    this.dialog = dialog;
    this.canvas = canvas;
  }

  // 現在のRFCの系譜だけをBFSで集める。
  // 過去方向（このRFCが廃止・更新してきたRFC）と未来方向（このRFCを廃止・更新したRFC）を
  // それぞれ辿り、直接の系譜に関係しないRFCは表示しない
  _buildGraph() {
    const pastKeys = [RfcIndexJsonElem.OBSOLETES, RfcIndexJsonElem.UPDATES];
    const futureKeys = [RfcIndexJsonElem.OBSOLETED_BY, RfcIndexJsonElem.UPDATED_BY];
    const visited = new Set([this.rfcNumber]);
    let truncated = false;
    for (const relationKeys of [pastKeys, futureKeys]) {
      const queue = [this.rfcNumber];
      while (queue.length > 0) {
        const node = queue.shift();
        const datum = this.data[node] || {};
        for (const key of relationKeys) {
          for (const neighbor of (datum[key] || [])) {
            if (visited.has(neighbor)) {
              continue;
            }
            if (visited.size >= RfcHistoryGraphUi.MAX_NODES) {
              truncated = true;
              continue;
            }
            visited.add(neighbor);
            queue.push(neighbor);
          }
        }
      }
    }

    // 辺の構築（古いRFC → 新しいRFCの向き。両方向に記録されている関係は重複排除する）
    const edgeMap = new Map();
    const addEdge = (src, dst, type) => {
      if (!visited.has(src) || !visited.has(dst)) {
        return;
      }
      edgeMap.set(`${src}>${dst}:${type}`, { src: src, dst: dst, type: type });
    };
    for (const node of visited) {
      const datum = this.data[node] || {};
      for (const m of (datum[RfcIndexJsonElem.OBSOLETES] || [])) addEdge(m, node, 'obs');
      for (const m of (datum[RfcIndexJsonElem.OBSOLETED_BY] || [])) addEdge(node, m, 'obs');
      for (const m of (datum[RfcIndexJsonElem.UPDATES] || [])) addEdge(m, node, 'upd');
      for (const m of (datum[RfcIndexJsonElem.UPDATED_BY] || [])) addEdge(node, m, 'upd');
    }
    return {
      nodes: Array.from(visited),
      edges: Array.from(edgeMap.values()),
      truncated: truncated,
    };
  }

  // 階層レイアウトの計算。RFC番号の昇順（=時系列）に処理し、
  // 先行RFC（このRFCが廃止・更新した相手）の最大階層+1を自身の階層とする
  _computeLayout(nodes, edges) {
    const sortedNodes = nodes.slice().sort((a, b) => parseInt(a) - parseInt(b));
    const preds = new Map();
    for (const edge of edges) {
      if (!preds.has(edge.dst)) {
        preds.set(edge.dst, []);
      }
      preds.get(edge.dst).push(edge.src);
    }

    const layerOf = new Map();
    for (const node of sortedNodes) {
      let layer = 0;
      for (const pred of (preds.get(node) || [])) {
        if (layerOf.has(pred)) {
          layer = Math.max(layer, layerOf.get(pred) + 1);
        }
      }
      layerOf.set(node, layer);
    }

    // 階層ごとのノード一覧（初期順序はRFC番号順）
    const layers = [];
    for (const node of sortedNodes) {
      const layer = layerOf.get(node);
      while (layers.length <= layer) {
        layers.push([]);
      }
      layers[layer].push(node);
    }

    // X座標は発行年月に比例させ、Y座標は系譜の段とする
    const { NODE_W, NODE_H, MIN_H_GAP, V_GAP, MARGIN } = RfcHistoryGraphUi;
    const positions = new Map();
    const monthsOf = this._getMonthsResolver(sortedNodes);

    // 発行年月の範囲から、1ヶ月あたりの幅を決める
    const allMonths = sortedNodes.map(monthsOf);
    const minMonth = Math.min(...allMonths);
    const maxMonth = Math.max(...allMonths);
    const pxPerMonth = this._getPxPerMonth(layers, monthsOf, maxMonth - minMonth);
    const pitch = NODE_W + MIN_H_GAP;
    const rawX = (node) => (monthsOf(node) - minMonth) * pxPerMonth;

    layers.forEach((layerNodes, layerIndex) => {
      layerNodes.sort((a, b) => rawX(a) - rawX(b) || parseInt(a) - parseInt(b));
      let prevRight = -Infinity;
      for (let i = 0; i < layerNodes.length; ) {
        // 発行年月が同じRFCは重ねられないため、その年月の位置を中心に左右へ振り分ける
        let j = i;
        while (j + 1 < layerNodes.length && rawX(layerNodes[j + 1]) === rawX(layerNodes[i])) {
          j++;
        }
        const count = j - i + 1;
        let x = rawX(layerNodes[i]) - (count - 1) * pitch / 2;
        for (let k = i; k <= j; k++) {
          // 同じ段の左隣のノードと重ならないように右へ押し出す
          x = Math.max(x, prevRight);
          positions.set(layerNodes[k], { x: x, y: layerIndex * (NODE_H + V_GAP) });
          prevRight = x + pitch;
          x += pitch;
        }
        i = j + 1;
      }
    });

    // 全体を正の座標へ平行移動
    let minX = Infinity;
    positions.forEach(pos => { minX = Math.min(minX, pos.x); });
    const shiftX = MARGIN - minX;
    positions.forEach(pos => { pos.x += shiftX; pos.y += MARGIN; });

    let maxX = 0, maxY = 0;
    positions.forEach(pos => {
      maxX = Math.max(maxX, pos.x + NODE_W);
      maxY = Math.max(maxY, pos.y + NODE_H);
    });

    // 横軸の年の目盛り
    const yearTicks = this._getYearTicks(minMonth, maxMonth, pxPerMonth, shiftX);
    return {
      positions: positions,
      yearTicks: yearTicks,
      yearPx: pxPerMonth * 12,  // 1年あたりの幅（目盛りの間隔をズームに応じて決めるのに使う）
      width: Math.max(maxX, ...yearTicks.map(tick => tick.x)) + MARGIN,
      height: maxY + MARGIN,
    };
  }

  // RFC番号から発行年月（1970年1月からの月数）を求める関数を返す。
  // 発行年月が不明なRFCは、RFC番号が最も近いRFCの発行年月で代用する
  _getMonthsResolver(sortedNodes) {
    const known = [];
    for (const node of sortedNodes) {
      const date = this._getDate(node);
      const m = date && date.match(/^(\d+)-(\d+)$/);
      if (m) {
        known.push({ node: parseInt(node), months: parseInt(m[1]) * 12 + (parseInt(m[2]) - 1) });
      }
    }
    return (node) => {
      const date = this._getDate(node);
      const m = date && date.match(/^(\d+)-(\d+)$/);
      if (m) {
        return parseInt(m[1]) * 12 + (parseInt(m[2]) - 1);
      }
      if (known.length === 0) {
        return 0;
      }
      // RFC番号が近いものほど発行時期も近いため、最も番号が近いRFCで代用する
      const target = parseInt(node);
      let nearest = known[0];
      for (const candidate of known) {
        if (Math.abs(candidate.node - target) < Math.abs(nearest.node - target)) {
          nearest = candidate;
        }
      }
      return nearest.months;
    };
  }

  // 1ヶ月あたりの幅を求める。
  // 同じ段のノードが押し出されずに実際の発行年月の位置に置ける幅を採用することで、
  // 年の目盛りとノードの位置がずれないようにする
  _getPxPerMonth(layers, monthsOf, totalMonths) {
    const { NODE_W, MIN_H_GAP, MIN_GRAPH_W, MAX_GRAPH_W } = RfcHistoryGraphUi;
    if (totalMonths <= 0) {
      return 0;
    }
    const pitch = NODE_W + MIN_H_GAP;
    let pxPerMonth = 0;
    let maxLayerSize = 0;
    for (const layerNodes of layers) {
      maxLayerSize = Math.max(maxLayerSize, layerNodes.length);
      // 発行年月が同じRFCはどれだけ広げても重なるため、異なる発行年月だけを対象にする
      const months = Array.from(new Set(layerNodes.map(monthsOf))).sort((a, b) => a - b);
      for (let i = 0; i < months.length; i++) {
        for (let j = i + 1; j < months.length; j++) {
          // i番目からj番目までを重ねずに並べるのに必要な幅から、1ヶ月あたりの幅を求める
          pxPerMonth = Math.max(pxPerMonth, (j - i) * pitch / (months[j] - months[i]));
        }
      }
    }
    // 広がりすぎ・狭すぎを防ぐため、全体幅で上下限を設ける
    const width = Math.min(
      Math.max(pxPerMonth * totalMonths, MIN_GRAPH_W, maxLayerSize * pitch),
      MAX_GRAPH_W);
    return width / totalMonths;
  }

  // 横軸に引く年の目盛りを求める。
  // 全ての年ぶん作っておき、実際に何年間隔で表示するかは、
  // ズーム倍率に応じて描画時（_applyView）に決める
  _getYearTicks(minMonth, maxMonth, pxPerMonth, shiftX) {
    if (pxPerMonth <= 0) {
      return [];
    }
    const minYear = Math.floor(minMonth / 12);
    const maxYear = Math.floor(maxMonth / 12);
    const ticks = [];
    for (let year = minYear; year <= maxYear; year++) {
      ticks.push({ year: year, x: (year * 12 - minMonth) * pxPerMonth + shiftX });
    }
    return ticks;
  }

  // 現在のズーム倍率で、目盛りを何年間隔で表示するかを決める。
  // 拡大するほど間隔を狭め（10年→5年→1年）、ラベル同士が重ならない範囲で細かくする
  _getYearStep(scale) {
    const yearPx = this.layoutResult.yearPx * scale;
    for (const step of RfcHistoryGraphUi.YEAR_STEPS) {
      if (step * yearPx >= RfcHistoryGraphUi.YEAR_LABEL_MIN_PX) {
        return step;
      }
    }
    return RfcHistoryGraphUi.YEAR_STEPS[RfcHistoryGraphUi.YEAR_STEPS.length - 1];
  }

  // 2つのノードを結ぶ曲線を求める。
  // 横に大きく離れているときは、真上から入るより見やすいように左右の辺どうしを結ぶ
  _getEdgePath(src, dst, offset) {
    const { NODE_W, NODE_H, SIDE_ATTACH_RATIO } = RfcHistoryGraphUi;
    const srcMidX = src.x + NODE_W / 2;
    const srcMidY = src.y + NODE_H / 2;
    const dstMidX = dst.x + NODE_W / 2;
    const dstMidY = dst.y + NODE_H / 2;
    const dx = dstMidX - srcMidX;
    const dy = dstMidY - srcMidY;

    if (Math.abs(dx) > Math.abs(dy) * SIDE_ATTACH_RATIO) {
      // 横長の接続：出る辺と入る辺を左右に取り、制御点も横に伸ばす
      const toRight = (dx > 0);
      const x1 = src.x + (toRight ? NODE_W : 0);
      const y1 = srcMidY + offset;
      const x2 = dst.x + (toRight ? 0 : NODE_W);
      const y2 = dstMidY + offset;
      const bend = Math.max(30, Math.min(90, Math.abs(x2 - x1) / 2));
      const dir = toRight ? 1 : -1;
      return `M ${x1} ${y1} C ${x1 + dir * bend} ${y1}, ${x2 - dir * bend} ${y2}, ${x2} ${y2}`;
    }
    // 縦長の接続：下辺から出て上辺へ入る
    const x1 = srcMidX + offset;
    const y1 = src.y + NODE_H;
    const x2 = dstMidX + offset;
    const y2 = dst.y;
    const bend = Math.max(20, Math.min(40, Math.abs(y2 - y1) / 2));
    return `M ${x1} ${y1} C ${x1} ${y1 + bend}, ${x2} ${y2 - bend}, ${x2} ${y2}`;
  }

  _svgElem(tag, attrs) {
    const elem = document.createElementNS(RfcHistoryGraphUi.SVG_NS, tag);
    for (const [key, value] of Object.entries(attrs || {})) {
      elem.setAttribute(key, value);
    }
    return elem;
  }

  _renderSvg(layout, edges) {
    const { NODE_W, NODE_H } = RfcHistoryGraphUi;
    const svg = this._svgElem('svg', { 'class': 'rfc-history-svg' });

    // 矢印マーカーの定義
    const defs = this._svgElem('defs');
    for (const [id, color] of [['rfc-history-arrow-obs', '#d9534f'], ['rfc-history-arrow-upd', '#4a89dc']]) {
      const marker = this._svgElem('marker', {
        id: id, viewBox: '0 0 10 10', refX: 9, refY: 5,
        markerWidth: 7, markerHeight: 7, orient: 'auto-start-reverse',
      });
      marker.appendChild(this._svgElem('path', { d: 'M 0 0 L 10 5 L 0 10 z', fill: color }));
      defs.appendChild(marker);
    }
    svg.appendChild(defs);

    // パン・ズーム用のグループ
    const panGroup = this._svgElem('g');
    svg.appendChild(panGroup);

    // 横軸（発行年月）の区切り線を、辺やノードより後ろに描画する。
    // 全ての年ぶん用意しておき、何年間隔で見せるかはズームに応じて切り替える
    this.yearTickElems = layout.yearTicks.map(tick => {
      const line = this._svgElem('line', {
        'class': 'rfc-history-year-line',
        x1: tick.x, y1: 0, x2: tick.x, y2: layout.height,
      });
      panGroup.appendChild(line);
      return { tick: tick, line: line };
    });

    // 辺の描画（矢印は 古いRFC → 新しいRFC を指す）
    this.edgeElems = [];
    for (const edge of edges) {
      const src = layout.positions.get(edge.src);
      const dst = layout.positions.get(edge.dst);
      if (!src || !dst) {
        continue;
      }
      // 廃止と更新の両方の関係がある場合に重ならないよう少しずらす
      const offset = (edge.type === 'obs') ? -3 : 3;
      // 現在のRFCに直接つながる辺は強調して表示する
      const isCurrentEdge = (edge.src === this.rfcNumber || edge.dst === this.rfcNumber);
      const path = this._svgElem('path', {
        d: this._getEdgePath(src, dst, offset),
        'class': `rfc-history-edge rfc-history-edge-${edge.type}`
          + (isCurrentEdge ? ' rfc-history-edge-current' : ''),
        'marker-end': `url(#rfc-history-arrow-${edge.type})`,
      });
      panGroup.appendChild(path);
      this.edgeElems.push({ src: edge.src, dst: edge.dst, elem: path });
    }

    // ノードの描画
    const statusColorMapper = {
      'Informational': '#f0ad4e',
      'Experimental': '#f0ad4e',
      'Best Common Practice': '#d9534f',
      'Best Current Practice': '#d9534f',
      'Proposed Standard': '#17a2b8',
      'Draft Standard': '#17a2b8',
      'Internet Standard': '#28a745',
      'Historic': '#868e96',
    };
    // 現在のRFCと直接つながっているRFCの集合（それ以外のノードは半透明で表示する）
    const currentDatum = this.data[this.rfcNumber] || {};
    const directNeighbors = new Set();
    for (const key of [RfcIndexJsonElem.OBSOLETES, RfcIndexJsonElem.OBSOLETED_BY,
                       RfcIndexJsonElem.UPDATES, RfcIndexJsonElem.UPDATED_BY]) {
      for (const neighbor of (currentDatum[key] || [])) {
        directNeighbors.add(neighbor);
      }
    }
    this.nodeElems = new Map();
    layout.positions.forEach((pos, node) => {
      const datum = this.data[node] || {};
      const status = datum[RfcIndexJsonElem.CURRENT_STATUS] || 'Unknown';
      const isCurrent = (node === this.rfcNumber);
      const isDimmed = (!isCurrent && !directNeighbors.has(node));

      const link = this._svgElem('a', { href: this._getRfcHref(node) });
      link.setAttribute('class', 'rfc-history-node'
        + (isCurrent ? ' rfc-history-node-current' : '')
        + (isDimmed ? ' rfc-history-node-dimmed' : ''));
      link.dataset.rfcNumber = node;

      const title = this._svgElem('title');
      title.textContent = `RFC ${node}（${status}）の概要を表示`;
      link.appendChild(title);

      // クリック時はページ遷移せず、概要パネルを表示する。
      // ただし、Ctrl/Cmdキーなどを押した別タブで開く操作は既定の動作に任せる
      link.addEventListener('click', (evt) => {
        if (evt.ctrlKey || evt.metaKey || evt.shiftKey || evt.altKey) {
          return;
        }
        evt.preventDefault();
        this._showDetail(node);
      });

      link.appendChild(this._svgElem('rect', {
        x: pos.x, y: pos.y, width: NODE_W, height: NODE_H, rx: 6,
        stroke: statusColorMapper[status] || '#888888',
      }));
      // 縦方向の中央寄せにdominant-baselineを使うと、Chrome/Safariでは
      // ホバー時の下線が文字の上に描かれてしまうため、dyでずらす
      const text = this._svgElem('text', {
        x: pos.x + NODE_W / 2, y: pos.y + NODE_H / 2,
        'text-anchor': 'middle', dy: '0.35em',
      });
      text.textContent = `RFC ${node}`;
      link.appendChild(text);
      panGroup.appendChild(link);
      this.nodeElems.set(node, link);
    });

    // 年のラベルは、縦に移動しても見えるように上端へ固定する
    const yearAxis = this._svgElem('g', { 'class': 'rfc-history-year-axis' });
    yearAxis.appendChild(this._svgElem('rect', {
      'class': 'rfc-history-year-axis-bg', x: 0, y: 0, width: '100%', height: 22,
    }));
    for (const entry of this.yearTickElems) {
      const label = this._svgElem('text', {
        'class': 'rfc-history-year-label', y: 15, 'text-anchor': 'middle',
      });
      label.textContent = `${entry.tick.year}年`;
      yearAxis.appendChild(label);
      entry.label = label;
    }
    svg.appendChild(yearAxis);

    this.panGroup = panGroup;
    return svg;
  }

  _applyView() {
    const { tx, ty, scale } = this.view;
    this.panGroup.setAttribute('transform', `translate(${tx}, ${ty}) scale(${scale})`);

    // 年の目盛りを、ズーム倍率に応じた間隔だけ表示する。
    // ラベルは対応する区切り線の真上に来るように配置し直す
    const viewportW = this.canvas.clientWidth;
    const step = this._getYearStep(scale);
    for (const { tick, line, label } of this.yearTickElems) {
      const isShown = (tick.year % step === 0);
      line.style.display = isShown ? '' : 'none';
      const x = tick.x * scale + tx;
      label.setAttribute('x', x);
      // 表示しない年と、画面外にはみ出したラベルは隠す
      label.style.display = (isShown && x >= 16 && x <= viewportW - 16) ? '' : 'none';
    }
  }

  // 現在のRFCが画面中央に来るように表示位置を初期化する。
  // 全体を収めることよりも読みやすさを優先し、等倍で表示する
  // （画面に入りきらない部分は、地図のようにドラッグで移動して見る）
  _resetView() {
    const { NODE_W, NODE_H } = RfcHistoryGraphUi;
    const current = this.layoutResult.positions.get(this.rfcNumber);
    this.view.scale = 1;
    this.view.tx = this._getInitialOffset(
      this.canvas.clientWidth / 2 - (current.x + NODE_W / 2),
      this.canvas.clientWidth, this.layoutResult.width);
    this.view.ty = this._getInitialOffset(
      this.canvas.clientHeight / 2 - (current.y + NODE_H / 2),
      this.canvas.clientHeight, this.layoutResult.height);
    this._applyView();
  }

  // 中央寄せの位置を、グラフの外側に無駄な余白ができない範囲に収める。
  // 現在のRFCが端にあるときは、中央に置く代わりにグラフ全体を寄せて表示する
  _getInitialOffset(centeredOffset, viewportSize, contentSize) {
    if (contentSize <= viewportSize) {
      // 全体が画面に収まるなら、グラフ全体を中央に置く
      return (viewportSize - contentSize) / 2;
    }
    return Math.min(0, Math.max(viewportSize - contentSize, centeredOffset));
  }

  // ドラッグによる移動と、マウスホイールによる拡大縮小
  _setupPanZoom(canvas) {
    let dragging = null;
    this.suppressClick = false;
    canvas.addEventListener('pointerdown', (evt) => {
      this.suppressClick = false;
      dragging = { x: evt.clientX, y: evt.clientY, moved: false };
    });
    window.addEventListener('pointermove', (evt) => {
      if (!dragging) {
        return;
      }
      const dx = evt.clientX - dragging.x;
      const dy = evt.clientY - dragging.y;
      // わずかな移動はクリック操作とみなし、ドラッグを開始しない
      if (!dragging.moved && Math.abs(dx) + Math.abs(dy) < 3) {
        return;
      }
      dragging.moved = true;
      canvas.classList.add('rfc-history-grabbing');
      this.view.tx += dx;
      this.view.ty += dy;
      dragging.x = evt.clientX;
      dragging.y = evt.clientY;
      this._applyView();
    });
    const endDrag = () => {
      if (dragging && dragging.moved) {
        this.suppressClick = true;
      }
      dragging = null;
      canvas.classList.remove('rfc-history-grabbing');
    };
    window.addEventListener('pointerup', endDrag);
    window.addEventListener('pointercancel', endDrag);
    // ドラッグ直後のclickイベントでリンク遷移・ダイアログクローズしないようにする
    this.dialogClickHandler = (evt) => {
      if (this.suppressClick) {
        this.suppressClick = false;
        evt.preventDefault();
        evt.stopPropagation();
      }
    };
    canvas.addEventListener('click', this.dialogClickHandler, true);

    canvas.addEventListener('wheel', (evt) => {
      evt.preventDefault();
      const factor = (evt.deltaY < 0) ? 1.15 : 1 / 1.15;
      const newScale = Math.min(RfcHistoryGraphUi.SCALE_MAX,
        Math.max(RfcHistoryGraphUi.SCALE_MIN, this.view.scale * factor));
      const rect = canvas.getBoundingClientRect();
      const cx = evt.clientX - rect.left;
      const cy = evt.clientY - rect.top;
      // カーソル位置を中心に拡大縮小する
      this.view.tx = cx - (cx - this.view.tx) * (newScale / this.view.scale);
      this.view.ty = cy - (cy - this.view.ty) * (newScale / this.view.scale);
      this.view.scale = newScale;
      this._applyView();
    }, { passive: false });
  }

  // RFCページのリンク先。RFC2220未満は自サイト内に存在しないためIETFのサイトへ
  _getRfcHref(rfcNumber) {
    if (parseInt(rfcNumber) < 2220) {
      return `https://datatracker.ietf.org/doc/html/rfc${rfcNumber}`;
    }
    return `./rfc${rfcNumber}.html`;
  }

  // 要約JSONの場所（data/8000/rfc8446-summary.json のように1000件ごとのディレクトリに入っている）
  _getSummaryUrl(rfcNumber) {
    const dir = String(Math.floor(parseInt(rfcNumber) / 1000) * 1000).padStart(4, '0');
    return `../data/${dir}/rfc${rfcNumber}-summary.json`;
  }

  // JSONの取得（存在しない場合や通信エラーの場合はnullを返す）
  async _fetchJson(url) {
    try {
      const response = await fetch(url);
      if (!response.ok) {
        return null;
      }
      return await response.json();
    } catch (e) {
      return null;
    }
  }

  // 全RFCの日本語タイトル（初回のみ取得する）
  async _fetchTitles() {
    if (this.titles === null) {
      this.titles = await this._fetchJson(RfcHistoryGraphUi.FETCH_TITLE_FILENAME) || {};
    }
    return this.titles;
  }

  // 指定したRFCの要約（一度取得したものは再利用する）
  async _fetchSummary(rfcNumber) {
    if (!this.summaries.has(rfcNumber)) {
      const obj = await this._fetchJson(this._getSummaryUrl(rfcNumber));
      const summary = (obj && Array.isArray(obj[RfcSummaryJsonElem.SUMMARY]))
        ? obj[RfcSummaryJsonElem.SUMMARY].join('') : null;
      this.summaries.set(rfcNumber, summary);
    }
    return this.summaries.get(rfcNumber);
  }

  // 選択中のRFCと、そこにつながる線を強調する。
  // 線には流れるアニメーションを付け、どのRFCを見ているかが一目で分かるようにする。
  // 表示中のRFCにつながる線は、別のRFCを選んでもアニメーションが止まるだけで、
  // 強調表示（不透明）は保たれる（rfc-history-edge-current による）
  _setSelected(rfcNumber) {
    this.selectedRfcNumber = rfcNumber;
    // 選択中のRFCにつながる線を強調し、その線の両端のRFCも一緒に強調する
    const highlighted = new Set([rfcNumber]);
    for (const edge of this.edgeElems) {
      const isSelectedEdge = (edge.src === rfcNumber || edge.dst === rfcNumber);
      edge.elem.classList.toggle('rfc-history-edge-selected', isSelectedEdge);
      if (isSelectedEdge) {
        highlighted.add(edge.src);
        highlighted.add(edge.dst);
      }
    }
    this.nodeElems.forEach((elem, node) => {
      elem.classList.toggle('rfc-history-node-highlighted', highlighted.has(node));
    });
  }

  // ノードクリック時に、そのRFCの概要パネルを表示する
  async _showDetail(rfcNumber) {
    this.detailRfcNumber = rfcNumber;
    this._setSelected(rfcNumber);
    this._renderDetail(rfcNumber, null, null, true);

    const [titles, summary] = await Promise.all([
      this._fetchTitles(),
      this._fetchSummary(rfcNumber),
    ]);
    // 取得中に別のノードがクリックされていた場合は、表示を上書きしない
    if (this.detailRfcNumber !== rfcNumber) {
      return;
    }
    // RFC番号はパネルの見出しに別途表示しているため、タイトル先頭の「RFC XXXX - 」は省く
    const title = (titles[rfcNumber] || '').replace(/^RFC\s*\d+\s*-\s*/, '');
    this._renderDetail(rfcNumber, title, summary, false);
  }

  _hideDetail() {
    this.detailRfcNumber = null;
    this.detailPanel.classList.add('hidden');
    // 選択を解除したときは、表示中のRFCを選んだ状態に戻す
    this._setSelected(this.rfcNumber);
  }

  _renderDetail(rfcNumber, title, summary, isLoading) {
    const datum = this.data[rfcNumber] || {};
    const status = datum[RfcIndexJsonElem.CURRENT_STATUS];
    const wg = datum[RfcIndexJsonElem.WG];
    const isCurrent = (rfcNumber === this.rfcNumber);

    const panel = this.detailPanel;
    panel.innerHTML = `
      <div class="rfc-history-detail-head">
        <strong class="rfc-history-detail-number"></strong>
        <span class="rfc-history-detail-badges"></span>
        <span class="rfc-history-detail-date"></span>
        <button type="button" class="rfc-history-detail-close" title="閉じる">&times;</button>
      </div>
      <div class="rfc-history-detail-title"></div>
      <div class="rfc-history-detail-summary"></div>
      <div class="rfc-history-detail-actions"></div>
    `;
    panel.querySelector('.rfc-history-detail-number').textContent = `RFC ${rfcNumber}`;

    // ステータスとWorkingGroupのバッジ
    const badges = panel.querySelector('.rfc-history-detail-badges');
    if (status) {
      const badge = document.createElement('span');
      badge.className = `badge badge-pill badge-${RFC_STATUS_BADGE_CLASS[status] || 'light'}`;
      badge.textContent = status;
      badges.appendChild(badge);
    }
    if (wg) {
      const badge = document.createElement('span');
      badge.className = 'badge badge-primary';
      badge.textContent = wg;
      badges.appendChild(badge);
    }

    // 発行年月
    const date = formatRfcDate(this._getDate(rfcNumber));
    if (date) {
      panel.querySelector('.rfc-history-detail-date').textContent = `${date}発行`;
    }

    // タイトルと要約（未取得・未作成のときは代替の文言を表示する）
    const domTitle = panel.querySelector('.rfc-history-detail-title');
    const domSummary = panel.querySelector('.rfc-history-detail-summary');
    if (isLoading) {
      domSummary.textContent = '読み込み中...';
      domSummary.classList.add('rfc-history-detail-note');
    } else {
      domTitle.textContent = title || '';
      if (summary) {
        domSummary.textContent = summary;
      } else {
        domSummary.textContent = 'このRFCの要約はまだありません。';
        domSummary.classList.add('rfc-history-detail-note');
      }
    }

    // RFCページへ移動するボタン
    const actions = panel.querySelector('.rfc-history-detail-actions');
    if (isCurrent) {
      const note = document.createElement('span');
      note.classList.add('rfc-history-detail-note');
      note.textContent = '現在表示しているRFCです。';
      actions.appendChild(note);
    } else {
      const button = document.createElement('a');
      button.className = 'btn btn-primary btn-sm';
      button.href = this._getRfcHref(rfcNumber);
      button.textContent = (parseInt(rfcNumber) < 2220)
        ? `RFC ${rfcNumber} をIETFのサイトで開く` : `RFC ${rfcNumber} のページを開く`;
      actions.appendChild(button);
    }

    panel.querySelector('.rfc-history-detail-close')
      .addEventListener('click', () => this._hideDetail());
    panel.classList.remove('hidden');
  }
}


// ---------------------------------------------------------------------------
// html/index.html

document.addEventListener('DOMContentLoaded', function () {
  const rfcList = new RfcListUi();
  rfcList.setup();
});


class RfcListUi {
  setup() {
    const data = document.querySelector('#rfcSearchData');
    this.domSearch = document.querySelector('#searchRfc');
    if (!data || !this.domSearch) {
      return;
    }
    this.domList = document.querySelector('#RFCs');
    this.domStatus = document.querySelector('#filterStatus');
    this.domHideObsoleted = document.querySelector('#filterHideObsoleted');
    this.domCount = document.querySelector('#searchCount');
    this.domEmpty = document.querySelector('#searchEmpty');
    this.pagers = Array.from(document.querySelectorAll('.rfc-pagination'), nav => {
      const prev = nav.querySelector('[data-step="-1"]');
      const next = nav.querySelector('[data-step="1"]');
      const first = nav.querySelector('[data-page="first"]');
      const last = nav.querySelector('[data-page="last"]');
      const input = nav.querySelector('.rfc-page-number');
      first.addEventListener('click', () => this._goToPage(0));
      prev.addEventListener('click', () => this._goToPage(this.page - 1));
      next.addEventListener('click', () => this._goToPage(this.page + 1));
      last.addEventListener('click', () => this._goToPage(this.pageCount - 1));
      input.addEventListener('focus', () => input.select());
      input.addEventListener('blur', () => { input.value = this.page + 1; });
      input.addEventListener('keydown', evt => {
        if (evt.isComposing || evt.keyCode === 229) return;
        if (evt.key === 'Escape') input.blur();
        if (evt.key !== 'Enter') return;
        evt.preventDefault();
        const value = this._normalize(input.value).trim();
        if (/^\d+$/.test(value)) this._goToPage(Number(value) - 1);
        else input.select();
      });
      return { nav, first, prev, input, next, last, count: nav.querySelector('.rfc-page-count') };
    });
    this.pageSize = Number(this.domList.dataset.pageSize);
    this.items = JSON.parse(data.textContent).map(([number, href, titleEn, titleJa, status, successors, date]) =>
      ({ number, href, titleEn, titleJa, status, successors, date }));
    this.itemsByNumber = new Map(this.items.map(item => [item.number, item]));
    // 生成時に表示した先頭ページの要素を、初回の表示にそのまま使う。
    this.renderedIds = Array.from(this.domList.children, row => row.id).join(' ');
    this.renderedQuery = '';
    this.domSearch.addEventListener('input', () => {
      if (!this.updatePending) {
        this.updatePending = true;
        requestAnimationFrame(() => {
          this.updatePending = false;
          this._update();
        });
      }
    });
    this.domStatus?.addEventListener('change', () => this._update());
    this.domHideObsoleted?.addEventListener('change', () => this._update());

    // IMEの変換を確定するEnterでは開かない。
    this.domSearch.addEventListener('keydown', evt => {
      if (evt.key === 'Enter' && !evt.isComposing && evt.keyCode !== 229) {
        evt.preventDefault();
        this._openFirst();
      }
    });
    document.querySelector('#searchForm').addEventListener('submit', evt => {
      evt.preventDefault();
      this._openFirst();
    });
    window.addEventListener('pageshow', () => this._restoreSearch());
    this._restoreSearch();
  }

  _restoreSearch() {
    const params = new URLSearchParams(location.search);
    this.domSearch.value = params.get('q') || '';
    if (this.domStatus) {
      this.domStatus.value = params.get('status') || '';
      if (this.domStatus.selectedIndex < 0) this.domStatus.value = '';
    }
    if (this.domHideObsoleted) {
      this.domHideObsoleted.checked = params.get('obsolete') !== '1';
    }
    const page = params.get('page');
    this._update(/^\d+$/.test(page) ? Number(page) : 1);
  }

  _saveSearch() {
    const url = new URL(location.href);
    const params = url.searchParams;
    const values = {
      q: this.domSearch.value.trim(),
      status: this.domStatus?.value,
      obsolete: this.domHideObsoleted?.checked === false ? '1' : '',
      page: this.page ? String(this.page + 1) : '',
    };
    for (const [key, value] of Object.entries(values)) {
      if (value) params.set(key, value);
      else params.delete(key);
    }
    // 入力のたびに履歴を増やさず、本文から戻るときの検索状態を残す。
    if (url.href !== location.href) {
      history.replaceState(history.state, '', url);
    }
  }

  _normalize(text) {
    return text.normalize('NFKC').toLowerCase();
  }

  _requestedRfcNumber(query) {
    const match = query.match(/^(?:rfc\s*)?(\d+)$/);
    return match ? match[1].replace(/^0+(?=\d)/, '') : null;
  }

  _openFirst() {
    this._update();
    const target = this.results[0];
    if (target) {
      window.location.href = target.href;
    }
  }

  _update(requestedPage = 1) {
    const input = this.domSearch.value.trim();
    const query = this._normalize(input);
    const status = this.domStatus?.value || '';
    const hideObsoleted = this.domHideObsoleted?.checked;
    const searchKey = JSON.stringify([input, status, hideObsoleted]);
    if (this.searchKey === searchKey) {
      return;
    }
    this.searchKey = searchKey;

    const number = this._requestedRfcNumber(query);
    this.query = query;
    this.numberPrefix = number;
    const matcher = this._makeMatcher(query, number);
    this.results = this.items.filter(item =>
      (!status || item.status === status)
      && (!hideObsoleted || !item.successors.length || item.number === number)
      && matcher(item));

    // 番号の前方一致が複数ある場合も、完全一致を先頭にする。
    if (number) {
      const exactIndex = this.results.findIndex(item => item.number === number);
      if (exactIndex > 0) {
        const [exact] = this.results.splice(exactIndex, 1);
        this.results.unshift(exact);
      }
    }
    this.pageCount = Math.ceil(this.results.length / this.pageSize);
    this._goToPage(requestedPage - 1, false);
  }

  _stripPunctuation(word) {
    return word.replace(/[-()/:,]/g, '');
  }

  _makeMatcher(query, number) {
    this.searchWords = [];
    if (number) {
      return item => item.number.startsWith(number);
    }
    if (query.length <= 1 && !/[^\x00-\x7f]/.test(query)) {
      return () => true;
    }
    const words = query.split(/\s+/).map(word => [word, this._stripPunctuation(word)]);
    this.searchWords = words;
    return item => {
      // 一覧表示や番号検索では、英語タイトルの単語分割は不要。
      item.keywords ??= this._normalize(item.titleEn).split(/\s+/)
        .filter(word => word && word !== 'rfc' && word !== '-')
        .map(word => this._stripPunctuation(word));
      return words.every(([word, keyword]) =>
        (keyword && item.keywords.some(candidate => candidate.startsWith(keyword)))
        || (item.normalizedJa ??= this._normalize(item.titleJa)).includes(word));
    };
  }

  _goToPage(index, focusResult = true) {
    this.page = Math.max(0, Math.min(this.pageCount - 1, index));
    this._render();
    if (focusResult) this.domList.firstElementChild?.focus();
  }

  _render() {
    const start = this.page * this.pageSize;
    const pageItems = this.results.slice(start, start + this.pageSize);
    const ids = pageItems.map(item => 'RFC' + item.number).join(' ');
    if (ids !== this.renderedIds || this.query !== this.renderedQuery) {
      const rows = document.createDocumentFragment();
      for (const item of pageItems) {
        this._appendRow(rows, item);
      }
      this.domList.replaceChildren(rows);
      this.renderedIds = ids;
      this.renderedQuery = this.query;
    }

    const count = this.results.length;
    this.domEmpty.hidden = count !== 0;
    if (this.domCount) {
      const total = this.items.length.toLocaleString();
      this.domCount.textContent = count === this.items.length
        ? `全${total}件` : `${count.toLocaleString()}件 / 全${total}件`;
    }
    for (const pager of this.pagers) {
      pager.nav.hidden = this.pageCount <= 1;
      pager.first.disabled = pager.prev.disabled = this.page === 0;
      pager.last.disabled = pager.next.disabled = this.page + 1 >= this.pageCount;
      pager.input.value = this.page + 1;
      pager.count.textContent = `/ ${this.pageCount}`;
    }
    this._saveSearch();
  }

  // 表示するページだけ、検索と同じ条件で原文中の一致範囲を求める。
  _matchRanges(title, lang) {
    const text = this._normalize(title);
    if (this.numberPrefix) {
      const prefix = lang === 'en' && text.match(/^rfc\s*/);
      if (!prefix) return [];
      const start = prefix[0].length;
      return [[start, start + this.numberPrefix.length]];
    }
    if (!this.searchWords.length) return [];
    const ranges = [];
    if (lang === 'ja') {
      for (const [word] of this.searchWords) {
        for (let i = text.indexOf(word); i !== -1; i = text.indexOf(word, i + 1)) {
          ranges.push([i, i + word.length]);
        }
      }
    } else {
      for (const token of text.matchAll(/\S+/g)) {
        if (token[0] === 'rfc') continue;
        const candidate = this._stripPunctuation(token[0]);
        for (const [, keyword] of this.searchWords) {
          if (!keyword || !candidate.startsWith(keyword)) continue;
          // HTTP/2 などの区切り記号を含め、前後の括弧は除く。
          const positions = Array.from(token[0].matchAll(/[^-()/:,]/g), m => m.index);
          ranges.push([token.index + positions[0], token.index + positions[keyword.length - 1] + 1]);
        }
      }
    }
    return ranges.sort((a, b) => a[0] - b[0]);
  }

  _appendTitle(span, title) {
    let offset = 0;
    for (const [start, end] of this._matchRanges(title, span.lang)) {
      if (end <= offset) continue;
      if (start > offset) span.append(title.slice(offset, start));
      const mark = document.createElement('mark');
      mark.textContent = title.slice(Math.max(start, offset), end);
      span.append(mark);
      offset = end;
    }
    span.append(title.slice(offset));
  }

  _appendRow(rows, item) {
    const link = document.createElement('a');
    link.id = 'RFC' + item.number;
    link.href = item.href;
    link.className = 'list-group-item list-group-item-action';
    if (item.status) {
      link.dataset.st = item.status;
    }
    const titles = document.createElement('span');
    titles.className = 'rfc-list-titles';
    for (const [lang, title] of [['en', item.titleEn], ['ja', item.titleJa]]) {
      if (title) {
        const span = document.createElement('span');
        span.className = 'rfc-title-' + lang;
        span.lang = lang;
        this._appendTitle(span, title);
        titles.appendChild(span);
      }
    }
    link.appendChild(titles);
    const published = formatRfcDate(item.date);
    if (published) {
      const time = document.createElement('time');
      time.className = 'rfc-published';
      time.dateTime = item.date;
      time.title = '発行年月';
      time.textContent = published;
      link.appendChild(time);
    }
    rows.appendChild(link);
    if (!item.successors.length) {
      return;
    }
    link.classList.add('obs');
    const successors = document.createElement('div');
    successors.className = 'rfc-successors';
    const label = document.createElement('span');
    label.className = 'mr-2';
    label.textContent = '後継RFC';
    successors.appendChild(label);
    for (const number of item.successors) {
      const successor = document.createElement('a');
      successor.className = 'd-inline-block mr-2';
      successor.href = this.itemsByNumber.get(String(number))?.href
        || `https://datatracker.ietf.org/doc/html/rfc${number}`;
      successor.textContent = `RFC ${number}`;
      successors.appendChild(successor);
    }
    rows.appendChild(successors);
  }
}
