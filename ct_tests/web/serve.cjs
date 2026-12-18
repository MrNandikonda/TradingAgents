#!/usr/bin/env node
// A tiny static server for counterthesis/web/, used by the browser tests and
// handy for a quick look at the app without the Python server.
//
//   node ct_tests/web/serve.cjs                 # static demo on http://127.0.0.1:8099/
//   node ct_tests/web/serve.cjs --port 9000 --mode live --api http://127.0.0.1:8765
//
// It sends the same Content-Security-Policy as the real server, so anything
// the policy forbids shows up as a console error in the browser.
//
// From a test:
//   const { startServer } = require("./serve.cjs");
//   const server = await startServer({ config: { mode: "static" }, prefix: "/app" });
//   ... server.url ... await server.close();
"use strict";

const fs = require("fs");
const http = require("http");
const path = require("path");

const WEB_ROOT = path.resolve(__dirname, "..", "..", "counterthesis", "web");

const CSP =
  "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; " +
  "font-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'none'; " +
  "form-action 'self'; frame-ancestors 'none'";

const TYPES = {
  ".html": "text/html; charset=utf-8",
  ".js": "text/javascript; charset=utf-8",
  ".mjs": "text/javascript; charset=utf-8",
  ".css": "text/css; charset=utf-8",
  ".json": "application/json; charset=utf-8",
  ".svg": "image/svg+xml",
  ".woff2": "font/woff2",
  ".txt": "text/plain; charset=utf-8",
  ".md": "text/markdown; charset=utf-8",
};

function configModule(config) {
  return `// Written by ct_tests/web/serve.cjs for this test run.\nexport default ${JSON.stringify(config, null, 2)};\n`;
}

/**
 * Start the server.
 *   root      directory to serve (default counterthesis/web)
 *   port      0 picks a free port
 *   prefix    serve the app under this path ("/app") to prove relative URLs work
 *   config    object served as config.js instead of the file on disk
 *   handler   (req, res, url) => true when it answered; runs before static files
 *             (used to mock /api in tests)
 *   proxy     origin of a real API server; /api/* is forwarded to it
 */
function startServer({ root = WEB_ROOT, port = 0, prefix = "", config = null, handler = null, proxy = null } = {}) {
  const base = prefix.replace(/\/+$/, "");
  const requests = [];

  const server = http.createServer((req, res) => {
    const url = new URL(req.url, "http://localhost");
    requests.push(`${req.method} ${url.pathname}`);
    res.setHeader("Content-Security-Policy", CSP);
    res.setHeader("X-Content-Type-Options", "nosniff");
    res.setHeader("Cache-Control", "no-store");

    if (handler && handler(req, res, url) === true) return;

    if (proxy && url.pathname.startsWith("/api/")) {
      const target = new URL(url.pathname + url.search, proxy);
      const headers = { ...req.headers, host: target.host };
      if (headers.origin) headers.origin = target.origin;
      const upstream = http.request(target, { method: req.method, headers }, (answer) => {
        res.writeHead(answer.statusCode, answer.headers);
        answer.pipe(res);
      });
      upstream.on("error", () => {
        res.writeHead(502, { "Content-Type": "application/json" });
        res.end(JSON.stringify({ error: { code: "internal_error", message: "The API server is not reachable." } }));
      });
      req.pipe(upstream);
      return;
    }

    let pathname = decodeURIComponent(url.pathname);
    if (base) {
      if (pathname === base) {
        res.writeHead(301, { Location: `${base}/` });
        res.end();
        return;
      }
      if (!pathname.startsWith(`${base}/`)) {
        res.writeHead(404, { "Content-Type": "text/plain; charset=utf-8" });
        res.end("Not found");
        return;
      }
      pathname = pathname.slice(base.length);
    }
    if (pathname.endsWith("/")) pathname += "index.html";

    if (config && pathname === "/config.js") {
      res.writeHead(200, { "Content-Type": TYPES[".js"] });
      res.end(configModule(config));
      return;
    }

    const file = path.join(root, path.normalize(pathname));
    if (!file.startsWith(root + path.sep)) {
      res.writeHead(403, { "Content-Type": "text/plain; charset=utf-8" });
      res.end("Forbidden");
      return;
    }
    fs.readFile(file, (err, body) => {
      if (err) {
        res.writeHead(404, { "Content-Type": "text/plain; charset=utf-8" });
        res.end("Not found");
        return;
      }
      res.writeHead(200, { "Content-Type": TYPES[path.extname(file)] || "application/octet-stream" });
      res.end(body);
    });
  });

  const sockets = new Set();
  server.on("connection", (socket) => {
    sockets.add(socket);
    socket.on("close", () => sockets.delete(socket));
  });

  return new Promise((resolve, reject) => {
    server.once("error", reject);
    server.listen(port, "127.0.0.1", () => {
      const address = server.address();
      resolve({
        url: `http://127.0.0.1:${address.port}${base}/`,
        port: address.port,
        requests,
        close: () =>
          new Promise((done) => {
            for (const socket of sockets) socket.destroy();
            server.close(() => done());
          }),
      });
    });
  });
}

module.exports = { startServer, WEB_ROOT, CSP };

if (require.main === module) {
  const args = process.argv.slice(2);
  const value = (name, fallback) => {
    const index = args.indexOf(`--${name}`);
    return index !== -1 && args[index + 1] ? args[index + 1] : fallback;
  };
  const mode = value("mode", "static");
  const api = value("api", null);
  startServer({
    port: Number(value("port", 8099)),
    prefix: value("prefix", ""),
    config: { mode, apiBase: "/api" },
    proxy: mode === "live" ? api || "http://127.0.0.1:8765" : null,
  }).then((server) => {
    console.log(`Counterthesis web (${mode} mode) on ${server.url}`);
  });
}
