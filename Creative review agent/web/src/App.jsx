import React, { useCallback, useEffect, useRef, useState } from "react";
import { api } from "./api.js";
import Chat from "./Chat.jsx";
import Desk from "./Desk.jsx";

const REMEMBER = "creative-review-session";
const remember = (id) => { try { localStorage.setItem(REMEMBER, id); } catch { /* storage is optional */ } };
const recall = () => { try { return localStorage.getItem(REMEMBER); } catch { return null; } };

export default function App() {
  const [info, setInfo] = useState(null);
  const [session, setSession] = useState(null);
  const [locked, setLocked] = useState(false);
  const [error, setError] = useState("");
  const [sending, setSending] = useState(false);
  const [version, setVersion] = useState(1);
  const [focus, setFocus] = useState(null);
  const [past, setPast] = useState(null);
  const [dragging, setDragging] = useState(false);
  const current = useRef(null);
  current.current = session;

  const accept = useCallback((next) => {
    if (!current.current || current.current.id !== next.id || next.versions.length !== current.current.versions.length) {
      setVersion(Math.max(next.versions.length, 1));
      setFocus(null);
    }
    current.current = next;
    setSession(next);
    remember(next.id);
  }, []);

  const boot = useCallback(async () => {
    try {
      setInfo(await api.info());
      const saved = recall();
      accept(saved ? await api.read(saved).catch(() => api.create()) : await api.create());
      setLocked(false);
    } catch (e) {
      if (e.status === 401) setLocked(true);
      else setError(e.message);
    }
  }, [accept]);

  useEffect(() => { boot(); }, [boot]);

  // follow a review while it runs
  useEffect(() => {
    if (!session?.busy) return undefined;
    const timer = setTimeout(() => api.read(session.id).then(accept).catch((e) => {
      setError(e.message);
      setSession((s) => ({ ...s }));
    }), 700);
    return () => clearTimeout(timer);
  }, [session, accept]);

  const act = useCallback(async (work) => {
    setError("");
    setSending(true);
    try {
      accept(await work(current.current.id));
    } catch (e) {
      if (e.status === 401) setLocked(true);
      setError(e.message);
    } finally {
      setSending(false);
    }
  }, [accept]);

  const send = useCallback((text) => act((id) => api.send(id, text)), [act]);
  const upload = useCallback((file) => {
    if (current.current?.busy) return;
    const limit = info?.max_mb ?? 25;
    if (file.size > limit * 1024 * 1024) setError(`That file is over the ${limit} MB limit.`);
    else act((id) => api.upload(id, file));
  }, [act, info]);

  useEffect(() => {
    const paste = (e) => { const f = e.clipboardData?.files?.[0]; if (f) upload(f); };
    window.addEventListener("paste", paste);
    return () => window.removeEventListener("paste", paste);
  }, [upload]);

  if (locked) return <Lock onDone={boot} />;

  const openHistory = async () => {
    if (past) return setPast(null);
    try { setPast(await api.history(session?.client)); } catch (e) { setError(e.message); }
  };

  return (
    <div className={`app ${dragging ? "dragging" : ""}`}
      onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
      onDragLeave={(e) => { if (!e.currentTarget.contains(e.relatedTarget)) setDragging(false); }}
      onDrop={(e) => { e.preventDefault(); setDragging(false); const f = e.dataTransfer.files[0]; if (f) upload(f); }}>
      <header className="top">
        <div className="brand">
          <span className="logo" aria-hidden="true">✓</span>
          <h1>Creative Review Agent</h1>
        </div>
        <div className="tools">
          {info && (
            <span className={`status ${info.ai ? "on" : "off"}`} title={info.model || "No OpenRouter key set"}>
              {info.ai ? "AI review on" : "Measured checks only"}
            </span>
          )}
          {info?.clients.length > 1 && (
            <select aria-label="Client workspace" value={session?.client ?? ""}
              onChange={(e) => { setPast(null); api.create(e.target.value).then(accept).catch((x) => setError(x.message)); }}>
              {info.clients.map((c) => <option key={c.slug} value={c.slug}>{c.name}</option>)}
            </select>
          )}
          <button className="button ghost" onClick={openHistory} aria-expanded={!!past}>History</button>
          <button className="button" onClick={() => { setPast(null); api.create(session?.client).then(accept).catch((e) => setError(e.message)); }}>
            New review
          </button>
        </div>
        {past && (
          <div className="history">
            {past.length === 0 && <p>No reviews yet.</p>}
            {past.map((h) => (
              <button key={h.id} onClick={() => { setPast(null); api.read(h.id).then(accept).catch((e) => setError(e.message)); }}>
                <b>{h.file}</b>
                <span className={`dot ${h.verdict.key}`}>{h.verdict.label}</span>
                <small>{h.when}{h.versions > 1 ? ` · ${h.versions} versions` : ""}</small>
              </button>
            ))}
          </div>
        )}
      </header>

      <main>
        <Chat session={session} sending={sending} error={error} onSend={send} onFile={upload}
          onOpenReview={(v, f) => { setVersion(v); setFocus(f ?? null); document.querySelector(".desk")?.scrollIntoView({ behavior: "smooth" }); }} />
        <Desk session={session} ai={info?.ai ?? true} version={version} setVersion={(v) => { setVersion(v); setFocus(null); }}
          focus={focus} setFocus={setFocus} onFile={upload} onAsk={send}
          onDismiss={(v, n, reason) => act((id) => api.dismiss(id, v, n, reason))} />
      </main>
      {dragging && <div className="dropveil">Drop to review</div>}
    </div>
  );
}

function Lock({ onDone }) {
  const [code, setCode] = useState("");
  const [error, setError] = useState("");
  return (
    <form className="lock" onSubmit={async (e) => {
      e.preventDefault();
      try { await api.login(code); await onDone(); } catch (x) { setError(x.message); }
    }}>
      <h1>Creative Review Agent</h1>
      <label htmlFor="code">Access code</label>
      <input id="code" type="password" autoFocus value={code} onChange={(e) => setCode(e.target.value)} />
      <button className="button" type="submit">Enter</button>
      {error && <p className="error" role="alert">{error}</p>}
    </form>
  );
}
