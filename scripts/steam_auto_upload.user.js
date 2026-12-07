// ==UserScript==
// @name         Steam 动态展柜免 F12 一键上传助手
// @namespace    https://steamcommunity.com/
// @version      1.0.0
// @description  在 Steam 艺术作品上传页添加悬浮一键按钮，自动注入长图/创意工坊/截图参数、填空白标题、勾选原创并提交，彻底告别 F12 控制台！
// @match        https://steamcommunity.com/sharedfiles/edititem/767/3*
// @grant        none
// ==/UserScript==

(function () {
  'use strict';
  if (document.getElementById('steam-showcase-auto-panel')) return;

  const panel = document.createElement('div');
  panel.id = 'steam-showcase-auto-panel';
  panel.style.cssText = [
    'position:fixed', 'top:80px', 'right:20px', 'z-index:99999',
    'background:#16202d', 'border:1px solid #66c0f4', 'border-radius:8px',
    'padding:14px 16px', 'width:260px', 'color:#c7d5e0',
    'font-family:"Microsoft YaHei",sans-serif', 'font-size:13px',
    'box-shadow:0 8px 28px rgba(0,0,0,0.65)'
  ].join(';');

  panel.innerHTML = `
    <div style="font-weight:700;color:#66c0f4;font-size:14px;margin-bottom:8px;">⚡ Steam 展柜一键上传</div>
    <div style="font-size:12px;color:#8f98a0;margin-bottom:10px;">
      选好 GIF 后点下方按钮，自动填空白标题 + 勾选原创 + 注入参数 + 提交：
    </div>
    <label style="display:flex;align-items:center;gap:6px;margin-bottom:10px;cursor:pointer;font-size:12px;">
      <input type="checkbox" id="ss-blank-title" checked> 自动隐藏作品标题（空白名）
    </label>
    <div style="display:flex;flex-direction:column;gap:8px;">
      <button data-mode="artwork" style="padding:8px;border:none;border-radius:4px;background:#2b6cb0;color:#fff;font-weight:700;cursor:pointer;">
        🎨 艺术作品 / 精选长图 一键提交
      </button>
      <button data-mode="workshop" style="padding:8px;border:none;border-radius:4px;background:#2f855a;color:#fff;font-weight:700;cursor:pointer;">
        🧩 创意工坊 5 格展柜 一键提交
      </button>
      <button data-mode="screenshot" style="padding:8px;border:none;border-radius:4px;background:#6b46c1;color:#fff;font-weight:700;cursor:pointer;">
        🖼️ 屏幕截图长图 一键提交
      </button>
    </div>
    <div id="ss-msg" style="margin-top:8px;font-size:12px;color:#9be564;"></div>
  `;
  document.body.appendChild(panel);

  function runUpload(mode) {
    const fileInput = document.querySelector('input[type="file"]');
    const msg = document.getElementById('ss-msg');
    if (!fileInput || !fileInput.files || fileInput.files.length === 0) {
      msg.style.color = '#ff8e7a';
      msg.textContent = '请先在页面上选择要上传的 GIF 文件！';
      return;
    }

    const useBlank = document.getElementById('ss-blank-title').checked;
    const titleEl = document.getElementById('title') || document.querySelector('[name="title"]');
    if (useBlank && titleEl) {
      window.v_trim = function (s) { return s; };
      titleEl.value = ' \n' + '\t'.repeat(126);
    } else if (titleEl && !titleEl.value.trim()) {
      titleEl.value = '\u{E0021}';
    }

    const $J = window.$J || window.jQuery;
    if (mode === 'workshop') {
      if ($J) {
        $J('[name=consumer_app_id]').val(480);
        $J('[name=file_type]').val(0);
        $J('[name=visibility]').val(0);
      }
    } else {
      if ($J) {
        $J('#image_width').val(1000).attr('id', '');
        $J('#image_height').val(1).attr('id', '');
        if (mode === 'screenshot') $J('[name=file_type]').val(5);
      } else {
        const w = document.getElementsByName('image_width')[0];
        const h = document.getElementsByName('image_height')[0];
        if (w) w.value = 1000;
        if (h) h.value = 1;
      }
    }

    const agree = document.getElementById('agree_terms') || document.querySelector('input[name="agree_terms"]');
    if (agree) agree.checked = true;

    msg.style.color = '#9be564';
    msg.textContent = '参数已注入，正在提交上传...';

    const submitBtn = document.querySelector('#SubmitItemForm .btn_green_white_innerfade, button[type="submit"], a[href*="SubmitCollection"]');
    if (typeof window.SubmitItem === 'function') {
      window.SubmitItem();
    } else if (submitBtn) {
      submitBtn.click();
    } else {
      const form = document.getElementById('SubmitItemForm') || document.querySelector('form');
      if (form) form.submit();
    }
  }

  panel.querySelectorAll('button[data-mode]').forEach((btn) => {
    btn.addEventListener('click', () => runUpload(btn.getAttribute('data-mode')));
  });
})();
