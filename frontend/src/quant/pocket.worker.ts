/** Python in the browser's worker (Pyodide). android/prepare.py puts Python, its packages and QUANT's own code in the folder `calc` of the app. */
type Python = {
  FS: { mkdirTree(path: string): void; mount(kind: unknown, options: object, path: string): void; syncfs(fromDisk: boolean, done: (error: unknown) => void): void; filesystems: { IDBFS: unknown } };
  loadPackage(names: string[], options?: object): Promise<unknown>;
  unpackArchive(data: ArrayBuffer, format: string, options?: object): void;
  pyimport(name: string): { start(folder: string, send: (line: string) => void, get: (url: string) => unknown): void; take(line: string): string };
};
type Asked = { base?: string; line?: string };

const FOLDER = '/quant';
const NEEDS: Record<string, string[]> = { statsmodels: ['statsmodels'], arch: ['statsmodels', 'arch'], duckdb: ['duckdb'] };
const page = self as unknown as { postMessage(message: object): void; onmessage: ((event: MessageEvent<Asked>) => void) | null };
const send = (line: string) => page.postMessage({ line });
let python: Python;
let desk: ReturnType<Python['pyimport']>;

/** Python can't wait here, so this blocks the worker, which is what a worker is for. The app reads the address and only allows the price providers. */
function get(url: string) {
  const request = new XMLHttpRequest();
  request.open('GET', `/outside?url=${encodeURIComponent(url)}`, false);
  request.responseType = 'arraybuffer';
  try {
    request.send();
  } catch {
    return [599, new Uint8Array()];
  }
  return [Number(request.getResponseHeader('X-Status') ?? 500), new Uint8Array(request.response as ArrayBuffer)];
}

const sync = (fromDisk: boolean) => new Promise<void>((done, failed) => python.FS.syncfs(fromDisk, (error) => (error ? failed(error) : done())));
const load = (names: string[]) => python.loadPackage(names, { messageCallback: () => {}, checkIntegrity: false });

async function start(base: string) {
  const { loadPyodide } = (await import(/* @vite-ignore */ `${base}pyodide.js`)) as { loadPyodide(options: object): Promise<Python> };
  python = await loadPyodide({ indexURL: base, lockFileURL: `${base}packages.json`, stdout: () => {}, stderr: (text: string) => console.warn(text) });
  await load(['numpy', 'pandas', 'scipy', 'tzdata']);
  python.unpackArchive(await (await fetch(`${base}quant.zip`)).arrayBuffer(), 'zip', { extractDir: '/home/pyodide' });
  python.FS.mkdirTree(FOLDER);
  python.FS.mount(python.FS.filesystems.IDBFS, {}, FOLDER);
  await sync(true);
  desk = python.pyimport('backend.skills.quant.pocket');
  desk.start(FOLDER, send, get);
  send('{"id":0,"ok":true,"result":{}}');
}

async function answer(line: string) {
  let more: string;
  while ((more = desk.take(line))) await load(NEEDS[more]);
  await sync(false); // the files are in memory until then
}

let turn = Promise.resolve();
page.onmessage = ({ data }) => {
  turn = turn.then(() => (data.base ? start(data.base) : answer(data.line!))).catch((error: unknown) => page.postMessage({ failed: String(error).slice(-600) || 'unknown' }));
};
