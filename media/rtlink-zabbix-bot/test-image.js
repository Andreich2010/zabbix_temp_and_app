const axios = require('axios');
const crypto = require('crypto');
const fs = require('fs');
require('dotenv').config();

function b64url(input) {
  return Buffer.from(input)
    .toString('base64')
    .replace(/=/g, '')
    .replace(/\+/g, '-')
    .replace(/\//g, '_');
}

function createBotXAuthToken(botId, secretKey, botxBaseUrl) {
  const now = Math.floor(Date.now() / 1000);
  const aud = new URL(botxBaseUrl).host;

  const header = { alg: 'HS256', typ: 'JWT' };
  const payload = {
    iss: botId,
    aud,
    iat: now,
    nbf: now,
    exp: now + 60,
    jti: crypto.randomUUID(),
    version: 2
  };

  const h = b64url(JSON.stringify(header));
  const p = b64url(JSON.stringify(payload));
  const input = `${h}.${p}`;

  const sig = crypto
    .createHmac('sha256', Buffer.from(secretKey, 'utf8'))
    .update(input)
    .digest('base64')
    .replace(/=/g, '')
    .replace(/\+/g, '-')
    .replace(/\//g, '_');

  return `${input}.${sig}`;
}

async function main() {
  const botxBaseUrl = process.env.BOTX_BASE_URL;
  const botId = process.env.BOTX_BOT_ID;
  const secretKey = process.env.BOTX_SECRET_KEY;
  const groupChatId = process.env.BOTX_GROUP_CHAT_ID;

  const token = createBotXAuthToken(botId, secretKey, botxBaseUrl);

  const png = fs.readFileSync('/opt/rtlink-zabbix-bot/test.png');
  const dataUrl = `data:image/png;base64,${png.toString('base64')}`;

  const payload = {
    group_chat_id: groupChatId,
    recipients: null,
    notification: {
      status: 'ok',
      body: 'test image',
      bubble: [],
      keyboard: []
    },
    file: {
      data: dataUrl,
      file_name: 'test.png'
    },
    opts: {
      stealth_mode: false,
      notification_opts: {
        send: true,
        force_dnd: false
      }
    }
  };

  const url = new URL('/api/v4/botx/notifications/direct/sync', botxBaseUrl).toString();

  const resp = await axios.post(url, payload, {
    headers: {
      'Content-Type': 'application/json',
      Authorization: `Bearer ${token}`
    },
    timeout: 60000,
    maxBodyLength: Infinity,
    maxContentLength: Infinity
  });

  console.log(JSON.stringify(resp.data, null, 2));
}

main().catch(err => {
  console.error('ERROR:', err.response?.status, JSON.stringify(err.response?.data, null, 2) || err.message);
  process.exit(1);
});