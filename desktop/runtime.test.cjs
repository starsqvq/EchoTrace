const {test} = require('node:test');
const assert = require('node:assert/strict');
const {isAppUrl, externalUrl, resolveBackend, parseReady} = require('./runtime.cjs');

test('only exact backend origin is considered internal', () => {
  const origin = 'http://127.0.0.1:12345';
  assert.equal(isAppUrl(origin + '/#settings', origin), true);
  for (const value of ['http://127.0.0.1:12346', 'http://evil.test', 'file:///C:/secrets', 'javascript:alert(1)', 'http://user@127.0.0.1:12345']) {
    assert.equal(isAppUrl(value, origin), false);
  }
});

test('external navigation only permits ordinary web links', () => {
  assert.equal(externalUrl('https://github.com/starsqvq/EchoTrace'), true);
  for(const value of ['file:///C:/x', 'javascript:alert(1)', 'https://user:pass@example.com', 'ms-settings:']) assert.equal(externalUrl(value), false);
});

test('packaged backend never relies on system Python', () => {
  assert.match(resolveBackend('C:/App/resources'), /backend[\\/]echotrace-backend\.exe$/);
});

test('backend readiness requires bounded integer port', () => {
  assert.equal(parseReady('{"event":"ready","port":12345}').port, 12345);
  for (const value of ['oops', '{}', '{"event":"ready","port":0}', '{"event":"ready","port":"12345"}', '{"event":"ready","port":70000}']) assert.equal(parseReady(value), null);
});
