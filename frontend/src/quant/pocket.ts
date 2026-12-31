import { listenFor, phone } from '../phone/phone';

/** QUANT's calculations inside the Android app. The app has no SciPy of its own, so they run here in a worker of the browser, with Python compiled for it.
 * The app says when it starts and stops (backend/skills/quant/in_page.py); this only passes the messages on. Stopping it gives its memory back. */
let worker: Worker | null = null;
const tell = (message: object) => phone!.post(`{"quant":${JSON.stringify(message)}}`);

function stop() {
  worker?.terminate();
  worker = null;
}

function start() {
  stop();
  const own = (worker = new Worker(new URL('./pocket.worker.ts', import.meta.url), { type: 'module' }));
  const failed = (why: string) => {
    if (worker !== own) return;
    stop();
    console.error(`QUANT stopped: ${why}`);
    tell({ stopped: /memory/i.test(why) ? "There isn't enough free memory for that. Close other apps, or use a shorter period." : "QUANT's calculations stopped. Try again. If it stays like this, update Android System WebView in the Play Store." });
  };
  own.onmessage = ({ data }: MessageEvent<{ line?: string; failed?: string }>) => (data.failed ? failed(data.failed) : worker === own && tell({ line: data.line }));
  own.onerror = (event) => failed(event.message || 'it could not be loaded');
  own.postMessage({ base: new URL('calc/', document.baseURI).href });
}

/** Called once, when QUANT's page is loaded in the app. */
export function offerWorker() {
  listenFor<{ do: 'start' | 'stop' | 'ask'; line?: string }>('quant', (m) => {
    if (m.do === 'start') start();
    else if (m.do === 'stop') stop();
    else worker?.postMessage({ line: m.line });
  });
}
