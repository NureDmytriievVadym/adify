import exec from 'k6/execution';
import http from 'k6/http';
import ws from 'k6/ws';
import crypto from 'k6/crypto';
import { open as openFile, SeekMode } from 'k6/experimental/fs';
import { randomSeed, sleep } from 'k6';
import { SharedArray } from 'k6/data';
import { Counter, Rate, Trend } from 'k6/metrics';
import { report } from './report.js';

const profile = __ENV.LOAD_PROFILE || 'smoke';
const origin = __ENV.LOAD_ORIGIN || '';
const password = __ENV.ADIFY_LOAD_PASSWORD;
const mock = __ENV.LOAD_MONO_ORIGIN || '';
const store = __ENV.LOAD_STORE_ORIGIN || '';
const runId = __ENV.LOAD_RUN_ID || '';
const fixturePath = __ENV.LOAD_FIXTURES || './fixtures.json';
const readFixtures = () => JSON.parse(open(fixturePath).replace(/^\uFEFF/, ''));
// SharedArray materializes one element at a time in each VU.
const pairs = new SharedArray('fixture pairs', () => readFixtures().pairs);
const listings = new SharedArray('fixture listings', () => readFixtures().listings);
const fixtureCounts = new SharedArray('fixture counts', () => [readFixtures().counts])[0];
const sizes = [1, 5, 10];
const png = store ? await Promise.all(sizes.map((size) => openFile(`./payload-${size}.png`))) : [];

const ramp = (seconds, target, phase = '') => ({ seconds, target, phase });
const profiles = {
  smoke: [ramp(60, 2, 'smoke')],
  'local-short': [ramp(30, 25), ramp(180, 25, 'step25')],
  local: [
    ramp(60, 2, 'smoke'),
    ramp(20, 25),
    ramp(180, 25, 'step25'),
    ramp(20, 50),
    ramp(300, 50, 'step50'),
    ramp(30, 100),
    ramp(900, 100, 'normal'),
  ],
  peak: [
    ramp(60, 100),
    ramp(300, 100, 'normal'),
    ramp(30, 200),
    ramp(300, 200, 'peak'),
    ramp(30, 100),
    ramp(300, 100, 'recovery'),
  ],
  acceptance: [
    ramp(600, 100),
    ramp(3600, 100, 'normal'),
    ramp(120, 200),
    ramp(600, 200, 'peak'),
    ramp(30, 100),
    ramp(900, 100, 'recovery'),
  ],
  orders: [ramp(86400, 100, 'normal')],
  accelerated: [ramp(1800, 25, 'accelerated')],
};
const stages = profiles[profile];
if (!stages) throw new Error('Unknown load profile');
if (
  !/^https:\/\/(?:localhost|127\.0\.0\.1)(?::\d+)?$/.test(origin) ||
  !password ||
  !/^\d{5}$/.test(runId) ||
  __ENV.ADIFY_LOAD_ISOLATED !== 'yes'
) {
  throw new Error(
    'Dedicated loopback HTTPS origin, synthetic password and five-digit run ID required',
  );
}
if (pairs.length * 2 < Math.max(...stages.map((stage) => stage.target))) {
  throw new Error('Insufficient distinct synthetic accounts');
}
const ownersOnly = ['smoke', 'local-short', 'orders', 'accelerated'].includes(profile);
if (ownersOnly && pairs.length < Math.max(...stages.map((stage) => stage.target))) {
  throw new Error('Insufficient distinct listing owners');
}
if (mock && !/^https?:\/\/(?:localhost|127\.0\.0\.1)(?::\d+)?$/.test(mock)) {
  throw new Error('Mono mock must be local');
}
if (store && !/^https:\/\/(?:localhost|127\.0\.0\.1)(?::\d+)?$/.test(store)) {
  throw new Error('SeaweedFS download endpoint must use local HTTPS');
}

const core = [
  'browse',
  'search',
  'filter',
  'listing_view',
  'order_create',
  'order_get',
  'chats',
  'history',
  'message_send',
];
const operations = [
  ...core,
  'register',
  'sign_in',
  'refresh',
  'listing_update',
  'freshness_poll',
  'mono_create',
  'mono_mock_pay',
  'mono_status',
  'wss_history',
  'fallback_history',
  'file_upload',
  'file_authorize',
  'file_download',
  'creative_upload',
];
const requestTime = new Trend('request_ms', true);
const unexpected = new Rate('unexpected_errors');
const socketConnectErrors = new Rate('socket_connect_errors');
const requests = new Counter('requests');
const completed = new Counter('business_completed');
const observed = new Trend('business_ms', true);
const inTime = new Rate('business_in_time');
const active = new Counter('active_iterations');
const reasonCounts = new Counter('request_failures');
const failureReasons = ['transport', '4xx', '5xx', 'unexpected_status', 'invalid_response'];
const businessKinds = [
  'freshness',
  'wss',
  'fallback',
  'creative',
  ...sizes.map((size) => `creative_${size}`),
  ...sizes.flatMap((size) => [`upload_${size}`, `download_${size}`]),
];
const thresholds = {};
for (const op of operations) {
  thresholds[`requests{op:${op}}`] = ['count>=0'];
  thresholds[`request_ms{op:${op}}`] = ['max>=0'];
  thresholds[`unexpected_errors{op:${op}}`] = ['rate>=0'];
  for (const reason of failureReasons)
    thresholds[`request_failures{op:${op},reason:${reason}}`] = ['count>=0'];
}
for (const phase of new Set(stages.map((stage) => stage.phase || 'ramp'))) {
  thresholds[`unexpected_errors{phase:${phase}}`] = ['rate>=0'];
  thresholds[`requests{phase:${phase}}`] = ['count>=0'];
  for (const op of operations) {
    thresholds[`request_ms{op:${op},phase:${phase}}`] = ['max>=0'];
    thresholds[`requests{op:${op},phase:${phase}}`] = ['count>=0'];
  }
  for (const op of ['listing_view', 'order_create', ...businessKinds]) {
    thresholds[`business_completed{kind:${op},phase:${phase}}`] = ['count>=0'];
    if (businessKinds.includes(op)) {
      thresholds[`business_ms{kind:${op},phase:${phase}}`] = ['max>=0'];
      thresholds[`business_in_time{kind:${op},phase:${phase}}`] = ['rate>=0'];
    }
  }
}
if (['local', 'peak', 'acceptance'].includes(profile)) {
  for (const phase of ['normal', 'peak']) {
    const target = phase === 'normal' ? 100 : 200;
    for (let id = 1; id <= target; id++) {
      thresholds[`active_iterations{phase:${phase},slot:${id}}`] = ['count>=0'];
    }
  }
}
for (const kind of businessKinds) {
  thresholds[`business_completed{kind:${kind}}`] = ['count>=0'];
  thresholds[`business_ms{kind:${kind}}`] = ['max>=0'];
  thresholds[`business_in_time{kind:${kind}}`] = ['rate>=0'];
}
export const options = {
  scenarios:
    profile === 'accelerated'
      ? {
          campaign: {
            executor: 'shared-iterations',
            vus: 25,
            iterations: 1000,
            maxDuration: '30m',
          },
        }
      : profile === 'orders'
        ? { campaign: { executor: 'constant-vus', vus: 100, duration: '24h' } }
        : profile === 'smoke'
          ? { campaign: { executor: 'constant-vus', vus: 2, duration: '1m' } }
          : {
              campaign: {
                executor: 'ramping-vus',
                startVUs: 2,
                stages: stages.map(({ seconds, target }) => ({ duration: `${seconds}s`, target })),
                gracefulRampDown: '0s',
              },
            },
  thresholds,
  systemTags: ['name', 'method', 'status', 'scenario'],
  summaryTrendStats: ['avg', 'med', 'p(90)', 'p(95)', 'p(99)', 'max', 'count'],
  setupTimeout: '30s',
};

let phase;
let phaseAge;
let lastFileWindow;
let lastDeliveryWindow;
let owner;
let customer;
let primary;
let latestOrder;
let turns = 0;
let lastOrderSlot = -1;
function currentPhase() {
  let elapsed = (Date.now() - exec.scenario.startTime) / 1000;
  for (const stage of stages) {
    if (elapsed < stage.seconds) {
      phaseAge = elapsed;
      return stage.phase || 'ramp';
    }
    elapsed -= stage.seconds;
  }
  return 'ramp';
}

function request(
  op,
  method,
  url,
  {
    body = null,
    token,
    multipart = false,
    status = 200,
    valid = () => true,
    binary = false,
    form = false,
  } = {},
) {
  const headers = {};
  if (token) headers.Authorization = `Bearer ${token}`;
  if (body && !multipart && !form) headers['Content-Type'] = 'application/json';
  const start = Date.now();
  const response = http.request(
    method,
    url,
    body && !multipart && !form ? JSON.stringify(body) : body,
    {
      headers,
      redirects: 0,
      timeout: '20s',
      tags: { name: op },
      responseType: binary ? 'binary' : 'text',
    },
  );
  const tags = { op, phase };
  requests.add(1, tags);
  requestTime.add(Date.now() - start, tags);
  let value;
  try {
    if (response.status === status) value = valid(response);
  } catch (_) {
    // Never emit response bodies or URLs in diagnostics.
  }
  unexpected.add(!value, tags);
  if (!value) {
    const code = response.status;
    const reason =
      code === 0
        ? 'transport'
        : code === status
          ? 'invalid_response'
          : code >= 500
            ? '5xx'
            : code >= 400
              ? '4xx'
              : 'unexpected_status';
    reasonCounts.add(1, { op, reason });
  }
  return value || null;
}

const api = (op, method, path, params = {}) =>
  request(op, method, `${origin}/api/v1${path}`, params);
const json = (response) => response.json();
const id = (response) => response.json('id');
function business(kind, elapsed, ok, limit) {
  completed.add(ok ? 1 : 0, { kind, phase });
  observed.add(elapsed, { kind, phase });
  inTime.add(Boolean(ok) && elapsed <= limit, { kind, phase });
}

function session(email, previous) {
  if (previous && Date.now() < previous.until) return previous;
  const value = previous
    ? api('refresh', 'POST', '/auth/refresh', {
        body: { refresh_token: previous.refresh_token, token_delivery: 'body' },
        valid: json,
      })
    : api('sign_in', 'POST', '/auth/sign-in', {
        body: { email, password, token_delivery: 'body' },
        valid: json,
      });
  return value?.access_token && { ...value, until: Date.now() + (value.expires_in - 30) * 1000 };
}

function register() {
  const sequence = exec.vu.idInTest;
  const email = `load-${runId}-${sequence}@example.com`;
  api('register', 'POST', '/accounts', {
    body: {
      email,
      password,
      role: 'customer',
      display_name: 'Synthetic registration',
      phone: `+3801${runId}${String(sequence).padStart(3, '0')}`,
    },
    status: 201,
    valid: id,
  });
  const account = session(email);
  if (account) session(email, { ...account, until: 0 });
}

function createOrder(pair, token) {
  const result = api('order_create', 'POST', `/chats/${pair.chat}/orders`, {
    token,
    status: 201,
    valid: id,
    body: {
      details: `ADY046 ${runId} order ${exec.scenario.iterationInTest}`,
      price_uah: '100.00',
    },
  });
  completed.add(result ? 1 : 0, { kind: 'order_create', phase });
  if (result) latestOrder = result;
  return result;
}

function payment(order, token) {
  const result = api('mono_create', 'POST', `/orders/${order}/payment`, {
    token,
    status: 201,
    valid: json,
  });
  const page = result?.page_url;
  if (
    !page ||
    !page.startsWith(`${mock}/pay/mock_`) ||
    !/^\/pay\/mock_[a-f0-9]+$/.test(page.slice(mock.length))
  )
    return;
  request('mono_mock_pay', 'POST', page, {
    body: { action: 'pay', card: '4111111111111111' },
    form: true,
    status: 303,
  });
  api('mono_status', 'GET', `/orders/${order}/payment`, {
    token,
    valid: (res) => ['hold', 'success'].includes(res.json('status')),
  });
}

function history(path, token, op = 'history') {
  return api(op, 'GET', path, {
    token,
    valid: (res) => {
      const messages = res.json();
      return Array.isArray(messages) ? messages : null;
    },
  });
}

function chatDelivery(pair, sender, recipient, wss) {
  const path = `/chats/${pair.chat}/messages`;
  const marker = `Synthetic delivery ${runId}-${exec.vu.idInTest}-${turns}`;
  let began = Date.now();
  let message;
  let visible = false;
  const send = () => {
    began = Date.now();
    message = api('message_send', 'POST', path, {
      token: sender,
      status: 201,
      valid: id,
      body: { text: marker },
    });
  };
  if (wss) {
    let connected = false;
    const response = ws.connect(
      `${origin.replace('https:', 'wss:')}/socket.io/?EIO=4&transport=websocket`,
      { headers: { Origin: origin }, tags: { name: 'socket_io' }, timeout: '10s' },
      (socket) => {
        socket.on('message', (packet) => {
          if (packet.startsWith('0'))
            socket.send(`40${JSON.stringify({ token: recipient, chat_id: pair.chat })}`);
          else if (packet === '2') socket.send('3');
          else if (packet.startsWith('40') && !connected) {
            connected = true;
            send();
            if (!message) socket.close();
          } else if (packet.startsWith('42') && packet.includes('"chat_changed"') && message) {
            visible = Boolean(
              history(path, recipient, 'wss_history')?.some((item) => item.id === message),
            );
            if (visible) socket.close();
          }
        });
        socket.setTimeout(() => socket.close(), 5000);
      },
    );
    socketConnectErrors.add(response?.status !== 101 || !connected, { phase });
  } else {
    send();
    if (message) {
      sleep(4);
      visible = Boolean(
        history(path, recipient, 'fallback_history')?.some((item) => item.id === message),
      );
    }
  }
  business(wss ? 'wss' : 'fallback', Date.now() - began, visible, wss ? 1000 : 5000);
}

async function payload(index) {
  const file = png[index];
  await file.seek(0, SeekMode.Start);
  const bytes = new Uint8Array(sizes[index] * 1024 * 1024);
  let offset = 0;
  while (offset < bytes.length) {
    const read = await file.read(bytes.subarray(offset));
    if (!read) throw new Error('Synthetic PNG is shorter than expected');
    offset += read;
  }
  return bytes.buffer;
}

async function fileTransfer(pair, token, recipient, index) {
  const data = await payload(index);
  const size = sizes[index];
  const path = `/chats/${pair.chat}`;
  const start = Date.now();
  const attachment = api('file_upload', 'POST', `${path}/messages/with-attachments`, {
    token,
    status: 201,
    multipart: true,
    body: { files: http.file(data, 'synthetic.png', 'image/png') },
    valid: (res) => res.json('attachments.0.id'),
  });
  business(`upload_${size}`, Date.now() - start, attachment, 15000);
  if (!attachment) return;
  const downloadStart = Date.now();
  const url = api('file_authorize', 'GET', `${path}/attachments/${attachment}`, {
    token: recipient,
    valid: (res) => {
      const signed = res.json('url');
      return typeof signed === 'string' && signed.startsWith(`${store}/`) ? signed : null;
    },
  });
  const ok =
    url &&
    request('file_download', 'GET', url, {
      binary: true,
      valid: (res) =>
        res.body.byteLength === data.byteLength &&
        crypto.sha256(res.body, 'hex') === crypto.sha256(data, 'hex'),
    });
  business(`download_${size}`, Date.now() - downloadStart, ok, 10000);
}

function freshness(pair, token, observer) {
  const title = `Synthetic placement freshness ${runId}-${exec.vu.idInTest}-${turns}`;
  const start = Date.now();
  const updated = api('listing_update', 'PATCH', `/listings/${pair.listing}`, {
    token,
    body: { title },
    valid: id,
  });
  let found = false;
  while (updated && !found && Date.now() - start <= 5000) {
    found = Boolean(
      api('freshness_poll', 'GET', `/listings?q=${encodeURIComponent(title)}`, {
        token: observer,
        valid: json,
      })?.items?.some((item) => item.id === updated && item.title === title),
    );
    if (!found) sleep(0.2);
  }
  business('freshness', Date.now() - start, found, 5000);
}

async function creative(order, token, index) {
  const file = http.file(await payload(index), 'synthetic.png', 'image/png');
  const start = Date.now();
  let afterSend;
  const accepted = api('creative_upload', 'POST', `/orders/${order}/creatives`, {
    token,
    multipart: true,
    body: { file },
    valid: (res) => {
      afterSend = res.timings.waiting + res.timings.receiving;
      return res.json('accepted') === true && Array.isArray(res.json('report'));
    },
  });
  const elapsed = afterSend ?? Date.now() - start;
  business('creative', elapsed, accepted, 10000);
  business(`creative_${sizes[index]}`, elapsed, accepted, 10000);
}

export function setup() {
  if (
    http.get(`${origin}/api/v1/health`, { redirects: 0, tags: { name: 'preflight' } }).status !==
    200
  ) {
    exec.test.abort('HTTPS health preflight failed');
  }
  if (mock && __ENV.LOAD_MONO_VERIFIED !== 'yes')
    exec.test.abort('Verify backend Mono mock configuration first');
  if (store && __ENV.LOAD_STORE_VERIFIED !== 'yes')
    exec.test.abort('Verify backend SeaweedFS configuration first');
}

export default async function () {
  phase = currentPhase();
  const slot = exec.vu.idInTest - 1;
  if (turns === 0) randomSeed(46000 + slot);
  const pair = pairs[ownersOnly ? slot : Math.floor(slot / 2)];
  const ownerAction = ownersOnly || slot % 2 === 0;
  if (ownerAction) owner = session(pair.provider, owner);
  else customer = session(pair.customer, customer);
  primary = ownerAction ? owner?.access_token : customer?.access_token;
  if (!primary) {
    sleep(2);
    return;
  }
  active.add(1, { phase, slot: String(slot + 1) });
  turns++;
  if (profile === 'accelerated') {
    createOrder(pair, primary);
    sleep(2);
    return;
  }

  const smoke = (profile === 'smoke' || profile === 'local') && turns === 1 && slot < 2;
  const measuredPlateau = ['local', 'peak'].includes(profile) && ['normal', 'peak'].includes(phase);
  const roll = Math.random() * 100;
  const age = (Date.now() - exec.scenario.startTime) / 1000;
  const orderSlot = Math.floor((age - slot * 80) / 8640);
  const volumeOrder = profile === 'orders' && orderSlot >= 0 && orderSlot > lastOrderSlot;
  if (volumeOrder) lastOrderSlot = orderSlot;
  if (smoke || (turns === 10 && slot >= 20 && slot % 20 === 0)) register();
  if (smoke || (!volumeOrder && roll < 35)) {
    request('browse', 'GET', `${origin}/listings`);
    const listing = listings[(slot * 31 + turns) % listings.length];
    const viewed = api('listing_view', 'GET', `/listings/${listing}`, {
      token: primary,
      valid: id,
    });
    completed.add(viewed ? 1 : 0, { kind: 'listing_view', phase });
  }
  if (smoke || (!volumeOrder && roll >= 35 && roll < 60)) {
    api('search', 'GET', '/listings?q=synthetic', { token: primary, valid: json });
    api('filter', 'GET', '/listings?type=offer&price_max=150&delivery_max=10', {
      token: primary,
      valid: json,
    });
  }
  if (smoke || (!volumeOrder && roll >= 60 && roll < 80)) {
    api('chats', 'GET', '/chats', { token: primary, valid: json });
    const path = `/chats/${pair.chat}/messages`;
    history(path, primary);
    if (ownerAction && (smoke || (!measuredPlateau && turns % 5 === 0))) {
      customer = session(pair.customer, customer);
      if (customer) {
        chatDelivery(pair, primary, customer.access_token, true);
        if (smoke || turns % 10 === 0) chatDelivery(pair, primary, customer.access_token, false);
      }
    } else
      api('message_send', 'POST', path, {
        token: primary,
        status: 201,
        valid: id,
        body: { text: 'Synthetic load message' },
      });
  }
  if (ownerAction && (smoke || volumeOrder || (profile !== 'orders' && roll >= 80))) {
    const order = createOrder(pair, primary);
    if (order && (smoke || turns % 13 === 0)) {
      customer = session(pair.customer, customer);
      if (customer) {
        if (store && profile !== 'smoke' && !measuredPlateau)
          await creative(order, customer.access_token, turns % sizes.length);
        if (mock) payment(order, customer.access_token);
      }
    }
  }
  if (smoke || roll >= 80)
    api('order_get', 'GET', latestOrder ? `/orders/${latestOrder}` : '/orders', {
      token: primary,
      valid: json,
    });
  if (ownerAction && (smoke || turns % 29 === 0)) {
    customer = session(pair.customer, customer);
    if (customer) {
      freshness(pair, primary, customer.access_token);
      if (store && profile !== 'smoke' && !measuredPlateau)
        await fileTransfer(pair, primary, customer.access_token, turns % sizes.length);
    }
  }
  if (store && profile === 'smoke' && turns <= sizes.length) {
    customer = session(pair.customer, customer);
    if (customer && slot === 0) await fileTransfer(pair, primary, customer.access_token, turns - 1);
    if (customer && slot === 1) {
      const order = latestOrder || createOrder(pair, primary);
      if (order) await creative(order, customer.access_token, turns - 1);
    }
  }
  if (measuredPlateau && ownerAction) {
    const lane = slot / 2;
    const filePeriod = phase === 'peak' ? 58 : 68;
    const fileRound = Math.floor((phaseAge - ((lane * 17) % filePeriod)) / filePeriod);
    const deliveryRound = Math.floor((phaseAge - ((lane * 11 + 20) % 60)) / 60);
    const fileWindow = `${phase}:${fileRound}`;
    const deliveryWindow = `${phase}:${deliveryRound}`;
    if (store && fileRound >= 0 && lastFileWindow !== fileWindow) {
      lastFileWindow = fileWindow;
      customer = session(pair.customer, customer);
      if (customer) {
        const index = (lane + fileRound) % sizes.length;
        await fileTransfer(pair, primary, customer.access_token, index);
        const order = latestOrder || createOrder(pair, primary);
        if (order) await creative(order, customer.access_token, index);
      }
    } else if (deliveryRound >= 0 && lastDeliveryWindow !== deliveryWindow) {
      lastDeliveryWindow = deliveryWindow;
      customer = session(pair.customer, customer);
      if (customer)
        chatDelivery(pair, primary, customer.access_token, (lane + deliveryRound) % 2 === 0);
    }
  }
  sleep(2 + Math.random() * 8);
}

export function handleSummary(data) {
  return report(data, {
    profile,
    counts: fixtureCounts,
    operations,
    core,
    businessKinds,
    phases: [...new Set(stages.map((stage) => stage.phase || 'ramp'))],
    environment: __ENV.LOAD_ENVIRONMENT || 'unspecified',
    storeEnabled: Boolean(store),
    mockEnabled: Boolean(mock),
    failureReasons,
  });
}
