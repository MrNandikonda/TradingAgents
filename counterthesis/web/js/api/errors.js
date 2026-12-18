// One error type for everything the API client can throw.
//
// The server's envelope is {"error": {"code", "message", "field"}} with a
// matching HTTP status (API.md). `status` 0 means the request never got an
// answer. `field` names the input a validation error belongs to, so a form can
// put the message next to it.

const FALLBACK = {
  0: "Could not reach the Counterthesis server. Check that it is still running, then try again.",
  400: "The server did not accept that input.",
  401: "Sign in to continue.",
  402: "This needs a Pro licence or an active trial.",
  403: "The server refused this request. Reload the page and try again.",
  404: "That was not found. It may have been deleted.",
  409: "That is no longer possible because the state has changed. Reload to see where things stand.",
  429: "Too many requests. Wait a moment, then try again.",
  500: "The server hit an unexpected problem. Its log has the details. Try again.",
};

const CODE_FOR_STATUS = {
  0: "network_error",
  400: "validation_error",
  401: "auth_required",
  402: "pro_required",
  403: "forbidden",
  404: "not_found",
  409: "conflict",
  429: "rate_limited",
};

export class ApiError extends Error {
  constructor({ status = 0, code, message, field = null, feature = null } = {}) {
    super(message || FALLBACK[status] || FALLBACK[status >= 500 ? 500 : 400]);
    this.name = "ApiError";
    this.status = status;
    this.code = code || CODE_FOR_STATUS[status] || "internal_error";
    this.field = field;
    this.feature = feature;
  }
}

/** Static mode answers every write with this. `next` says what to do instead. */
export function readOnlyDemo(next = "Nothing was changed.", field = null) {
  return new ApiError({
    status: 403,
    code: "read_only_demo",
    message: `This is a read-only demo. ${next}`,
    field,
  });
}

export function isAbort(err) {
  return Boolean(err && err.name === "AbortError");
}
