// Capture headless iPhone de l'app. usage: node scripts/capture.mjs <url> <out-prefix> <step1-js> [step2-js ...]
// Chaque step = expression JS évaluée, puis capture <out-prefix>-<n>.png. DARK=1 pour le mode sombre.
import { spawn } from 'node:child_process';
import { rmSync, writeFileSync } from 'node:fs';
const [url, out, ...steps] = process.argv.slice(2);
const W = +(process.env.W || 390), H = +(process.env.H || 844);
const profile = '/tmp/atable-chrome-' + process.pid;
const chrome = spawn('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', ['--headless=new', '--remote-debugging-port=9334', `--user-data-dir=${profile}`, '--no-first-run', '--hide-scrollbars', `--window-size=${W},${H}`, 'about:blank'], { stdio: 'ignore' });
const sleep = ms => new Promise(r => setTimeout(r, ms));
try {
  let targets; for (let i = 0; i < 40; i++) { try { targets = await (await fetch('http://127.0.0.1:9334/json')).json(); break; } catch { await sleep(250); } }
  const ws = new WebSocket(targets.find(t => t.type === 'page').webSocketDebuggerUrl); await new Promise(r => (ws.onopen = r));
  let id = 0; const pending = {}; const logs = [];
  ws.onmessage = e => { const m = JSON.parse(e.data); if (m.id && pending[m.id]) { pending[m.id](m); delete pending[m.id]; } if (m.method === 'Runtime.exceptionThrown') logs.push('EXC ' + JSON.stringify(m.params.exceptionDetails.exception?.description || m.params.exceptionDetails.text)); if (m.method === 'Runtime.consoleAPICalled' && m.params.type === 'error') logs.push('ERR ' + m.params.args.map(a => a.value || a.description).join(' ')); };
  const send = (method, params = {}) => new Promise(r => { pending[++id] = r; ws.send(JSON.stringify({ id, method, params })); });
  await send('Runtime.enable');
  await send('Emulation.setDeviceMetricsOverride', { width: W, height: H, deviceScaleFactor: 2, mobile: true });
  await send('Emulation.setTouchEmulationEnabled', { enabled: true });
  if (process.env.DARK) await send('Emulation.setEmulatedMedia', { features: [{ name: 'prefers-color-scheme', value: 'dark' }] });
  await send('Page.enable'); await send('Page.navigate', { url }); await sleep(3500);
  let n = 0;
  for (const s of (steps.length ? steps : ['0'])) {
    const r = await send('Runtime.evaluate', { expression: s, awaitPromise: true, returnByValue: true });
    if (r.result?.result?.value !== undefined && r.result.result.value !== 0) console.log('eval', n, JSON.stringify(r.result.result.value).slice(0, 500));
    await sleep(+(process.env.WAIT || 1800));
    const shot = await send('Page.captureScreenshot', { format: 'png' });
    writeFileSync(`${out}-${++n}.png`, Buffer.from(shot.result.data, 'base64'));
  }
  if (logs.length) console.log(logs.join('\n'));
  ws.close();
} finally { chrome.kill(); await sleep(300); rmSync(profile, { recursive: true, force: true }); }
