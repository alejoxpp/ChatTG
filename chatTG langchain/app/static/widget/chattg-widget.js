/*! chattg-widget.js — Widget embebible ChatTG · Tránsito de Girón.
   Shadow DOM, autocontenido, sin dependencias externas ni CDNs.
   Uso: <script src=".../chattg-widget.js" data-api-url="..." data-tenant-id="giron"
   data-bottom-offset="92px" data-right-offset="24px" data-show-diagnostics="false" defer></script>
*/
(function () {
  'use strict';

  // ── Lee la configuración del <script> que aloja este módulo ──
  var scriptEl = document.currentScript;
  var cfg = {
    apiUrl: (scriptEl && scriptEl.getAttribute('data-api-url')) || '/api/v1/chat/messages',
    tenantId: (scriptEl && scriptEl.getAttribute('data-tenant-id')) || 'giron',
    bottomOffset: (scriptEl && scriptEl.getAttribute('data-bottom-offset')) || '92px',
    rightOffset: (scriptEl && scriptEl.getAttribute('data-right-offset')) || '24px',
    showDiagnostics: (scriptEl && scriptEl.getAttribute('data-show-diagnostics')) === 'true'
  };

  var STATUS_LABELS = {
    ok: 'VERIFICADO',
    needs_clarification: 'ACLARACIÓN',
    blocked: 'BLOQUEADO',
    fallback: 'SIN EVIDENCIA',
    error: 'ERROR'
  };

  var QUICK_PROMPTS = [
    '¿Qué puedes hacer?',
    'Requisitos y costo de traspaso',
    'Renovar licencia de conducción',
    'Traslado de cuenta'
  ];

  var MAX_MESSAGE = 1000;
  var STORAGE_SESSION_KEY = 'chattg_widget_session_id';
  var STORAGE_MESSAGES_KEY = 'chattg_widget_messages';

  // ── Utilidades ──
  function escapeHtml(str) {
    return String(str == null ? '' : str)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#039;');
  }

  function formatInline(escaped) {
    return escaped
      .replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
      .replace(/(https?:\/\/[^\s<]+)/g, '<a href="$1" target="_blank" rel="noopener noreferrer">$1</a>');
  }

  function renderFormattedText(rawText) {
    var lines = (rawText || '').split(/\r?\n/);
    var html = [];
    var listType = null;

    function closeList() {
      if (listType) {
        html.push('</' + listType + '>');
        listType = null;
      }
    }

    for (var i = 0; i < lines.length; i++) {
      var trimmed = lines[i].trim();
      if (!trimmed) {
        closeList();
        continue;
      }
      var numMatch = trimmed.match(/^\d+\.\s+(.*)$/);
      var bulletMatch = trimmed.match(/^[-*•]\s+(.*)$/);

      if (numMatch) {
        if (listType !== 'ol') {
          closeList();
          html.push('<ol>');
          listType = 'ol';
        }
        html.push('<li>' + formatInline(escapeHtml(numMatch[1])) + '</li>');
      } else if (bulletMatch) {
        if (listType !== 'ul') {
          closeList();
          html.push('<ul>');
          listType = 'ul';
        }
        html.push('<li>' + formatInline(escapeHtml(bulletMatch[1])) + '</li>');
      } else {
        closeList();
        html.push('<p>' + formatInline(escapeHtml(trimmed)) + '</p>');
      }
    }
    closeList();
    return html.join('');
  }

  function generateUUID() {
    if (typeof crypto !== 'undefined' && crypto.randomUUID) {
      return crypto.randomUUID();
    }
    return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, function (c) {
      var r = (Math.random() * 16) | 0;
      return (c === 'x' ? r : (r & 0x3 | 0x8)).toString(16);
    });
  }

  function statusBadgeClass(status) {
    switch (status) {
      case 'ok': return 'ok';
      case 'needs_clarification': return 'needs_clarification';
      case 'blocked': return 'blocked';
      case 'fallback': return 'fallback';
      default: return 'error';
    }
  }

  // ── Shadow DOM y estilos ──
  var host = document.createElement('div');
  host.id = 'chattg-widget-host';
  document.body.appendChild(host);

  var shadow = host.attachShadow({ mode: 'closed' });

  var style = document.createElement('style');
  style.textContent = '\
    :host { --chattg-bottom: ' + cfg.bottomOffset + '; --chattg-right: ' + cfg.rightOffset + '; }\
    * { box-sizing: border-box; }\
    #chattg-root {\
      font-family: system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", sans-serif;\
      color: #0F172A;\
      line-height: 1.5;\
    }\
    /* Lanzador flotante */\
    #chattg-launcher {\
      position: fixed;\
      bottom: var(--chattg-bottom);\
      right: var(--chattg-right);\
      z-index: 99999;\
      width: 56px;\
      height: 56px;\
      border-radius: 50%;\n\
      background: #0B3D91;\
      color: #FFFFFF;\
      border: none;\
      box-shadow: 0 8px 24px rgba(11, 61, 145, 0.35);\n\
      cursor: pointer;\
      display: flex;\
      align-items: center;\
      justify-content: center;\
      transition: transform 0.2s ease, background 0.2s ease;\
    }\
    #chattg-launcher:hover { transform: translateY(-2px); background: #0A367F; }\
    #chattg-launcher:active { transform: scale(0.96); }\
    #chattg-launcher svg { width: 24px; height: 24px; fill: #FFFFFF; }\
    #chattg-launcher.open svg { display: none; }\
    #chattg-launcher.close-icon { font-weight: 700; font-size: 24px; line-height: 1; }\
    #chattg-launcher.open .close-icon { display: block; }\
    #chattg-launcher:not(.open) .close-icon { display: none; }\
    #chattg-tooltip {\
      position: fixed;\
      bottom: calc(var(--chattg-bottom) + 70px);\
      right: var(--chattg-right);\n\
      z-index: 99998;\
      background: #0F172A;\
      color: #FFFFFF;\
      font-size: 12px;\
      padding: 6px 10px;\n\
      border-radius: 6px;\n\
      box-shadow: 0 4px 12px rgba(0,0,0,0.25);\n\
      white-space: nowrap;\n\
      opacity: 0;\n\
      pointer-events: none;\n\
      transition: opacity 0.2s ease, transform 0.2s ease;\n\
      transform: translateY(6px);\n\
    }\n\
    #chattg-tooltip.visible { opacity: 1; transform: translateY(0); }\n\
    /* Modal */\n\
    #chattg-backdrop {\n\
      display: none;\n\
      position: fixed;\n\
      inset: 0;\n\
      z-index: 100000;\n\
      background: rgba(15, 23, 42, 0.45);\n\
      backdrop-filter: blur(2px);\n\
    }\n\
    #chattg-modal {\n\
      display: none;\n\
      position: fixed;\n\
      z-index: 100001;\n\
      right: var(--chattg-right);\n\
      bottom: 12px;\n\
      width: 400px;\n\
      height: min(640px, calc(100vh - 120px));\n\
      max-height: calc(100vh - 24px);\n\
      background: #F8FAFC;\n\
      border: 1px solid #E2E8F0;\n\
      border-radius: 16px 16px 0 0;\n\
      box-shadow: 0 -20px 40px -10px rgba(0,0,0,0.25);\n\
      display: flex;\n\
      flex-direction: column;\n\
      overflow: hidden;\n\
      animation: chattgSlideUp 0.35s cubic-bezier(0.16,1,0.3,1) both;\n\
    }\n\
    @keyframes chattgSlideUp {\n\
      from { transform: translateY(100%); opacity: 0; }\n\
      to { transform: translateY(0); opacity: 1; }\n\
    }\n\
    /* Mobile fullscreen */\n\
    @media (max-width: 640px) {\n\
      #chattg-modal {\n\
        right: 0; left: 0; bottom: 0; top: 0;\n\
        width: 100%; height: 100dvh;\n\
        max-height: none;\n\
        border-radius: 0;\n\
        border: none;\n\
      }\n\
    }\n\
    /* Header modal */\n\
    #chattg-header {\n\
      display: flex;\n\
      align-items: center;\n\
      gap: 10px;\n\
      padding: 14px 18px;\n\
      border-bottom: 1px solid #E2E8F0;\n\
      background: #FFFFFF;\n\
      flex-shrink: 0;\n\
    }\n\
    #chattg-avatar {\n\
      width: 34px; height: 34px;\n\
      border-radius: 10px;\n\
      background: #0B3D91;\n\
      color: #FFFFFF;\n\
      display: flex; align-items: center; justify-content: center;\n\
      flex-shrink: 0;\n\
    }\n\
    #chattg-avatar svg { width: 18px; height: 18px; fill: #FFFFFF; }\n\
    #chattg-title-group { flex: 1; min-width: 0; }\n\
    #chattg-title {\n\
      font-weight: 700; font-size: 15px; color: #0F172A;\n\
      white-space: nowrap; overflow: hidden; text-overflow: ellipsis;\n\
    }\n\
    #chattg-subtitle {\n\
      font-size: 11px; color: #64748B;\n\
      white-space: nowrap; overflow: hidden; text-overflow: ellipsis;\n\
    }\n\
    #chattg-status-dot {\n\
      width: 8px; height: 8px;\n\
      border-radius: 50%;\n\
      background: #22C55E;\n\
      box-shadow: 0 0 6px #22C55E;\n\
      flex-shrink: 0;\n\
    }\n\
    #chattg-header-actions {\n\
      display: flex; gap: 6px; flex-shrink: 0;\n\
    }\n\
    .icon-btn {\n\
      width: 32px; height: 32px;\n\
      border-radius: 8px;\n\
      border: 1px solid #E2E8F0;\n\
      background: #FFFFFF;\n\
      color: #475569;\n\
      cursor: pointer;\n\
      display: flex; align-items: center; justify-content: center;\n\
      font-size: 16px;\n\
      transition: background 0.15s, border-color 0.15s;\n\
    }\n\
    .icon-btn:hover { background: #F1F5F9; border-color: #CBD5E1; }\n\
    .icon-btn svg { width: 16px; height: 16px; fill: currentColor; }\n\
    /* Contenido */\n\
    #chattg-content {\n\
      flex: 1;\n\
      overflow-y: auto;\n\
      display: flex;\n\
      flex-direction: column;\n\
      gap: 12px;\n\
      padding: 18px;\n\
      background: #F8FAFC;\n\
    }\n\
    /* Estado inicial */\n\
    #chattg-welcome {\n\
      display: flex; flex-direction: column; gap: 14px;\n\
      text-align: center;\n\
    }\n\
    #chattg-welcome p {\n\
      font-size: 14px; color: #334155; margin: 0;\n\
    }\n\
    #chattg-quick-prompts {\n\
      display: grid;\n\
      grid-template-columns: 1fr 1fr;\n\
      gap: 8px;\n\
    }\n\
    .quick-prompt {\n\
      background: #FFFFFF;\n\
      border: 1px solid #E2E8F0;\n\
      border-radius: 10px;\n\
      padding: 10px 12px;\n\
      font-size: 13px; color: #0F172A;\n\
      text-align: left;\n\
      cursor: pointer;\n\
      transition: border-color 0.15s, background 0.15s;\n\
    }\n\
    .quick-prompt:hover { border-color: #0B3D91; background: #F0F7FF; }\n\
    /* Mensajes */\n\
    .msg-row { display: flex; flex-direction: column; gap: 6px; animation: chattgFadeIn 0.25s ease both; }\n\
    @keyframes chattgFadeIn { from { opacity: 0; transform: translateY(6px); } to { opacity: 1; transform: translateY(0); } }\n\
    .msg-row.user { align-items: flex-end; }\n\
    .msg-row.bot { align-items: flex-start; }\n\
    .sender-label { font-size: 10px; font-weight: 700; color: #94A3B8; text-transform: uppercase; letter-spacing: 0.05em; padding: 0 4px; }\n\
    .msg {\n\
      max-width: 82%;\n\
      padding: 10px 14px;\n\
      border-radius: 14px;\n\
      font-size: 14px;\n\
      word-wrap: break-word;\n\
    }\n\
    .msg.user {\n\
      background: #0B3D91;\n\
      color: #FFFFFF;\n\
      border-bottom-right-radius: 4px;\n\
      white-space: pre-wrap;\n\
    }\n\
    .msg.bot {\n\
      background: #FFFFFF;\n\
      border: 1px solid #E2E8F0;\n\
      border-bottom-left-radius: 4px;\n\
      color: #1E293B;\n\
      white-space: pre-wrap;\n\
    }\n\
    .msg-body { margin: 0; }\n\
    .msg-body p { margin: 0 0 8px 0; }\n\
    .msg-body p:last-child { margin-bottom: 0; }\n\
    .msg-body ul, .msg-body ol { margin: 6px 0 10px 0; padding-left: 20px; }\n\
    .msg-body li { margin-bottom: 4px; }\n\
    .msg-body strong { font-weight: 700; }\n\
    .msg-body a { color: #0B3D91; text-decoration: underline; }\n\
    /* Typing */\n\
    .typing {\n\
      display: inline-flex; align-items: center; gap: 8px;\n\
      color: #64748B; font-size: 13px;\n\
    }\n\
    .dots { display: inline-flex; gap: 4px; }\n\
    .dots span {\n\
      width: 6px; height: 6px;\n\
      border-radius: 50%;\n\
      background: #0B3D91;\n\
      animation: chattgBounce 1.2s infinite ease-in-out;\n\
    }\n\
    .dots span:nth-child(2) { animation-delay: 0.2s; }\n\
    .dots span:nth-child(3) { animation-delay: 0.4s; }\n\
    @keyframes chattgBounce {\n\
      0%, 80%, 100% { transform: scale(0.6); opacity: 0.4; }\n\
      40% { transform: scale(1); opacity: 1; }\n\
    }\n\
    /* Meta (estado, latencia, fuentes, copiar) */\n\
    .meta {\n\
      margin-top: 8px;\n\
      display: flex; flex-wrap: wrap; gap: 7px; align-items: center;\n\
    }\n\
    .badge {\n\
      font-weight: 700; font-size: 10px;\n\
      text-transform: uppercase; letter-spacing: 0.05em;\n\
      padding: 2px 8px; border-radius: 6px;\n\
    }\n\
    .badge.ok { background: #E0F2FE; color: #0369A1; }\n\
    .badge.needs_clarification { background: #FFFBEB; color: #B45309; }\n\
    .badge.blocked { background: #FEF2F2; color: #B91C1C; }\n\
    .badge.fallback { background: #FAE8FF; color: #7E22CE; }\n\
    .badge.error { background: #FEE2E2; color: #991B1B; }\n\
    .latency { font-size: 11px; color: #64748B; }\n\
    .source-tag {\n\
      background: #FFFFFF;\n\
      border: 1px solid #E2E8F0;\n\
      font-size: 10px; color: #475569;\n\
      padding: 2px 7px; border-radius: 6px;\n\
    }\n\
    .copy-btn {\n\
      font-size: 11px; color: #0B3D91;\n\
      background: transparent; border: none;\n\
      padding: 2px 8px; border-radius: 6px;\n\
      cursor: pointer; font-weight: 600;\n\
    }\n\
    .copy-btn:hover { background: #F0F7FF; }\n\
    /* Diagnóstico oculto por defecto */\n\
    .diagnostic { display: none; }\n\
    .show-diagnostics .diagnostic { display: inline; }\n\
    /* Composer */\n\
    #chattg-composer {\n\
      display: flex; gap: 8px; padding: 12px 18px;\n\
      border-top: 1px solid #E2E8F0;\n\
      background: #FFFFFF;\n\
      flex-shrink: 0;\n\
    }\n\
    #chattg-composer textarea {\n\
      flex: 1;\n\
      resize: none;\n\
      border: 1px solid #E2E8F0;\n\
      border-radius: 10px;\n\
      padding: 10px 12px;\n\
      font-family: inherit; font-size: 14px;\n\
      color: #0F172A;\n\
      min-height: 44px;\n\
      max-height: 120px;\n\
      outline: none;\n\
    }\n\
    #chattg-composer textarea:focus { border-color: #0B3D91; }\n\
    #chattg-composer textarea:disabled { opacity: 0.6; cursor: not-allowed; }\n\
    #chattg-send {\n\
      width: 40px; height: 40px;\n\
      border-radius: 10px;\n\
      border: none;\n\
      background: #0B3D91;\n\
      color: #FFFFFF;\n\
      cursor: pointer;\n\
      display: flex; align-items: center; justify-content: center;\n\
      flex-shrink: 0;\n\
      transition: background 0.15s;\n\
    }\n\
    #chattg-send:hover:not(:disabled) { background: #0A367F; }\n\
    #chattg-send:disabled { opacity: 0.5; cursor: not-allowed; }\n\
    #chattg-send svg { width: 18px; height: 18px; fill: #FFFFFF; }\n\
    .char-count { font-size: 11px; color: #94A3B8; margin-top: 2px; }\n\
    /* Footer */\n\
    #chattg-footer {\n\
      padding: 10px 18px;\n\
      font-size: 11px; color: #64748B;\n\
      border-top: 1px solid #E2E8F0;\n\
      background: #FFFFFF;\n\
      text-align: center;\n\
      flex-shrink: 0;\n\
    }\n\
  ';

  shadow.appendChild(style);

  var root = document.createElement('div');
  root.id = 'chattg-root';
  root.setAttribute('role', 'region');
  root.setAttribute('aria-label', 'ChatTG Tránsito de Girón');
  shadow.appendChild(root);

  // ── Plantilla del launcher ──
  var launcher = document.createElement('button');
  launcher.id = 'chattg-launcher';
  launcher.setAttribute('aria-label', 'Abrir ChatTG · Tránsito de Girón');
  launcher.type = 'button';
  launcher.innerHTML = '\
    <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20 2H4c-1.1 0-2 .9-2 2v18l4-4h14c1.1 0 2-.9 2-2V4c0-1.1-.9-2-2-2zm0 14H6l-2 2V4h16v12z"/><path d="M10 12a2 2 0 11-4 0 2 2 0 014 0z"/><path d="M12 16a2 2 0 100-4 2 2 0 000 4z"/></svg>\
    <span class="close-icon" aria-hidden="true">×</span>\
  ';

  var tooltip = document.createElement('div');
  tooltip.id = 'chattg-tooltip';
  tooltip.textContent = '¿Necesita ayuda con un trámite? Pregunte a ChatTG';

  // ── Plantilla del modal ──
  var backdrop = document.createElement('div');
  backdrop.id = 'chattg-backdrop';
  backdrop.setAttribute('aria-hidden', 'true');

  var modal = document.createElement('div');
  modal.id = 'chattg-modal';
  modal.setAttribute('role', 'dialog');
  modal.setAttribute('aria-modal', 'true');
  modal.setAttribute('aria-label', 'ChatTG · Tránsito de Girón — Asistente virtual');

  var header = document.createElement('div');
  header.id = 'chattg-header';
  header.innerHTML = '\
    <div id="chattg-avatar"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20 2H4c-1.1 0-2 .9-2 2v18l4-4h14c1.1 0 2-.9 2-2V4c0-1.1-.9-2-2-2zm0 14H6l-2 2V4h16v12z"/><path d="M10 12a2 2 0 11-4 0 2 2 0 014 0z"/><path d="M12 16a2 2 0 100-4 2 2 0 000 4z"/></svg></div>\
    <div id="chattg-title-group">\n\
      <div id="chattg-title">ChatTG · Tránsito de Girón</div>\n\
      <div id="chattg-subtitle">Orientador digital oficial</div>\n\
    </div>\n\
    <div id="chattg-status-dot" title="En línea" aria-hidden="true"></div>\n\
    <div id="chattg-header-actions">\n\
      <button type="button" class="icon-btn" id="chattg-new-session" title="Nueva conversación">+</button>\n\
      <button type="button" class="icon-btn" id="chattg-expand" title="Expandir / Contraer">↗</button>\n\
      <button type="button" class="icon-btn" id="chattg-close" title="Cerrar">✕</button>\n\
    </div>\n\
  ';

  var content = document.createElement('div');
  content.id = 'chattg-content';
  content.setAttribute('aria-live', 'polite');

  var welcome = document.createElement('div');
  welcome.id = 'chattg-welcome';
  welcome.innerHTML = '\
    <p>¡Hola! Soy ChatTG, orientador digital de la Secretaría de Tránsito de Girón. ¿Qué trámite o tarifa desea consultar hoy?</p>\n\
    <div id="chattg-quick-prompts"></div>\n\
  ';

  var messagesContainer = document.createElement('div');
  messagesContainer.id = 'chattg-messages';

  var composer = document.createElement('div');
  composer.id = 'chattg-composer';
  composer.innerHTML = '\
    <textarea id="chattg-input" placeholder="Escribe tu consulta de tránsito (Enter envía, Shift+Enter salto de línea)"></textarea>\n\
    <button type="button" id="chattg-send" title="Enviar"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M2.01 21L23 12 2.01 3 2 10l15 2-15 2z"/></svg></button>\n\
    <div class="char-count" id="chattg-char-count">0/' + MAX_MESSAGE + '</div>\n\
  ';

  var footer = document.createElement('div');
  footer.id = 'chattg-footer';
  footer.textContent = 'Orientación informativa oficial · Evite compartir datos sensibles (Ley 1581).';

  content.appendChild(welcome);
  content.appendChild(messagesContainer);
  modal.appendChild(header);
  modal.appendChild(content);
  modal.appendChild(composer);
  modal.appendChild(footer);
  backdrop.appendChild(modal);
  root.appendChild(launcher);
  root.appendChild(tooltip);
  root.appendChild(backdrop);

  // ── Referencias DOM ──
  var $ = function (id) { return shadow.getElementById(id); };
  var btnLauncher = $('chattg-launcher');
  var btnClose = $('chattg-close');
  var btnNew = $('chattg-new-session');
  var btnExpand = $('chattg-expand');
  var input = $('chattg-input');
  var btnSend = $('chattg-send');
  var charCount = $('chattg-char-count');
  var messagesEl = $('chattg-messages');
  var quickPromptsEl = $('chattg-quick-prompts');
  var backdropEl = $('chattg-backdrop');
  var modalEl = $('chattg-modal');
  var rootEl = $('chattg-root');

  // ── Estado ──
  var isOpen = false;
  var isExpanded = false;
  var isTyping = false;
  var isSending = false;
  var sessionId = sessionStorage.getItem(STORAGE_SESSION_KEY) || generateUUID();
  sessionStorage.setItem(STORAGE_SESSION_KEY, sessionId);
  var pendingTypingRow = null;

  // ── Renderizado ──
  function setOpen(open) {
    isOpen = open;
    if (open) {
      backdropEl.style.display = 'block';
      modalEl.style.display = 'flex';
      btnLauncher.classList.add('open');
      btnLauncher.setAttribute('aria-expanded', 'true');
      tooltip.classList.remove('visible');
      setTimeout(function () { input.focus(); }, 50);
      scrollBottom();
    } else {
      backdropEl.style.display = 'none';
      modalEl.style.display = 'none';
      btnLauncher.classList.remove('open');
      btnLauncher.setAttribute('aria-expanded', 'false');
    }
  }

  function toggleOpen() { setOpen(!isOpen); }

  function setExpanded(expanded) {
    isExpanded = expanded;
    if (expanded) {
      modalEl.style.width = '560px';
    } else {
      modalEl.style.width = '400px';
    }
    scrollBottom();
  }

  function escapeRegExp(text) { return text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'); }

  function appendUser(text) {
    var row = document.createElement('div');
    row.className = 'msg-row user';
    var label = document.createElement('span');
    label.className = 'sender-label';
    label.textContent = 'Ciudadano';
    var div = document.createElement('div');
    div.className = 'msg user';
    div.textContent = text;
    row.appendChild(label);
    row.appendChild(div);
    messagesEl.appendChild(row);
    return row;
  }

  function appendBotMessage(text, data, ms) {
    var row = document.createElement('div');
    row.className = 'msg-row bot';
    var label = document.createElement('span');
    label.className = 'sender-label';
    label.textContent = 'ChatTG';
    var div = document.createElement('div');
    div.className = 'msg bot';
    var body = document.createElement('div');
    body.className = 'msg-body';
    body.innerHTML = renderFormattedText(text || '(Sin texto)');
    div.appendChild(body);
    var showMeta = (ms !== null) || (Array.isArray(data && data.sources) && data.sources.length > 0) || cfg.showDiagnostics;
    if (showMeta) {
      var meta = document.createElement('div');
      meta.className = 'meta ' + (cfg.showDiagnostics ? 'show-diagnostics' : '');
      var statusKey = (data && data.status) || 'ok';
      var badge = document.createElement('span');
      badge.className = 'badge ' + statusBadgeClass(statusKey);
      badge.textContent = cfg.showDiagnostics ? STATUS_LABELS[statusKey] || STATUS_LABELS.error : '';
      meta.appendChild(badge);
      if (cfg.showDiagnostics && ms !== null) {
        var timeSpan = document.createElement('span');
        timeSpan.className = 'latency';
        timeSpan.textContent = (ms / 1000).toFixed(2) + ' s';
        meta.appendChild(timeSpan);
      }
      if (Array.isArray(data && data.sources) && data.sources.length > 0) {
        var unique = [];
        data.sources.forEach(function (s) { if (unique.indexOf(s) === -1) unique.push(s); });
        unique.forEach(function (src) {
          var tag = document.createElement('span');
          tag.className = 'source-tag';
          tag.textContent = src;
          meta.appendChild(tag);
        });
      }
      var copyBtn = document.createElement('button');
      copyBtn.type = 'button';
      copyBtn.className = 'copy-btn';
      copyBtn.textContent = 'Copiar';
      copyBtn.addEventListener('click', function () {
        navigator.clipboard.writeText(text || '').then(function () {
          copyBtn.textContent = '¡Copiado!';
          setTimeout(function () { copyBtn.textContent = 'Copiar'; }, 1500);
        });
      });
      meta.appendChild(copyBtn);
      div.appendChild(meta);
    }
    row.appendChild(label);
    row.appendChild(div);
    messagesEl.appendChild(row);
    return row;
  }

  function appendTyping() {
    var row = document.createElement('div');
    row.className = 'msg-row bot';
    row.id = 'chattg-typing';
    var label = document.createElement('span');
    label.className = 'sender-label';
    label.textContent = 'ChatTG';
    var div = document.createElement('div');
    div.className = 'msg bot';
    div.innerHTML = '<div class="typing"><span class="dots"><span></span><span></span><span></span></span>ChatTG está consultando la información oficial…</div>';
    row.appendChild(label);
    row.appendChild(div);
    messagesEl.appendChild(row);
    return row;
  }

  function removeTyping() {
    var row = $('chattg-typing');
    if (row) row.remove();
    pendingTypingRow = null;
  }

  function scrollBottom() {
    messagesEl.scrollTop = messagesEl.scrollHeight;
  }

  function showWelcome() {
    messagesEl.innerHTML = '';
    messagesEl.appendChild(welcome);
    scrollBottom();
  }

  function renderSavedMessages() {
    var saved = sessionStorage.getItem(STORAGE_MESSAGES_KEY);
    if (!saved) { showWelcome(); return; }
    try {
      var arr = JSON.parse(saved);
      messagesEl.innerHTML = '';
      if (!Array.isArray(arr) || arr.length === 0) { showWelcome(); return; }
      arr.forEach(function (m) {
        if (m.type === 'user') appendUser(m.text);
        else appendBotMessage(m.text, m.data || {}, m.ms !== null ? m.ms : null);
      });
    } catch (e) {
      showWelcome();
    }
  }

  function persistMessages() {
    var arr = [];
    messagesEl.childNodes.forEach(function (node) {
      if (node.classList && node.classList.contains('msg-row')) {
        var isUser = node.classList.contains('user');
        var div = node.querySelector('.msg');
        var body = node.querySelector('.msg-body');
        var text = isUser ? (div && div.textContent || '') : (body ? body.innerText || '' : '');
        var meta = node.querySelector('.meta');
        var data = { status: 'ok', sources: [] };
        var ms = null;
        if (meta) {
          var badge = meta.querySelector('.badge');
          if (badge) data.status = STATUS_LABELS[badge.textContent] ? 'ok' : 'ok';
          var sources = [];
          meta.querySelectorAll('.source-tag').forEach(function (t) { sources.push(t.textContent); });
          data.sources = sources;
          var lat = meta.querySelector('.latency');
          if (lat) ms = parseFloat(lat.textContent) * 1000;
        }
        arr.push({ type: isUser ? 'user' : 'bot', text: text, data: data, ms: ms });
      }
    });
    try { sessionStorage.setItem(STORAGE_MESSAGES_KEY, JSON.stringify(arr)); } catch (e) {}
  }

  // ── Quick prompts ──
  QUICK_PROMPTS.forEach(function (p) {
    var btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'quick-prompt';
    btn.textContent = p;
    btn.addEventListener('click', function () {
      if (isSending) return;
      sendMessage(p);
    });
    quickPromptsEl.appendChild(btn);
  });

  // ── Envío ──
  function updateCharCount() {
    var len = input.value.length;
    charCount.textContent = len + '/' + MAX_MESSAGE;
    btnSend.disabled = len === 0 || len > MAX_MESSAGE || isSending;
  }

  input.addEventListener('input', updateCharCount);

  input.addEventListener('keydown', function (e) {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      if (!btnSend.disabled) sendMessage(input.value.trim());
    }
  });

  btnSend.addEventListener('click', function () {
    if (btnSend.disabled) return;
    sendMessage(input.value.trim());
  });

  function sendMessage(text) {
    if (!text || isSending) return;
    isSending = true;
    btnSend.disabled = true;
    input.disabled = true;
    updateCharCount();

    var userRow = appendUser(text);
    input.value = '';
    updateCharCount();

    removeTyping();
    pendingTypingRow = appendTyping();
    scrollBottom();

    var t0 = performance.now();

    fetch(cfg.apiUrl, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        tenant_id: cfg.tenantId,
        session_id: sessionId,
        channel: 'web_widget',
        message: text
      })
    })
    .then(function (res) {
      var ms = Math.round(performance.now() - t0);
      return res.text().then(function (rawBody) {
        var data = {};
        try { data = rawBody ? JSON.parse(rawBody) : {}; } catch { data = { detail: rawBody }; }
        return { ok: res.ok, status: res.status, data: data, ms: ms, rawBody: rawBody };
      });
    })
    .then(function (result) {
      removeTyping();
      if (!result.ok) {
        appendBotMessage('Error HTTP ' + result.status + ': ' + (result.data.detail || result.rawBody || 'Error del servidor'), { status: 'error', sources: [] }, result.ms);
      } else {
        appendBotMessage(result.data.answer || '', result.data, result.ms);
      }
    })
    .catch(function (err) {
      removeTyping();
      var ms = Math.round(performance.now() - t0);
      appendBotMessage('Error de conexión: ' + (err && err.message ? err.message : String(err)), { status: 'error', sources: [] }, ms);
    })
    .finally(function () {
      isSending = false;
      btnSend.disabled = false;
      input.disabled = false;
      input.focus();
      scrollBottom();
      persistMessages();
    });
  }

  // ── Acciones header ──
  btnNew.addEventListener('click', function () {
    sessionId = generateUUID();
    sessionStorage.setItem(STORAGE_SESSION_KEY, sessionId);
    sessionStorage.removeItem(STORAGE_MESSAGES_KEY);
    showWelcome();
    input.focus();
  });

  btnClose.addEventListener('click', function () { setOpen(false); });
  btnLauncher.addEventListener('click', toggleOpen);
  backdropEl.addEventListener('click', function (e) { if (e.target === backdropEl) setOpen(false); });
  btnExpand.addEventListener('click', function () { setExpanded(!isExpanded); });

  // ── Teclado global ──
  document.addEventListener('keydown', function (e) {
    if (e.key === 'Escape' && isOpen) setOpen(false);
  });

  // ── Inicialización ──
  function init() {
    // Tooltip hover en escritorio
    btnLauncher.addEventListener('mouseenter', function () { tooltip.classList.add('visible'); });
    btnLauncher.addEventListener('mouseleave', function () { tooltip.classList.remove('visible'); });

    renderSavedMessages();
    // No abre automáticamente; el usuario clickea el launcher.
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }

})();
