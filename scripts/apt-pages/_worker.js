const POOL_KEY_RE =
  /^pool\/main\/[a-z0-9]\/[a-z0-9][a-z0-9.+-]*\/[A-Za-z0-9][A-Za-z0-9.+~_-]*\.deb$/;

const SECURITY_HEADERS = {
  "Strict-Transport-Security": "max-age=31536000; includeSubDomains",
  "X-Content-Type-Options": "nosniff",
  "Referrer-Policy": "strict-origin-when-cross-origin",
  "X-Nido-Pool-Origin": "r2",
};

function withSecurityHeaders(extra = {}) {
  return new Headers({ ...SECURITY_HEADERS, ...extra });
}

function applyObjectHeaders(headers, obj) {
  if (typeof obj.writeHttpMetadata === "function") {
    obj.writeHttpMetadata(headers);
  }
  if (!headers.get("Content-Type")) {
    headers.set("Content-Type", "application/vnd.debian.binary-package");
  }
  headers.set("Cache-Control", "public, max-age=31536000, immutable");
  headers.set("Accept-Ranges", "bytes");
  if (obj.httpEtag) {
    headers.set("ETag", obj.httpEtag);
  }
  if (obj.uploaded instanceof Date) {
    headers.set("Last-Modified", obj.uploaded.toUTCString());
  }
  for (const [k, v] of Object.entries(SECURITY_HEADERS)) {
    headers.set(k, v);
  }
}

function normalizeEtag(raw) {
  return raw.trim().replace(/^W\//i, "");
}

function etagMatches(ifNoneMatch, httpEtag) {
  if (!ifNoneMatch || !httpEtag) return false;
  const target = normalizeEtag(httpEtag);
  for (const part of ifNoneMatch.split(",")) {
    const token = part.trim();
    if (token === "*" || normalizeEtag(token) === target) {
      return true;
    }
  }
  return false;
}

function resolveRangeBounds(rangeObj, totalSize) {
  if (!rangeObj || totalSize <= 0) return null;
  let start;
  let end;
  if (typeof rangeObj.suffix === "number") {
    if (rangeObj.suffix <= 0) return null;
    start = Math.max(0, totalSize - rangeObj.suffix);
    end = totalSize - 1;
  } else if (typeof rangeObj.offset === "number") {
    start = rangeObj.offset;
    if (typeof rangeObj.length === "number") {
      if (rangeObj.length <= 0) return null;
      end = Math.min(totalSize - 1, start + rangeObj.length - 1);
    } else {
      end = totalSize - 1;
    }
  } else {
    return null;
  }
  if (start < 0 || start >= totalSize || end < start) {
    return null;
  }
  return { start, end };
}

export default {
  async fetch(request, env) {
    if (request.method !== "GET" && request.method !== "HEAD") {
      return new Response("Method Not Allowed\n", {
        status: 405,
        headers: withSecurityHeaders({ Allow: "GET, HEAD" }),
      });
    }

    const url = new URL(request.url);
    const rawPath = url.pathname;
    if (
      /%2e|%2f|%5c/i.test(rawPath) ||
      rawPath.includes("..") ||
      rawPath.includes("//")
    ) {
      return new Response("Not Found\n", {
        status: 404,
        headers: withSecurityHeaders(),
      });
    }

    let key;
    try {
      key = decodeURIComponent(rawPath.slice(1));
    } catch {
      return new Response("Bad Request\n", {
        status: 400,
        headers: withSecurityHeaders(),
      });
    }

    if (!POOL_KEY_RE.test(key)) {
      return new Response("Not Found\n", {
        status: 404,
        headers: withSecurityHeaders(),
      });
    }

    if (!env || !env.APT_POOL) {
      console.error(JSON.stringify({ event: "apt_pool_missing_binding", key }));
      return new Response("Service Unavailable\n", {
        status: 503,
        headers: withSecurityHeaders(),
      });
    }

    if (request.method === "HEAD") {
      const head = await env.APT_POOL.head(key);
      if (!head) {
        return new Response(null, {
          status: 404,
          headers: withSecurityHeaders(),
        });
      }
      const headers = new Headers();
      applyObjectHeaders(headers, head);
      if (etagMatches(request.headers.get("if-none-match"), head.httpEtag)) {
        return new Response(null, { status: 304, headers });
      }
      headers.set("Content-Length", String(head.size));
      return new Response(null, { status: 200, headers });
    }

    let object;
    try {
      object = await env.APT_POOL.get(key, {
        range: request.headers,
        onlyIf: request.headers,
      });
    } catch (err) {
      if (request.headers.has("range")) {
        const head = await env.APT_POOL.head(key);
        if (head) {
          return new Response("Range Not Satisfiable\n", {
            status: 416,
            headers: withSecurityHeaders({
              "Accept-Ranges": "bytes",
              "Content-Range": `bytes */${head.size}`,
            }),
          });
        }
      }
      console.error(
        JSON.stringify({
          event: "apt_pool_get_error",
          key,
          message: String(err),
        })
      );
      return new Response("Bad Gateway\n", {
        status: 502,
        headers: withSecurityHeaders(),
      });
    }

    if (object === null) {
      return new Response("Not Found\n", {
        status: 404,
        headers: withSecurityHeaders(),
      });
    }

    const headers = new Headers();
    applyObjectHeaders(headers, object);

    if (!("body" in object)) {
      const isNotModified =
        request.headers.has("if-none-match") ||
        request.headers.has("if-modified-since");
      return new Response(null, {
        status: isNotModified ? 304 : 412,
        headers,
      });
    }

    if (request.headers.has("range") && object.range) {
      const bounds = resolveRangeBounds(object.range, object.size);
      if (!bounds) {
        try {
          await object.body?.cancel?.();
        } catch {
          // ignore stream cancel error
        }
        return new Response("Range Not Satisfiable\n", {
          status: 416,
          headers: withSecurityHeaders({
            "Accept-Ranges": "bytes",
            "Content-Range": `bytes */${object.size}`,
          }),
        });
      }
      const { start, end } = bounds;
      headers.set("Content-Range", `bytes ${start}-${end}/${object.size}`);
      headers.set("Content-Length", String(end - start + 1));
      return new Response(object.body, { status: 206, headers });
    }

    headers.set("Content-Length", String(object.size));
    return new Response(object.body, { status: 200, headers });
  },
};
