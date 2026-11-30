// Serves an assembled release the way Cloudflare Pages serves it, for local previews and the
// browser tests. It reproduces the parts of the Pages asset server (@cloudflare/pages-shared,
// asset-server/handler.ts) that the release depends on: extensionless .html paths and their
// 308 redirects, the nearest 404.html (or the single-page fallback to /index.html when the
// site has none), and _headers rules applied in file order, where `! Name` removes a header
// set by an earlier rule and a repeated header is appended.
import { createReadStream } from 'node:fs';
import { readFile, stat } from 'node:fs/promises';
import { createServer } from 'node:http';
import { extname, resolve } from 'node:path';
import { pathToFileURL } from 'node:url';
import { parseArgs } from 'node:util';
import { localPath } from './release.mjs';

const TYPES = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.mjs': 'text/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.json': 'application/json',
  '.wasm': 'application/wasm',
  '.md': 'text/markdown; charset=utf-8',
  '.txt': 'text/plain; charset=utf-8',
  '.svg': 'image/svg+xml',
  '.png': 'image/png',
  '.ico': 'image/x-icon',
  '.woff2': 'font/woff2',
};
// Pages reads these files as configuration and never serves them.
const CONFIGURATION = new Set(['/_headers', '/_redirects', '/_routes.json', '/_worker.js']);

function ruleRegExp(rule) {
  const escape = (text) => text.replace(/[-/\\^$*+?.()|[\]{}]/g, '\\$&');
  let pattern = rule.split('*').map(escape).join('(?<splat>.*)');
  pattern = pattern.replace(/(?<=^https:\\\/\\\/[^/]*?):([A-Za-z]\w*)(?=\\)/g, '(?<$1>[^/.]+)');
  pattern = pattern.replace(/:([A-Za-z]\w*)/g, '(?<$1>[^/]+)');
  return new RegExp(`^${pattern}$`);
}

export function parseHeaderRules(text) {
  const rules = new Map();
  let current;
  for (const line of text.split('\n')) {
    if (!line.trim() || line.trim().startsWith('#')) continue;
    if (!/^\s/.test(line)) {
      const rule = line.trim();
      if (!rules.has(rule))
        rules.set(rule, {
          crossHost: rule.startsWith('https://'),
          regExp: ruleRegExp(rule),
          set: [],
          unset: [],
        });
      current = rules.get(rule);
      continue;
    }
    if (!current) throw new Error(`_headers: header line before any path: ${line}`);
    const entry = line.trim();
    if (entry.startsWith('!')) current.unset.push(entry.slice(1).trim());
    else {
      const colon = entry.indexOf(':');
      if (colon < 1) throw new Error(`_headers: invalid header line: ${line}`);
      current.set.push([entry.slice(0, colon).trim(), entry.slice(colon + 1).trim()]);
    }
  }
  return [...rules.values()];
}

export function applyHeaderRules(rules, url, headers) {
  const assigned = new Set();
  for (const rule of rules) {
    if (!rule.regExp.test(rule.crossHost ? `https://${url.hostname}${url.pathname}` : url.pathname))
      continue;
    for (const name of rule.unset) headers.delete(name);
    for (const [name, value] of rule.set) {
      if (assigned.has(name.toLowerCase())) headers.append(name, value);
      else {
        headers.set(name, value);
        assigned.add(name.toLowerCase());
      }
    }
  }
}

// Pages keeps a path that is not valid percent-encoding as sent.
function decodedPath(path) {
  try {
    return decodeURIComponent(path);
  } catch (error) {
    if (error instanceof URIError) return path;
    throw error;
  }
}

// `onRequest`, when given, is called with the method, path, query, status, and file or
// redirect location of each request served. `cspReportUri`, when given, is added to every
// Content-Security-Policy as its `report-uri`, so the browser posts each violation there.
export async function startPreview({ dir, host = '127.0.0.1', port = 0, onRequest, cspReportUri }) {
  const root = resolve(dir);
  const rules = parseHeaderRules(await readFile(resolve(root, '_headers'), 'utf8'));
  async function exists(path) {
    if (CONFIGURATION.has(path)) return false;
    let file;
    try {
      file = localPath(root, path.slice(1));
    } catch {
      return false; // localPath rejects a path outside the release; such a request names no asset.
    }
    const info = await stat(file).catch((error) => {
      if (error.code === 'ENOENT' || error.code === 'ENOTDIR') return null;
      throw error;
    });
    return info?.isFile() ?? false;
  }
  const serve = (path) => ({ status: 200, path });
  const redirect = (path) => ({
    status: 308,
    location: path.split('/').map(encodeURIComponent).join('/'),
  });
  async function notFound(pathname) {
    for (let directory = pathname; directory; ) {
      directory = directory.slice(0, directory.lastIndexOf('/'));
      if (await exists(`${directory}/404.html`))
        return { status: 404, path: `${directory}/404.html` };
    }
    return (await exists('/index.html')) ? serve('/index.html') : { status: 404 };
  }
  async function route(pathname) {
    if (pathname.endsWith('/')) {
      if (await exists(`${pathname}index.html`)) return serve(`${pathname}index.html`);
      if (pathname.endsWith('/index/')) return redirect(`/${pathname.slice(1, -'index/'.length)}`);
      if (await exists(pathname.replace(/\/$/, '.html')))
        return redirect(`/${pathname.slice(1, -1)}`);
      return notFound(pathname);
    }
    if (await exists(pathname)) {
      if (!pathname.endsWith('.html')) return serve(pathname);
      const extensionless = pathname.slice(0, -'.html'.length);
      if (extensionless.endsWith('/index')) return redirect(extensionless.replace(/\/index$/, '/'));
      return (await exists(extensionless)) || extensionless === '/'
        ? serve(pathname)
        : redirect(extensionless);
    }
    if (pathname.endsWith('/index')) return redirect(`/${pathname.slice(1, -'index'.length)}`);
    if (await exists(`${pathname}.html`)) return serve(`${pathname}.html`);
    if (await exists(`${pathname}/index.html`)) return redirect(`${pathname}/`);
    return notFound(pathname);
  }
  const server = createServer(async (request, response) => {
    const url = new URL(`http://${request.headers.host}${request.url}`);
    if (!['GET', 'HEAD'].includes(request.method)) {
      onRequest?.({ method: request.method, path: url.pathname, query: url.search, status: 405 });
      response.writeHead(405).end();
      return;
    }
    const result = await route(decodedPath(url.pathname));
    onRequest?.({
      method: request.method,
      path: url.pathname,
      query: url.search,
      status: result.status,
      file: result.path,
      location: result.location,
    });
    const headers = new Headers();
    if (result.location) headers.set('Location', result.location + url.search);
    if (result.path)
      headers.set('Content-Type', TYPES[extname(result.path)] ?? 'application/octet-stream');
    applyHeaderRules(rules, url, headers);
    const policy = headers.get('Content-Security-Policy');
    if (cspReportUri && policy)
      headers.set('Content-Security-Policy', `${policy}; report-uri ${cspReportUri}`);
    if (result.status === 404) {
      headers.delete('Cache-Control');
      headers.append('Cache-Control', 'no-store');
    }
    response.writeHead(result.status, Object.fromEntries(headers));
    if (!result.path || request.method === 'HEAD') {
      response.end();
      return;
    }
    createReadStream(localPath(root, result.path.slice(1))).pipe(response);
  });
  await new Promise((ready) => server.listen(port, host, ready));
  const { port: listening } = server.address();
  return {
    url: `http://${host}:${listening}`,
    close: () =>
      new Promise((done) => {
        server.close(done);
        server.closeAllConnections();
      }),
  };
}

if (import.meta.url === pathToFileURL(process.argv[1] ?? '').href) {
  const { values } = parseArgs({
    options: { dir: { type: 'string' }, port: { type: 'string', default: '8788' } },
  });
  if (!values.dir)
    throw new Error('Usage: node web/deploy/preview.mjs --dir RELEASE_DIRECTORY [--port PORT]');
  const preview = await startPreview({ dir: values.dir, port: Number(values.port) });
  console.log(`Serving ${resolve(values.dir)} at ${preview.url}`);
}
