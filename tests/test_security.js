const assert = require('assert');
const { safeCompareSecret, isSameOriginRequest } = require('../api/_security');
const runWorkflow = require('../api/run-workflow');

function makeResponse() {
  return {
    headers: {},
    statusCode: 200,
    body: null,
    setHeader(name, value) { this.headers[name] = value; },
    status(code) { this.statusCode = code; return this; },
    json(value) { this.body = value; return this; },
  };
}

async function main() {
  assert.strictEqual(safeCompareSecret('pin-123', 'pin-123'), true);
  assert.strictEqual(safeCompareSecret('pin-123', 'pin-124'), false);
  assert.strictEqual(safeCompareSecret('', 'pin-123'), false);
  assert.strictEqual(isSameOriginRequest({ headers: { origin: 'https://app.example.com', host: 'app.example.com' } }), true);
  assert.strictEqual(isSameOriginRequest({ headers: { origin: 'https://evil.example', host: 'app.example.com' } }), false);

  process.env.APPROVE_PIN = 'test-approval-pin';
  process.env.GITHUB_TOKEN = 'server-side-token';
  let calls = 0;
  const previousFetch = global.fetch;
  global.fetch = async (url, options) => {
    calls += 1;
    assert.match(url, /actions\/workflows\/daily\.yml\/dispatches$/);
    assert.strictEqual(options.headers.Authorization, 'Bearer server-side-token');
    return { status: 204 };
  };

  try {
    const badResponse = makeResponse();
    await runWorkflow({
      method: 'POST',
      headers: { origin: 'https://app.example.com', host: 'app.example.com', 'x-forwarded-for': '192.0.2.10' },
      body: { pin: 'wrong-pin', mode: 'send_approved', approved_numbers: 'ALL' },
    }, badResponse);
    assert.strictEqual(badResponse.statusCode, 401);
    assert.strictEqual(calls, 0);

    const goodResponse = makeResponse();
    await runWorkflow({
      method: 'POST',
      headers: { origin: 'https://app.example.com', host: 'app.example.com', 'x-forwarded-for': '192.0.2.11' },
      body: { pin: 'test-approval-pin', mode: 'send_approved', approved_numbers: 'ALL' },
    }, goodResponse);
    assert.strictEqual(goodResponse.statusCode, 202);
    assert.strictEqual(goodResponse.body.ok, true);
    assert.strictEqual(calls, 1);
    assert.strictEqual(JSON.stringify(goodResponse.body).includes('server-side-token'), false);

    const crossOriginResponse = makeResponse();
    await runWorkflow({
      method: 'POST',
      headers: { origin: 'https://evil.example', host: 'app.example.com', 'x-forwarded-for': '192.0.2.12' },
      body: { pin: 'test-approval-pin', mode: 'send_approved', approved_numbers: 'ALL' },
    }, crossOriginResponse);
    assert.strictEqual(crossOriginResponse.statusCode, 403);
    assert.strictEqual(calls, 1);
  } finally {
    global.fetch = previousFetch;
    delete process.env.APPROVE_PIN;
    delete process.env.GITHUB_TOKEN;
  }
  process.stdout.write('Node security/API tests passed.\n');
}

main().catch((error) => {
  process.stderr.write(`${error.stack || error}\n`);
  process.exitCode = 1;
});
