const path = require('node:path');

function isAppUrl(value, origin) {
  try { const u=new URL(value); return u.origin===origin&&!u.username&&!u.password; } catch { return false; }
}
function externalUrl(value) {
  try { const u=new URL(value); return ['https:','http:'].includes(u.protocol)&&!u.username&&!u.password; } catch { return false; }
}
function resolveBackend(resources) { return path.join(resources, 'backend', 'echotrace-backend.exe'); }
function parseReady(line) {
  try { const value=JSON.parse(line); return value.event==='ready'&&Number.isInteger(value.port)&&value.port>0&&value.port<=65535?value:null; } catch { return null; }
}
module.exports={isAppUrl,externalUrl,resolveBackend,parseReady};
