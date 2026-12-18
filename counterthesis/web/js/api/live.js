// Live transport: the real Counterthesis server (API.md).
//
// Requests carry the session cookie. The run stream is Server-Sent Events;
// the browser reconnects on its own and resumes with Last-Event-ID, and the
// `after` cursor covers a stream that is reopened by hand.
import { EVENT_TYPES } from "../contracts.js";
import { ApiError } from "./errors.js";

function filenameFrom(header, fallback) {
  const value = String(header || "");
  const star = /filename\*\s*=\s*(?:UTF-8'')?([^;]+)/i.exec(value);
  if (star) {
    try {
      return decodeURIComponent(star[1].trim().replace(/^"|"$/g, ""));
    } catch (err) {
      /* fall through to the plain form */
    }
  }
  const plain = /filename\s*=\s*"?([^";]+)"?/i.exec(value);
  return plain ? plain[1].trim() : fallback;
}

export function createLiveTransport(config) {
  const base = new URL(`${String(config.apiBase || "/api").replace(/\/+$/, "")}/`, document.baseURI);

  function url(path, query) {
    const target = new URL(String(path).replace(/^\/+/, ""), base);
    for (const [key, value] of Object.entries(query || {})) {
      if (value !== undefined && value !== null && value !== "") target.searchParams.set(key, String(value));
    }
    return target;
  }

  async function send(method, path, { query, body, signal } = {}) {
    const init = { method, credentials: "include", headers: { Accept: "application/json" }, signal };
    if (body !== undefined) {
      init.headers["Content-Type"] = "application/json";
      init.body = JSON.stringify(body);
    }
    try {
      return await fetch(url(path, query), init);
    } catch (err) {
      if (err && err.name === "AbortError") throw err;
      throw new ApiError({ status: 0 });
    }
  }

  async function failure(response) {
    let envelope = null;
    try {
      envelope = await response.json();
    } catch (err) {
      envelope = null;
    }
    const error = (envelope && envelope.error) || {};
    return new ApiError({
      status: response.status,
      code: error.code,
      message: error.message,
      field: error.field ?? null,
      feature: error.feature ?? (envelope && envelope.feature) ?? null,
    });
  }

  async function request(method, path, options = {}) {
    const response = await send(method, path, options);
    if (!response.ok) throw await failure(response);
    if (response.status === 204) return null;
    const text = await response.text();
    if (!text) return null;
    try {
      return JSON.parse(text);
    } catch (err) {
      throw new ApiError({ status: 500, message: "The server sent an answer this app could not read. Reload the page; if it keeps happening, check that the app and the server are the same version." });
    }
  }

  async function download(path, { query, fallbackName = "counterthesis-export" } = {}) {
    const response = await send("GET", path, { query });
    if (!response.ok) throw await failure(response);
    return {
      blob: await response.blob(),
      filename: filenameFrom(response.headers.get("Content-Disposition"), fallbackName),
    };
  }

  // onState values: "connecting", "open", "reconnecting" (the browser is
  // retrying by itself), "fatal" (the server refused; the caller decides what
  // to do next) and "ended" (the done event arrived).
  function stream(runId, { after = 0, onEvent, onState = () => {} }) {
    let closed = false;
    let lastSeq = Number(after) || 0;
    const source = new EventSource(url(`/runs/${encodeURIComponent(runId)}/events`, { after: lastSeq }), { withCredentials: true });
    onState("connecting");

    const close = () => {
      closed = true;
      source.close();
    };
    const handle = (message) => {
      if (closed) return;
      let ev;
      try {
        ev = JSON.parse(message.data);
      } catch (err) {
        return;
      }
      if (!ev || typeof ev !== "object") return;
      if (typeof ev.seq === "number") {
        if (ev.seq <= lastSeq) return;
        lastSeq = ev.seq;
      }
      onEvent(ev);
      if (ev.type === "done" && !closed) {
        close();
        onState("ended");
      }
    };

    source.onopen = () => {
      if (!closed) onState("open");
    };
    for (const type of EVENT_TYPES) source.addEventListener(type, handle);
    source.onmessage = handle;
    source.onerror = () => {
      if (closed) return;
      if (source.readyState === EventSource.CLOSED) {
        close();
        onState("fatal");
      } else {
        onState("reconnecting");
      }
    };
    return { close };
  }

  return { mode: "live", request, download, stream };
}
