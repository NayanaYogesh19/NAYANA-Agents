import React, { useCallback, useEffect, useRef, useState } from "react";
import { api } from "./api.js";
import AccountMenu from "./AccountMenu.jsx";
import Chat from "./Chat.jsx";
import Desk from "./Desk.jsx";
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
const THEME_KEYS = ["button", "button_text", "button_dark", "button_dark_text", "link", "link_dark", "highlight",
  "sidebar", "ink", "ink_soft", "page_from", "page_to", "cta_from", "cta_to", "cta_text", "font_body", "font_heading", "radius"];

export default function App() {
  const [info, setInfo] = useState(null);
  const [account, setAccount] = useState("");
  const [session, setSession] = useState(null);
  const [locked, setLocked] = useState(false);
  const [error, setError] = useState("");
  const [sending, setSending] = useState(null); // {id, text} of the request in flight
  const [version, setVersion] = useState(1);
  const [focus, setFocus] = useState(null);
  const [menu, setMenu] = useState(false); // sidebar on small screens
  const [drawer, setDrawer] = useState(false); // brand profile on small screens
  const [view, setView] = useState("chat"); // which pane a phone shows
  const [rules, setRules] = useState(false); // the account's rule list, over the workspace
  const [dragging, setDragging] = useState(false);
  const [theme, setTheme] = useState(() => document.documentElement.dataset.theme || "light");
  const [recent, setRecent] = useState({ account: "", items: [] });
  const current = useRef(null);
  const ticket = useRef(0);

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
    setMenu(false);
    setDrawer(false);
    setRules(false);
    setView("chat");
    remember(id);
    try {
      const saved = sessionId ?? (fresh ? null : memory().sessions[id]);
      const next = saved ? await api.read(saved, id).catch(() => api.create(id)) : await api.create(id);
      if (mine === ticket.current) show(next);
    } catch (e) {
      if (mine !== ticket.current) return;
      if (e.status === 401) setLocked(true);
      setError(e.message);
    }
  }, [show]);

  const boot = useCallback(async () => {
    try {
      const data = await api.info();
      setInfo(data);
      setLocked(false);
      // every visit starts on a blank chat; earlier reviews stay under History
      const { last } = memory();
      forgetChats();
      const known = data.accounts.some((x) => x.id === last);
      const first = known ? last : (data.accounts.find((x) => x.connected) ?? data.accounts[0])?.id;
      if (first) await open(first);
      else setError("No accounts are set up yet. See knowledge/README.md.");
    } catch (e) {
      if (e.status === 401) setLocked(true);
      else setError(e.message);
    }
  }, [open]);

  useEffect(() => { boot(); }, [boot]);

  // wear the active account's website colours
  const look = info?.accounts.find((a) => a.id === account)?.theme;
  const lookKey = JSON.stringify(look ?? {});
  useEffect(() => {
    const root = document.documentElement.style;
    for (const key of THEME_KEYS) {
      const value = look?.[key];
      const name = `--brand-${key.replace(/_/g, "-")}`;
      if (value === undefined) root.removeProperty(name);
      else root.setProperty(name, key === "radius" ? `${value}px` : key.startsWith("font") ? `"${value}"` : value);
    }
  }, [lookKey]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    try { localStorage.setItem("creative-review-theme", theme); } catch { /* storage is optional */ }
  }, [theme]);

  // this account's earlier reviews, refreshed when a review finishes
  const reviewed = session?.versions.length ?? 0;
  useEffect(() => {
    if (!account) return undefined;
    let live = true;
    api.history(account).then((items) => { if (live) setRecent({ account, items }); }).catch(() => {});
    return () => { live = false; };
  }, [account, reviewed]);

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
      if (e.status === 401) setLocked(true);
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
    else if (!current.current.rules_ok && !current.current.versions.length) setError("Check and save the rules first.");
    else if (file.size > limit * 1024 * 1024) setError(`That file is over the ${limit} MB limit.`);
    else act(`📎 ${file.name}`, (id, acc) => api.upload(id, acc, file));
  }, [act, info, active]);

  useEffect(() => {
    const paste = (e) => { const f = e.clipboardData?.files?.[0]; if (f) upload(f); };
    window.addEventListener("paste", paste);
    return () => window.removeEventListener("paste", paste);
  }, [upload]);

  if (locked) return <Lock onDone={boot} />;

  // a new creative starts only after the rules have been read and saved
  const mustConfirm = !!session && !!active?.connected && !session.rules_ok && !session.versions.length && !session.busy;
  const saveRules = async (edits) => {
    const ok = await act(null, (id, acc) => api.confirm(id, acc, edits));
    if (ok) refreshAccounts();
    return ok;
  };
  const desk = !!session?.upload;
  const history = recent.account === account ? recent.items : [];
  const dark = theme === "dark";

  return (
    <div className={`app ${desk ? "reviewing" : ""} ${menu ? "menu-open" : ""} ${drawer ? "drawer-open" : ""}`}
      onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
      onDragLeave={(e) => { if (!e.currentTarget.contains(e.relatedTarget)) setDragging(false); }}
      onDrop={(e) => { e.preventDefault(); setDragging(false); const f = e.dataTransfer.files[0]; if (f) upload(f); }}>
      <nav className="sidebar" aria-label="Accounts and reviews">
        <div className="product">
          <span className="mark-logo"><Icon name="check" size={16} /></span>
          <h1>Creative Review</h1>
          <button type="button" className="icon-button side-close" onClick={() => setMenu(false)} aria-label="Close menu">
            <Icon name="close" />
          </button>
        </div>
        {info && <AccountMenu accounts={info.accounts} active={account} onOpen={refreshAccounts}
          onSelect={(id) => { if (id !== account) open(id); }} />}
        <button type="button" className="new-review" onClick={() => open(account, { fresh: true })} disabled={!account}>
          <Icon name="plus" size={16} /> New review
        </button>
        <div className="recent">
          <h2>Recent reviews</h2>
          {history.length === 0 ? <p>No reviews yet.</p> : (
            <ul>
              {history.map((h) => (
                <li key={h.id}>
                  <button type="button" className={session?.id === h.id ? "on" : ""} onClick={() => open(account, { sessionId: h.id })}>
                    <b>{h.file}</b>
                    <span><i className={`dot ${h.verdict.key}`} />{h.verdict.label}</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
        <div className="side-foot">
          {info && (
            <span className={`status ${info.ai ? "on" : "off"}`} title={info.model || "No OpenRouter key set"}>
              {info.ai ? "AI review on" : "Measured checks only"}
            </span>
          )}
          <button type="button" className="icon-button" onClick={() => setTheme(dark ? "light" : "dark")}
            title={`Switch to ${dark ? "light" : "dark"} mode`} aria-label={`Switch to ${dark ? "light" : "dark"} mode`}>
            <Icon name={dark ? "sun" : "moon"} />
          </button>
        </div>
      </nav>

      <div className="main">
        <header className="topbar">
          <button type="button" className="icon-button menu-button" onClick={() => setMenu(true)} aria-label="Open menu">
            <Icon name="menu" />
          </button>
          <div className="title">
            <b>{active?.name ?? "Creative Review"}</b>
            {active && (
              <span className={`badge ${active.connected ? "ok" : "warn"}`}>
                {active.connected ? `${active.rules} rules connected` : "Not connected"}
              </span>
            )}
          </div>
          {desk && !rules && (
            <div className="panes">
              <button type="button" className={view === "chat" ? "on" : ""} onClick={() => setView("chat")}>Chat</button>
              <button type="button" className={view === "review" ? "on" : ""} onClick={() => setView("review")}>Review</button>
            </div>
          )}
          <button type="button" className={`button ghost rules-button ${rules ? "on" : ""}`} disabled={!active || mustConfirm}
            aria-pressed={rules} onClick={() => setRules(!rules)}>
            <Icon name={rules ? "close" : "check"} size={16} /> <span>{rules ? "Close rules" : "Rules"}</span>
          </button>
          <button type="button" className="button ghost brand-button" onClick={() => setDrawer(!drawer)} disabled={!active}
            aria-expanded={drawer}>
            <Icon name="brand" size={16} /> <span>Brand profile</span>
          </button>
        </header>

        <main className={desk ? "with-desk" : "solo"} data-view={view}>
          <Chat key={`chat-${session?.id ?? account}`} session={session} account={active} ai={info?.ai ?? true}
            sending={sending && sending.id === session?.id ? sending.text : null} error={error} onSend={send} onFile={upload}
            onOpenReview={(v, f) => { setVersion(v); setFocus(f ?? null); setView("review"); }} />
          {desk && (
            <Desk key={`desk-${session.id}`} session={session} version={version}
              setVersion={(v) => { setVersion(v); setFocus(null); }} focus={focus} setFocus={setFocus} onAsk={send}
              onDismiss={(v, n, reason) => act(null, (id, acc) => api.dismiss(id, acc, v, n, reason))} />
          )}
          {(mustConfirm || rules) && active && (
            <Rules key={`rules-${session?.id ?? account}`} account={active} required={mustConfirm} error={error}
              onSave={session ? saveRules : null} />
          )}
          <BrandPanel key={`brand-${account}`} account={active} onClose={() => setDrawer(false)} />
        </main>
      </div>

      {(menu || drawer) && <div className="scrim" onClick={() => { setMenu(false); setDrawer(false); }} />}
      {dragging && <div className="dropveil">{active ? `Drop to review for ${active.name}` : "Drop to review"}</div>}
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
