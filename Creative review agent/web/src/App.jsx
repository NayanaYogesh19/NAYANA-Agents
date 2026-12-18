import React, { useCallback, useEffect, useRef, useState } from "react";
import { api } from "./api.js";
import Chat from "./Chat.jsx";
import Desk from "./Desk.jsx";
import History from "./History.jsx";
import Ask from "./Ask.jsx";
import BrandPanel from "./Panels.jsx";
import Rules from "./Rules.jsx";
import Icon from "./Icon.jsx";

// one remembered conversation per account, so histories never mix
const REMEMBER = "creative-review-accounts";
const load = (key) => { try { return localStorage.getItem(key); } catch { return null; } };
const memory = () => { try { return { sessions: {}, ...JSON.parse(load(REMEMBER)) }; } catch { return { sessions: {} }; } };
const remember = (account, session) => {
  try {
    const m = memory();
    m.last = account;
    if (session) m.sessions[account] = session;
    localStorage.setItem(REMEMBER, JSON.stringify(m));
  } catch { /* storage is optional */ }
};
const forgetChats = () => {
  try { localStorage.setItem(REMEMBER, JSON.stringify({ ...memory(), sessions: {} })); } catch { /* storage is optional */ }
};

export default function App() {
  const [info, setInfo] = useState(null);
  const [account, setAccount] = useState("");
  const [session, setSession] = useState(null);
  const [locked, setLocked] = useState(""); // "" | "code" | "google"
  const [error, setError] = useState("");
  const [sending, setSending] = useState(null); // {id, text} of the request in flight
  const [version, setVersion] = useState(1);
  const [focus, setFocus] = useState(null);
  const [drawer, setDrawer] = useState(false); // brand profile drawer
  const [view, setView] = useState("chat"); // which pane a phone shows
  const [rules, setRules] = useState(false); // the account's rule list popup
  const [pendingFile, setPendingFile] = useState(null); // file dropped/pasted before rules confirmation
  const [wantsUpload, setWantsUpload] = useState(false); // user clicked Upload before rules confirmation
  const [dragging, setDragging] = useState(false);
  const [theme, setTheme] = useState(() => document.documentElement.dataset.theme || "light");
  const current = useRef(null);
  const ticket = useRef(0);
  const pickerRef = useRef(null);

  const show = useCallback((next) => {
    if (!current.current || current.current.id !== next.id || next.versions.length !== current.current.versions.length) {
      setVersion(Math.max(next.versions.length, 1));
      setFocus(null);
    }
    current.current = next;
    setSession(next);
    remember(next.account_id, next.id);
  }, []);

  /** A late answer for a conversation that is no longer on screen is dropped. */
  const accept = useCallback((next) => { if (current.current?.id === next.id) show(next); }, [show]);

  const open = useCallback(async (id, { fresh = false, sessionId } = {}) => {
    const mine = ++ticket.current;
    current.current = null;
    setSession(null);
    setAccount(id);
    setError("");
    setDrawer(false);
    setRules(false);
    setPendingFile(null);
    setWantsUpload(false);
    setView("chat");
    remember(id);
    try {
      const saved = sessionId ?? (fresh ? null : memory().sessions[id]);
      const next = saved ? await api.read(saved, id).catch(() => api.create(id)) : await api.create(id);
      if (mine === ticket.current) show(next);
    } catch (e) {
      if (mine !== ticket.current) return;
      if (e.status === 401) setLocked(e.auth === "google" ? "google" : "code");
      setError(e.message);
    }
  }, [show]);

  const boot = useCallback(async () => {
    try {
      const data = await api.info();
      setInfo(data);
      setLocked("");
      // every visit starts on a blank chat; earlier reviews stay under History
      const { last } = memory();
      forgetChats();
      const known = data.accounts.some((x) => x.id === last);
      const first = known ? last : (data.accounts.find((x) => x.connected) ?? data.accounts[0])?.id;
      if (first) await open(first);
      else setError("No accounts are set up yet. See knowledge/README.md.");
    } catch (e) {
      if (e.status === 401) setLocked(e.auth === "google" ? "google" : "code");
      else setError(e.message);
    }
  }, [open]);

  useEffect(() => { boot(); }, [boot]);

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    try { localStorage.setItem("creative-review-theme", theme); } catch { /* storage is optional */ }
  }, [theme]);

  const refreshAccounts = useCallback(() => { api.info().then(setInfo).catch(() => {}); }, []);

  // follow a review while it runs
  useEffect(() => {
    if (!session?.busy) return undefined;
    const timer = setTimeout(() => api.read(session.id, session.account_id).then(accept).catch((e) => {
      if (current.current?.id !== session.id) return;
      setError(e.message);
      setSession((s) => s && { ...s });
    }), 700);
    return () => clearTimeout(timer);
  }, [session, accept]);

  const act = useCallback(async (text, work) => {
    const from = current.current;
    if (!from) return false;
    setError("");
    setRules(false);
    setSending({ id: from.id, text });
    try {
      accept(await work(from.id, from.account_id));
      return true;
    } catch (e) {
      if (e.status === 401) setLocked(e.auth === "google" ? "google" : "code");
      if (current.current?.id === from.id) setError(e.message);
      return false;
    } finally {
      setSending((s) => (s?.id === from.id ? null : s));
    }
  }, [accept]);

  const active = info?.accounts.find((a) => a.id === account);
  const send = useCallback((text) => { setView("chat"); return act(text, (id, acc) => api.send(id, acc, text)); }, [act]);
  const upload = useCallback((file) => {
    if (!current.current || current.current.busy) return;
    const limit = info?.max_mb ?? 25;
    if (active && !active.connected) setError(`No approved brand rules are connected for ${active.name} yet.`);
    else if (file.size > limit * 1024 * 1024) setError(`That file is over the ${limit} MB limit.`);
    else if (!current.current.rules_ok && !current.current.versions.length) {
      setError("");
      setPendingFile(file);
    } else {
      act(`📎 ${file.name}`, (id, acc) => api.upload(id, acc, file));
    }
  }, [act, info, active]);

  useEffect(() => {
    const paste = (e) => { const f = e.clipboardData?.files?.[0]; if (f) upload(f); };
    window.addEventListener("paste", paste);
    return () => window.removeEventListener("paste", paste);
  }, [upload]);

  if (locked === "google") return <GoogleSignIn />;
  if (locked) return <Lock onDone={boot} />;

  // confirm rules before the first upload when triggered, or when opened via Rules button
  const needConfirm = !!session && !!active?.connected && !session.rules_ok && !session.versions.length && !session.busy;
  const mustConfirm = !!pendingFile && needConfirm;
  const requestUpload = useCallback(() => {
    if (!current.current || current.current.busy) return;
    if (active && !active.connected) {
      setError(`No approved brand rules are connected for ${active.name} yet.`);
      return;
    }
    if (!current.current.rules_ok && !current.current.versions.length) {
      setError("");
      setWantsUpload(true);
      setRules(true);
      return;
    }
    pickerRef.current?.click();
  }, [active]);

  const closeRules = useCallback(() => {
    setRules(false);
    setPendingFile(null);
    setWantsUpload(false);
  }, []);

  const saveRules = async (edits) => {
    const queued = pendingFile;
    const openPickerAfter = wantsUpload && !queued;
    const ok = await act(null, (id, acc) => api.confirm(id, acc, edits));
    if (ok) {
      refreshAccounts();
      setPendingFile(null);
      setWantsUpload(false);
      if (queued) {
        act(`📎 ${queued.name}`, (id, acc) => api.upload(id, acc, queued));
      } else if (openPickerAfter) {
        setTimeout(() => pickerRef.current?.click(), 50);
      }
    }
    return ok;
  };

  const desk = !!session?.upload;
  const dark = theme === "dark";
  const showRules = (mustConfirm || rules) && !!active;

  return (
    <div className={`app ${desk ? "reviewing" : "canvas-mode"} ${drawer ? "drawer-open" : ""}`}
      onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
      onDragLeave={(e) => { if (!e.currentTarget.contains(e.relatedTarget)) setDragging(false); }}
      onDrop={(e) => { e.preventDefault(); setDragging(false); const f = e.dataTransfer.files[0]; if (f) upload(f); }}>
      <i className="blob a" aria-hidden="true" />
      <i className="blob b" aria-hidden="true" />

      <div className="main">
        <header className="topbar">
          <button type="button" className="home-button" onClick={() => open(account, { fresh: true })} disabled={!account}
            title="New chat" aria-label="New chat">
            <Icon name="check" size={16} />
          </button>
          <div className="title">
            <b>{active?.name ?? "Creative Review"}</b>
            {active && (
              <span className={`badge ${active.connected ? "ok" : "warn"}`}>
                {active.connected ? `${active.rules} rules connected` : "Not connected"}
              </span>
            )}
          </div>
          {desk && !showRules && (
            <div className="panes">
              <button type="button" className={view === "chat" ? "on" : ""} onClick={() => setView("chat")}>Chat</button>
              <button type="button" className={view === "review" ? "on" : ""} onClick={() => setView("review")}>Review</button>
            </div>
          )}
          {(desk || (session?.messages?.length ?? 0) > 1) && (
            <button type="button" className="button ghost new-top" onClick={() => open(account, { fresh: true })} disabled={!account}>
              <Icon name="plus" size={16} /> <span>New review</span>
            </button>
          )}
          <History account={account} current={session?.id} onPick={(id) => open(account, { sessionId: id })} />
          <button type="button" className={`button ghost rules-button ${showRules ? "on" : ""}`} disabled={!active}
            aria-pressed={showRules} onClick={() => (showRules ? closeRules() : setRules(true))}>
            <Icon name={showRules ? "close" : "check"} size={16} /> <span>{showRules ? "Close rules" : "Rules"}</span>
          </button>
          <button type="button" className="button ghost brand-button" onClick={() => setDrawer(!drawer)} disabled={!active}
            aria-expanded={drawer}>
            <Icon name="brand" size={16} /> <span>Brand profile</span>
          </button>
          <button type="button" className="icon-button" onClick={() => setTheme(dark ? "light" : "dark")}
            title={`Switch to ${dark ? "light" : "dark"} mode`} aria-label={`Switch to ${dark ? "light" : "dark"} mode`}>
            <Icon name={dark ? "sun" : "moon"} />
          </button>
          {info?.auth?.user && (
            <div className="flex items-center gap-2 pl-2 border-l border-[var(--line)]">
              {info.auth.user.picture && (
                <img src={info.auth.user.picture} alt="" className="w-7 h-7 rounded-full border border-[var(--line)] object-cover" />
              )}
              <span className="hidden md:inline text-xs font-medium text-[var(--soft)] max-w-[120px] truncate" title={info.auth.user.email}>
                {info.auth.user.name}
              </span>
              <button type="button" className="button ghost text-xs px-2.5 py-1"
                onClick={async () => { await api.logout(); setLocked("google"); }}>
                Sign out
              </button>
            </div>
          )}
        </header>

        <main className={desk ? "with-desk" : "solo"} data-view={view}>
          <Chat key={`chat-${session?.id ?? account}`}
            accounts={info?.accounts ?? []}
            session={session}
            account={active}
            ai={info?.ai ?? true}
            sending={sending && sending.id === session?.id ? sending.text : null}
            error={error}
            onSelectAccount={(id) => { if (id !== account) open(id); }}
            onOpenRules={() => setRules(true)}
            onRequestUpload={requestUpload}
            pickerRef={pickerRef}
            onSend={send}
            onFile={upload}
            onOpenReview={(v, f) => { setVersion(v); setFocus(f ?? null); setView("review"); }} />
          {desk && (
            <Desk key={`desk-${session.id}`} session={session} version={version}
              setVersion={(v) => { setVersion(v); setFocus(null); }} focus={focus} setFocus={setFocus} onAsk={send}
              onDismiss={(v, n, reason) => act(null, (id, acc) => api.dismiss(id, acc, v, n, reason))} />
          )}
          {desk && !session.busy && session.versions[version - 1] && (
            <Ask key={`ask-${session.id}-${version}`} review={session.versions[version - 1]}
              onAnswer={(n, keep, change) => act(null, (id, acc) => api.answer(id, acc, version, n, keep, change))}
              onWebsite={(there) => act(null, (id, acc) => api.website(id, acc, version, there))}
              onWording={(changes) => act(null, (id, acc) => api.wording(id, acc, version, changes))} />
          )}
          {showRules && (
            <Rules key={`rules-${session?.id ?? account}`} account={active} required={needConfirm} error={error}
              onSave={session ? saveRules : null} onClose={closeRules} />
          )}
          <BrandPanel key={`brand-${account}`} account={active} onClose={() => setDrawer(false)} />
        </main>
      </div>

      {drawer && <div className="scrim" onClick={() => setDrawer(false)} />}
      {dragging && <div className="dropveil">{active ? `Drop to review for ${active.name}` : "Drop to review"}</div>}
    </div>
  );
}

function GoogleSignIn() {
  return (
    <div className="min-h-screen flex items-center justify-center p-6 relative overflow-hidden">
      <i className="blob a" aria-hidden="true" />
      <i className="blob b" aria-hidden="true" />
      <div className="relative z-10 w-full max-w-sm rounded-3xl bg-[var(--surface)] border border-[var(--line)] p-8 text-center shadow-[var(--shadow-lg)]">
        <h1 className="canvas-title text-2xl font-extrabold mb-2">Creative Review Agent</h1>
        <p className="text-sm text-[var(--soft)] mb-6">Sign in with your Google account to review client creatives.</p>
        <a href="/api/auth/login"
          className="inline-flex items-center justify-center gap-3 w-full rounded-full py-3 px-5 font-semibold text-white bg-gradient-to-r from-[#5a3df0] to-[#e2557a] shadow-lg hover:brightness-105 transition">
          <svg width="18" height="18" viewBox="0 0 24 24" aria-hidden="true">
            <path fill="#fff" d="M21.35 11.1h-9.17v2.73h6.51c-.33 3.81-3.5 5.44-6.5 5.44C8.36 19.27 5 16.25 5 12c0-4.1 3.2-7.27 7.2-7.27 3.09 0 4.9 1.97 4.9 1.97L19 4.72S16.56 2 12.1 2C6.42 2 2.03 6.8 2.03 12c0 5.05 4.13 10 10.22 10 5.35 0 9.25-3.67 9.25-9.09 0-1.15-.15-1.81-.15-1.81Z" />
          </svg>
          Continue with Google
        </a>
      </div>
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
