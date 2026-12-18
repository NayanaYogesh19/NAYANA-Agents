const HEADERS = { "X-Requested-With": "creative-review" };

export class ApiError extends Error {
  constructor(message, status, auth = "") {
    super(message);
    this.status = status;
    this.auth = auth;
  }
}

async function call(path, options = {}) {
  let response;
  try {
    response = await fetch(path, { ...options, headers: { ...HEADERS, ...options.headers } });
  } catch {
    throw new ApiError("I can't reach the server. Is it still running?", 0);
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = typeof data.detail === "string" ? data.detail : "Something went wrong.";
    throw new ApiError(detail, response.status, data.auth || "");
  }
  return data;
}

/** The active account ID travels with every request; the server refuses a conversation it does not own. */
const as = (account) => (account ? { "X-Account-Id": account } : {});

const json = (account, body) => ({
  method: "POST",
  headers: { "Content-Type": "application/json", ...as(account) },
  body: JSON.stringify(body),
});

export const api = {
  info: () => call("/api/info"),
  login: (code) => call("/api/login", json("", { code })),
  logout: () => call("/api/auth/logout", { method: "POST" }),
  create: (account) => call(`/api/session?account=${encodeURIComponent(account)}`, { method: "POST" }),
  read: (id, account) => call(`/api/session/${id}`, { headers: as(account) }),
  send: (id, account, text) => call(`/api/session/${id}/message`, json(account, { text })),
  upload: (id, account, file) => {
    const form = new FormData();
    form.append("file", file);
    return call(`/api/session/${id}/upload`, { method: "POST", body: form, headers: as(account) });
  },
  confirm: (id, account, edits) => call(`/api/session/${id}/rules`, json(account, edits)),
  answer: (id, account, version, number, keep, change) =>
    call(`/api/session/${id}/answer`, json(account, { version, number, keep, change })),
  wording: (id, account, version, changes) => call(`/api/session/${id}/wording`, json(account, { version, changes })),
  website: (id, account, version, there) => call(`/api/session/${id}/website`, json(account, { version, there })),
  dismiss: (id, account, version, number, reason) =>
    call(`/api/session/${id}/dismiss`, json(account, { version, number, reason })),
  rules: (account) => call(`/api/accounts/${encodeURIComponent(account)}/rules`),
  examples: (account) => call(`/api/accounts/${encodeURIComponent(account)}/examples`),
  removeExample: (account, id) =>
    call(`/api/accounts/${encodeURIComponent(account)}/examples/${encodeURIComponent(id)}`, { method: "DELETE" }),
  restoreExamples: (account) => call(`/api/accounts/${encodeURIComponent(account)}/examples/restore`, { method: "POST" }),
  history: (account) => call(`/api/history?account=${encodeURIComponent(account)}`),
};
