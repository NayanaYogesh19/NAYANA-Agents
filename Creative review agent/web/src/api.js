const HEADERS = { "X-Requested-With": "creative-review" };

export class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.status = status;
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
    throw new ApiError(detail, response.status);
  }
  return data;
}

const json = (body) => ({
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

export const api = {
  info: () => call("/api/info"),
  login: (code) => call("/api/login", json({ code })),
  create: (client = "") => call(`/api/session?client=${encodeURIComponent(client)}`, { method: "POST" }),
  read: (id) => call(`/api/session/${id}`),
  send: (id, text) => call(`/api/session/${id}/message`, json({ text })),
  upload: (id, file) => {
    const form = new FormData();
    form.append("file", file);
    return call(`/api/session/${id}/upload`, { method: "POST", body: form });
  },
  dismiss: (id, version, number, reason) => call(`/api/session/${id}/dismiss`, json({ version, number, reason })),
  history: (client = "") => call(`/api/history?client=${encodeURIComponent(client)}`),
};
