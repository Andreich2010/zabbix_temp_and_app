const express = require('express');
const axios = require('axios');
const https = require('https');
const crypto = require('crypto');
require('dotenv').config();
const { ZABBIX_SOURCES, COMMANDS, MENU_BUTTONS, HELP_TEXT } = require('./conf');


let sharp = null;
try {
  sharp = require('sharp');
  console.log('[INIT] sharp loaded');
} catch (e) {
  console.log('[INIT] sharp not installed, PNG conversion may be unavailable');
}

const app = express();
app.use(express.json({ limit: '50mb' }));

const CFG = {
  port: Number(process.env.PORT || 3010),

  botxBaseUrl: process.env.BOTX_BASE_URL,
  botId: process.env.BOTX_BOT_ID,
  botSecretKey: process.env.BOTX_SECRET_KEY,

  verifyIncomingBotxJwt:
    String(process.env.VERIFY_INCOMING_BOTX_JWT || 'false').toLowerCase() === 'true',

  defaultGroupChatId: process.env.BOTX_GROUP_CHAT_ID || null,
  defaultHours: Number(process.env.DEFAULT_HOURS || 24)
};

for (const [key, value] of Object.entries({
  BOTX_BASE_URL: CFG.botxBaseUrl,
  BOTX_BOT_ID: CFG.botId,
  BOTX_SECRET_KEY: CFG.botSecretKey
})) {
  if (!value) {
    console.error(`[INIT] Missing required env: ${key}`);
    process.exit(1);
  }
}

for (const [sourceName, sourceCfg] of Object.entries(ZABBIX_SOURCES)) {
  if (!sourceCfg.url || !sourceCfg.token) {
    console.error(`[INIT] Missing Zabbix config for source: ${sourceName}`);
    process.exit(1);
  }
}

const zabbixAgents = Object.fromEntries(
  Object.entries(ZABBIX_SOURCES).map(([name, cfg]) => [
    name,
    new https.Agent({ rejectUnauthorized: cfg.rejectUnauthorized })
  ])
);

// ===============================
// Команды
// переехали в conf.js
// ===============================


// ===============================
// Утилиты
// ===============================
function safeJson(obj) {
  try {
    return JSON.stringify(obj, null, 2);
  } catch (e) {
    return '[unserializable object]';
  }
}

function axiosErrorDetails(error) {
  if (!error) return 'Unknown error';

  const status = error.response?.status;
  const data = error.response?.data;
  const method = error.config?.method?.toUpperCase();
  const url = error.config?.url;

  return [
    error.message || 'Axios error',
    method ? `method=${method}` : null,
    url ? `url=${url}` : null,
    status ? `status=${status}` : null,
    data ? `response=${typeof data === 'string' ? data : safeJson(data)}` : null
  ].filter(Boolean).join(' | ');
}

function normalizeCommand(text) {
  return String(text || '')
    .trim()
    .toLowerCase()
    .replace(/@\w+$/, '');
}

function escapeXml(str) {
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&apos;');
}

function base64UrlEncode(input) {
  const buf = Buffer.isBuffer(input) ? input : Buffer.from(input);
  return buf.toString('base64')
    .replace(/=/g, '')
    .replace(/\+/g, '-')
    .replace(/\//g, '_');
}

function base64UrlDecodeToString(input) {
  const normalized = String(input)
    .replace(/-/g, '+')
    .replace(/_/g, '/');
  const pad = normalized.length % 4 === 0 ? '' : '='.repeat(4 - (normalized.length % 4));
  return Buffer.from(normalized + pad, 'base64').toString('utf8');
}

function createHs256Jwt(payload, secretKey) {
  const header = { alg: 'HS256', typ: 'JWT' };
  const headerPart = base64UrlEncode(JSON.stringify(header));
  const payloadPart = base64UrlEncode(JSON.stringify(payload));
  const signingInput = `${headerPart}.${payloadPart}`;

  const signature = crypto
    .createHmac('sha256', Buffer.from(secretKey, 'utf8'))
    .update(signingInput)
    .digest();

  return `${signingInput}.${base64UrlEncode(signature)}`;
}

function parseJwt(token) {
  const parts = String(token || '').split('.');
  if (parts.length !== 3) {
    throw new Error('JWT must have 3 parts');
  }

  const [headerB64, payloadB64, signatureB64] = parts;
  return {
    header: JSON.parse(base64UrlDecodeToString(headerB64)),
    payload: JSON.parse(base64UrlDecodeToString(payloadB64)),
    signatureB64,
    signingInput: `${headerB64}.${payloadB64}`
  };
}

function verifyHs256Jwt(token, secretKey) {
  const parsed = parseJwt(token);

  if (parsed.header.alg !== 'HS256') {
    throw new Error(`Unsupported JWT alg: ${parsed.header.alg}`);
  }

  const expected = crypto
    .createHmac('sha256', Buffer.from(secretKey, 'utf8'))
    .update(parsed.signingInput)
    .digest();

  const actualB64 = Buffer.from(parsed.signatureB64, 'utf8');
  const expectedB64 = Buffer.from(base64UrlEncode(expected), 'utf8');

  if (actualB64.length !== expectedB64.length || !crypto.timingSafeEqual(actualB64, expectedB64)) {
    throw new Error('Invalid JWT signature');
  }

  const now = Math.floor(Date.now() / 1000);

  if (parsed.payload.nbf && now < parsed.payload.nbf) {
    throw new Error('JWT is not active yet');
  }

  if (parsed.payload.exp && now >= parsed.payload.exp) {
    throw new Error('JWT expired');
  }

  return parsed.payload;
}

function getBearerToken(req) {
  const raw = req.headers.authorization || req.headers.Authorization;
  if (!raw) {
    throw new Error('Missing authorization header');
  }

  const match = String(raw).match(/^Bearer\s+(.+)$/i);
  if (!match) {
    throw new Error('Invalid authorization header format');
  }

  return match[1];
}

function verifyIncomingBotxJwt(req) {
  const token = getBearerToken(req);
  const payload = verifyHs256Jwt(token, CFG.botSecretKey);

  if (payload.aud !== CFG.botId) {
    throw new Error(`JWT aud mismatch: expected ${CFG.botId}, got ${payload.aud}`);
  }

  return payload;
}

function createBotXAuthToken() {
  const now = Math.floor(Date.now() / 1000);

  const payload = {
    iss: CFG.botId,
    aud: new URL(CFG.botxBaseUrl).hostname,
    iat: now,
    nbf: now,
    exp: now + 60,
    jti: crypto.randomUUID(),
    version: 2
  };

  return createHs256Jwt(payload, CFG.botSecretKey);
}

function extractCommandText(body) {
  return normalizeCommand(body?.command?.body || '');
}

function extractTargetChatId(body) {
  return body?.from?.group_chat_id
    || body?.group_chat_id
    || body?.chat_id
    || CFG.defaultGroupChatId
    || null;
}

function extractRecipients(body) {
  if (!Array.isArray(body?.recipients)) return null;
  return body.recipients.filter(Boolean);
}

function buildMenuButtons() {
  return JSON.parse(JSON.stringify(MENU_BUTTONS));
}

function compactLabel(input, maxLen = 42) {
  const base = String(input || '').replace(/\s+/g, ' ').trim();
  return base.length <= maxLen ? base : `${base.slice(0, maxLen - 1)}…`;
}

function normalizePointValue(commandConfig, itemMeta, rawValue) {
  const value = Number(rawValue);

  if (commandConfig.yTitle === 'Скорость, Mbps') {
    return value / 1000000;
  }

  return value;
}

// ===============================
// ZABBIX API
// ===============================
async function zabbixRpc(sourceName, method, params) {
  const source = ZABBIX_SOURCES[sourceName];
  if (!source) {
    throw new Error(`Unknown Zabbix source: ${sourceName}`);
  }

  const payload = {
    jsonrpc: '2.0',
    method,
    params,
    id: Date.now()
  };

  console.log(`[ZABBIX:${sourceName}] RPC call: ${method}`);

  const resp = await axios.post(source.url, payload, {
    headers: {
      'Content-Type': 'application/json-rpc',
      Authorization: `Bearer ${source.token}`
    },
    timeout: 30000,
    httpsAgent: zabbixAgents[sourceName]
  });

  if (resp.data.error) {
    throw new Error(`Zabbix API error (${sourceName}): ${JSON.stringify(resp.data.error)}`);
  }

  return resp.data.result;
}

async function getItemsMeta(sourceName, itemids) {
  const result = await zabbixRpc(sourceName, 'item.get', {
    output: ['itemid', 'name', 'value_type', 'units'],
    itemids,
    selectHosts: ['hostid', 'host', 'name']
  });

  console.log(`[ZABBIX:${sourceName}] item.get returned ${result.length} items`);
  return result;
}

async function getItemHistory(sourceName, itemid, valueType, hours = 24) {
  const now = Math.floor(Date.now() / 1000);
  const from = now - hours * 3600;
  const historyType = String(valueType) === '3' ? 3 : 0;

  const rows = await zabbixRpc(sourceName, 'history.get', {
    output: 'extend',
    history: historyType,
    itemids: [String(itemid)],
    time_from: from,
    time_till: now,
    sortfield: 'clock',
    sortorder: 'ASC',
    limit: 5000
  });

  console.log(
    `[ZABBIX:${sourceName}] history.get itemid=${itemid} valueType=${valueType} rows=${rows.length}`
  );

  return rows.map(r => ({
    ts: Number(r.clock) * 1000,
    value: Number(r.value)
  }));
}

// ===============================
// Подготовка данных графика
// ===============================
function bucketizeSeries(series, bucketMs = 5 * 60 * 1000) {
  const buckets = new Map();

  for (const point of series) {
    const bucketTs = Math.floor(point.ts / bucketMs) * bucketMs;
    if (!buckets.has(bucketTs)) {
      buckets.set(bucketTs, []);
    }
    buckets.get(bucketTs).push(point.value);
  }

  return Array.from(buckets.entries())
    .sort((a, b) => a[0] - b[0])
    .map(([ts, values]) => ({
      ts,
      value: values.reduce((s, v) => s + v, 0) / values.length
    }));
}

function alignSeries(seriesList) {
  const allTs = new Set();

  seriesList.forEach(series => {
    series.forEach(point => allTs.add(point.ts));
  });

  const timestamps = Array.from(allTs).sort((a, b) => a - b);

  const values = seriesList.map(series => {
    const map = new Map(series.map(p => [p.ts, p.value]));
    return timestamps.map(ts => (map.has(ts) ? map.get(ts) : null));
  });

  return { timestamps, values };
}

function buildAggregateSeries(timestamps, alignedValues) {
  const minSeries = [];
  const avgSeries = [];
  const maxSeries = [];

  for (let i = 0; i < timestamps.length; i++) {
    const vals = alignedValues
      .map(row => row[i])
      .filter(v => typeof v === 'number' && !Number.isNaN(v));

    if (!vals.length) {
      minSeries.push(null);
      avgSeries.push(null);
      maxSeries.push(null);
      continue;
    }

    minSeries.push(Math.min(...vals));
    maxSeries.push(Math.max(...vals));
    avgSeries.push(vals.reduce((s, v) => s + v, 0) / vals.length);
  }

  return { minSeries, avgSeries, maxSeries };
}

function makeLabels(timestamps) {
  return timestamps.map(ts => {
    const d = new Date(ts);
    const dd = String(d.getDate()).padStart(2, '0');
    const mm = String(d.getMonth() + 1).padStart(2, '0');
    const hh = String(d.getHours()).padStart(2, '0');
    const mi = String(d.getMinutes()).padStart(2, '0');
    return `${dd}.${mm} ${hh}:${mi}`;
  });
}

// ===============================
// SVG рендер графика
// ===============================
function renderSvgChart({ title, labels, datasets, yTitle = 'Температура, °C' }) {
  const width = 1400;
  const baseHeight = 560;
  const margin = {
    top: 50,
    right: 30,
    bottom: 110,
    left: 80
  };

  const allValues = [];
  for (const ds of datasets) {
    for (const v of ds.data) {
      if (typeof v === 'number' && !Number.isNaN(v)) {
        allValues.push(v);
      }
    }
  }

  let minY = Math.min(...allValues);
  let maxY = Math.max(...allValues);

  if (!Number.isFinite(minY) || !Number.isFinite(maxY)) {
    minY = 0;
    maxY = 100;
  }

  if (minY === maxY) {
    minY -= 1;
    maxY += 1;
  }

  const pad = (maxY - minY) * 0.1;
  minY -= pad;
  maxY += pad;

  // legend layout fix
  const legendBoxWidth = 320;
  const legendItemHeight = 18;
  const legendColumns = Math.max(
    1,
    Math.min(3, Math.floor((width - margin.left - margin.right) / legendBoxWidth))
  );
  const legendRows = Math.max(1, Math.ceil(datasets.length / legendColumns));
  const legendHeight = 24 + (legendRows * legendItemHeight) + 8;

  const height = baseHeight + Math.max(0, legendHeight - 35);
  margin.bottom = 80 + legendHeight;

  const plotWidth = width - margin.left - margin.right;
  const plotHeight = height - margin.top - margin.bottom;

  const xStep = labels.length > 1 ? plotWidth / (labels.length - 1) : plotWidth;

  function xScale(i) {
    return margin.left + i * xStep;
  }

  function yScale(v) {
    return margin.top + ((maxY - v) / (maxY - minY)) * plotHeight;
  }

	const colors = [
	  '#d32f2f', '#c2185b', '#7b1fa2', '#512da8', '#303f9f',
	  '#1976d2', '#0288d1', '#0097a7', '#00796b', '#388e3c',
	  '#689f38', '#afb42b', '#fbc02d', '#ffa000', '#f57c00',
	  '#e64a19', '#5d4037', '#6d4c41', '#455a64', '#546e7a',
	  '#8e24aa', '#3949ab', '#1e88e5', '#00acc1', '#43a047',
	  '#7cb342', '#c0ca33', '#ffb300', '#fb8c00', '#f4511e'
	];

  let svg = '';
  svg += `<?xml version="1.0" encoding="UTF-8"?>`;
  svg += `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}" viewBox="0 0 ${width} ${height}">`;
  svg += `<rect x="0" y="0" width="${width}" height="${height}" fill="white"/>`;

  svg += `<text x="${width / 2}" y="28" text-anchor="middle" font-size="22" font-family="Arial" font-weight="bold">${escapeXml(title)}</text>`;

  svg += `<line x1="${margin.left}" y1="${margin.top}" x2="${margin.left}" y2="${margin.top + plotHeight}" stroke="#333" stroke-width="1"/>`;
  svg += `<line x1="${margin.left}" y1="${margin.top + plotHeight}" x2="${margin.left + plotWidth}" y2="${margin.top + plotHeight}" stroke="#333" stroke-width="1"/>`;

  const yTicks = 6;
  for (let i = 0; i <= yTicks; i++) {
    const value = minY + ((maxY - minY) * i / yTicks);
    const y = yScale(value);

    svg += `<line x1="${margin.left}" y1="${y}" x2="${margin.left + plotWidth}" y2="${y}" stroke="#e0e0e0" stroke-width="1"/>`;
    svg += `<text x="${margin.left - 10}" y="${y + 4}" text-anchor="end" font-size="12" font-family="Arial" fill="#333">${value.toFixed(1)}</text>`;
  }

  const xTicks = Math.min(labels.length, 12);
  for (let i = 0; i < xTicks; i++) {
    const idx = Math.round(i * (labels.length - 1) / Math.max(1, xTicks - 1));
    const x = xScale(idx);

    svg += `<line x1="${x}" y1="${margin.top}" x2="${x}" y2="${margin.top + plotHeight}" stroke="#f3f3f3" stroke-width="1"/>`;
    svg += `<text x="${x}" y="${margin.top + plotHeight + 20}" text-anchor="middle" font-size="11" font-family="Arial" fill="#333">${escapeXml(labels[idx])}</text>`;
  }

  datasets.forEach((ds, dsIndex) => {
    const color = colors[dsIndex % colors.length];
    let path = '';
    let started = false;

    ds.data.forEach((v, i) => {
      if (typeof v !== 'number' || Number.isNaN(v)) {
        started = false;
        return;
      }

      const x = xScale(i);
      const y = yScale(v);

      if (!started) {
        path += `M ${x} ${y}`;
        started = true;
      } else {
        path += ` L ${x} ${y}`;
      }
    });

    if (path) {
      svg += `<path d="${path}" fill="none" stroke="${color}" stroke-width="2"/>`;
    }
  });

  const legendStartY = height - legendHeight + 18;
  svg += `<text x="${margin.left}" y="${legendStartY - 6}" font-size="12" font-family="Arial" fill="#444">Легенда</text>`;

  datasets.forEach((ds, dsIndex) => {
    const color = colors[dsIndex % colors.length];
    const col = dsIndex % legendColumns;
    const row = Math.floor(dsIndex / legendColumns);
    const legendX = margin.left + (col * legendBoxWidth);
    const legendY = legendStartY + (row * legendItemHeight);

    svg += `<rect x="${legendX}" y="${legendY - 10}" width="18" height="8" fill="${color}"/>`;
    svg += `<text x="${legendX + 24}" y="${legendY - 2}" font-size="12" font-family="Arial" fill="#222">${escapeXml(compactLabel(ds.label, 42))}</text>`;
  });

  svg += `<text x="20" y="${margin.top + (plotHeight / 2)}" transform="rotate(-90 20 ${margin.top + (plotHeight / 2)})" text-anchor="middle" font-size="14" font-family="Arial">${escapeXml(yTitle)}</text>`;

  svg += `</svg>`;
  return Buffer.from(svg, 'utf8');
}

async function convertSvgToPng(svgBuffer) {
  if (!sharp) return null;
  return sharp(svgBuffer).png().toBuffer();
}

async function buildChartForCommand(commandName) {
  const cmd = COMMANDS[commandName];
  if (!cmd) return null;

  const sourceName = cmd.source || 'app';
  const items = await getItemsMeta(sourceName, cmd.itemids);

  if (!items.length) {
    throw new Error(`Не найдены item по команде ${commandName}`);
  }

  const perItemSeries = [];

  for (const item of items) {
    const raw = await getItemHistory(
      sourceName,
      item.itemid,
      item.value_type,
      cmd.hours || CFG.defaultHours
    );

    const normalized = raw.map(p => ({
      ts: p.ts,
      value: normalizePointValue(cmd, item, p.value)
    }));

    const bucketed = bucketizeSeries(normalized, 5 * 60 * 1000);

    perItemSeries.push({
      itemid: item.itemid,
      name: item.name,
      host: item.hosts?.[0]?.name || item.hosts?.[0]?.host || 'unknown-host',
      units: item.units || '',
      series: bucketed
    });
  }

  const { timestamps, values } = alignSeries(perItemSeries.map(x => x.series));

  if (!timestamps.length) {
    throw new Error(`Нет данных history за последние ${cmd.hours}ч`);
  }

  const labels = makeLabels(timestamps);

  let datasets = [];
  if (cmd.mode === 'aggregate') {
    const { minSeries, avgSeries, maxSeries } = buildAggregateSeries(timestamps, values);
    datasets = [
      { label: 'MIN', data: minSeries },
      { label: 'AVG', data: avgSeries },
      { label: 'MAX', data: maxSeries }
    ];
  } else {
    datasets = perItemSeries.map((s, idx) => ({
      label: `${idx + 1}. ${s.host} / ${s.name}`,
      data: values[idx]
    }));
  }

  const title = `${cmd.title} — последние ${cmd.hours}ч`;
  const svg = renderSvgChart({
    title,
    labels,
    datasets,
    yTitle: cmd.yTitle || 'Значение'
  });

  let fileBuffer = svg;
  let fileName = `${commandName.replace('/', '')}.svg`;
  let mimeType = 'image/svg+xml';

  try {
    const png = await convertSvgToPng(svg);
    if (png) {
      fileBuffer = png;
      fileName = `${commandName.replace('/', '')}.png`;
      mimeType = 'image/png';
      console.log(`[CHART] SVG converted to PNG: ${fileName}`);
    } else {
      console.log('[CHART] sharp unavailable, fallback to SVG');
    }
  } catch (e) {
    console.error('[CHART] PNG conversion failed, fallback to SVG:', e.message);
  }

  return {
    title,
    itemsCount: items.length,
    fileBuffer,
    fileName,
    mimeType
  };
}

// ===============================
// Outgoing BotX API
// ===============================
async function postToBotX(path, payload) {
  const url = new URL(path, CFG.botxBaseUrl).toString();
  const token = createBotXAuthToken();

  const resp = await axios.post(url, payload, {
    headers: {
      'Content-Type': 'application/json',
      Authorization: `Bearer ${token}`
    },
    timeout: 60000,
    maxBodyLength: Infinity,
    maxContentLength: Infinity
  });

  return resp.data;
}

function buildNotificationPayload({
  targetChatId,
  body,
  recipients = null,
  bubble = [],
  keyboard = [],
  file = null
}) {
  const payload = {
    group_chat_id: targetChatId,
    recipients,
    notification: {
      status: 'ok',
      body,
      bubble,
      keyboard
    },
    opts: {
      stealth_mode: false,
      notification_opts: {
        send: true,
        force_dnd: false
      }
    }
  };

  if (file) {
    payload.file = file;
  }

  return payload;
}

async function sendTextToBotX(targetChatId, body, options = {}) {
  const payload = buildNotificationPayload({
    targetChatId,
    body,
    recipients: options.recipients || null,
    bubble: options.bubble || [],
    keyboard: options.keyboard || []
  });

  console.log(`[BOTX] Send text: chat=${targetChatId}, recipients=${safeJson(options.recipients || null)}, body=${body}`);
  const data = await postToBotX('/api/v4/botx/notifications/direct/sync', payload);
  console.log(`[BOTX] Send text response: ${safeJson(data)}`);
  return data;
}

async function sendFileToBotX(targetChatId, body, buffer, fileName, mimeType, options = {}) {
  const dataUrl = `data:${mimeType};base64,${buffer.toString('base64')}`;

  const payload = buildNotificationPayload({
    targetChatId,
    body,
    recipients: options.recipients || null,
    bubble: options.bubble || [],
    keyboard: options.keyboard || [],
    file: {
      data: dataUrl,
      file_name: fileName
    }
  });

  console.log(`[BOTX] Send file: chat=${targetChatId}, recipients=${safeJson(options.recipients || null)}, file=${fileName}, mime=${mimeType}, bytes=${buffer.length}`);
  const data = await postToBotX('/api/v4/botx/notifications/direct/sync', payload);
  console.log(`[BOTX] Send file response: ${safeJson(data)}`);
  return data;
}

async function sendMenuToBotX(targetChatId, text = 'Доступные действия:', options = {}) {
  return sendTextToBotX(targetChatId, text, {
    recipients: options.recipients || null,
    bubble: buildMenuButtons(),
    keyboard: []
  });
}

// ===============================
// Основная логика команд
// ===============================
async function processCommand(payload) {
  const text = extractCommandText(payload);
  const targetChatId = extractTargetChatId(payload);
  const syncId = payload?.sync_id || null;

  console.log(`[COMMAND] text="${text}" targetChatId="${targetChatId}" syncId="${syncId}"`);

  if (!targetChatId) {
    throw new Error('group_chat_id/chat_id not found');
  }

  if (text === '/menu') {
    await sendMenuToBotX(targetChatId, 'Меню команд:');
    return;
  }

  if (text === '/condhelp') {
  await sendTextToBotX(targetChatId, HELP_TEXT, {
    bubble: buildMenuButtons()
  });
  return;
  }

  if (!COMMANDS[text]) {
    console.log(`[COMMAND] Unsupported command: "${text}"`);
    return;
  }

  const result = await buildChartForCommand(text);
  const body = `${result.title}\nМетрик: ${result.itemsCount}`;

  await sendFileToBotX(
    targetChatId,
    body,
    result.fileBuffer,
    result.fileName,
    result.mimeType,
    { bubble: buildMenuButtons() }
  );
}

async function processDirectSend(payload) {
  const targetChatId =
    payload?.group_chat_id
    || payload?.chat_id
    || payload?.target_chat_id
    || CFG.defaultGroupChatId
    || null;

  const recipients = extractRecipients(payload);

  if (!targetChatId) {
    throw new Error('group_chat_id/chat_id/target_chat_id is required');
  }

  if (payload?.show_menu) {
    await sendMenuToBotX(targetChatId, payload?.text || 'Меню команд:', { recipients });
    return { ok: true, action: 'menu', targetChatId, recipients };
  }

  const command = normalizeCommand(payload?.command || '');
  if (command) {
    if (command === '/menu') {
      await sendMenuToBotX(targetChatId, payload?.text || 'Меню команд:', { recipients });
      return { ok: true, action: 'menu', targetChatId, recipients };
    }

    if (command === '/condhelp') {
	  await sendTextToBotX(targetChatId, payload?.text || HELP_TEXT, {
		recipients,
		bubble: buildMenuButtons()
	  });
	  return { ok: true, action: 'help', targetChatId, recipients };
	}

    if (!COMMANDS[command]) {
      throw new Error(`Unsupported direct command: ${command}`);
    }

    const result = await buildChartForCommand(command);
    await sendFileToBotX(
      targetChatId,
      payload?.text || `${result.title}\nМетрик: ${result.itemsCount}`,
      result.fileBuffer,
      result.fileName,
      result.mimeType,
      { recipients, bubble: buildMenuButtons() }
    );

    return { ok: true, action: 'chart', command, targetChatId, recipients };
  }

  const text = String(payload?.text || '').trim();
  if (!text) {
    throw new Error('text or command or show_menu is required');
  }

  await sendTextToBotX(targetChatId, text, {
    recipients,
    bubble: payload?.with_menu ? buildMenuButtons() : []
  });

  return { ok: true, action: 'text', targetChatId, recipients };
}

// ===============================
// Endpoints
// ===============================
app.post('/command', (req, res) => {
  console.log('[COMMAND] Incoming headers:', safeJson(req.headers));
  console.log('[COMMAND] Incoming body:', safeJson(req.body));

  if (CFG.verifyIncomingBotxJwt) {
    try {
      const jwtPayload = verifyIncomingBotxJwt(req);
      console.log('[COMMAND] JWT ok:', safeJson(jwtPayload));
    } catch (e) {
      console.error('[COMMAND] JWT verify failed:', e.message);
      return res.status(401).json({
        reason: 'unauthorized',
        errors: [e.message]
      });
    }
  }

  res.status(202).json({ result: 'accepted' });

  processCommand(req.body).catch(error => {
    console.error('[COMMAND] PROCESS ERROR:', axiosErrorDetails(error));
  });
});

app.post('/send', async (req, res) => {
  console.log('[SEND] Incoming body:', safeJson(req.body));
  try {
    const result = await processDirectSend(req.body);
    return res.json({ status: 'ok', result });
  } catch (error) {
    console.error('[SEND] ERROR:', axiosErrorDetails(error));
    return res.status(400).json({ status: 'error', error: error.message });
  }
});

app.post('/menu', async (req, res) => {
  console.log('[MENU] Incoming body:', safeJson(req.body));
  try {
    const targetChatId =
      req.body?.group_chat_id
      || req.body?.chat_id
      || req.body?.target_chat_id
      || CFG.defaultGroupChatId
      || null;

    const recipients = extractRecipients(req.body);

    if (!targetChatId) {
      return res.status(400).json({
        status: 'error',
        error: 'group_chat_id/chat_id/target_chat_id is required'
      });
    }

    await sendMenuToBotX(targetChatId, req.body?.text || 'Меню команд:', { recipients });
    return res.json({
      status: 'ok',
      result: { action: 'menu', targetChatId, recipients }
    });
  } catch (error) {
    console.error('[MENU] ERROR:', axiosErrorDetails(error));
    return res.status(400).json({ status: 'error', error: error.message });
  }
});

app.post('/notification/callback', (req, res) => {
  console.log('[CALLBACK] Incoming headers:', safeJson(req.headers));
  console.log('[CALLBACK] Incoming body:', safeJson(req.body));
  res.status(200).json({ status: 'ok' });
});

app.get('/health', (req, res) => {
  res.json({ ok: true });
});

app.get('/status', (req, res) => {
  res.json({
    status: 'ok',
    result: {
      name: 'rtlink-zabbix-bot',
      version: 4,
      commands: [
        { command: '/condhelp', description: 'Показать список команд' },
        { command: '/menu', description: 'Показать меню кнопок' },
        { command: '/cond01', description: 'Агрегированный график' },
        { command: '/cond01all', description: 'Все линии' }
      ]
    }
  });
});

app.listen(CFG.port, () => {
  console.log(`rtlink-zabbix-bot started on port ${CFG.port}`);
});