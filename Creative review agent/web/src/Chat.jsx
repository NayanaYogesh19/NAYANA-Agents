import React, { useEffect, useRef, useState } from "react";
import { AccountLogo } from "./AccountMenu.jsx";
import Icon from "./Icon.jsx";

/** Safe, tiny markup: **bold** and _notes_. Nothing is ever injected as HTML. */
export function Rich({ text }) {
  return text.split("\n").map((line, i) => (
    <p key={i} className={line ? undefined : "gap"}>
      {line.split(/(\*\*[^*]+\*\*|(?<![\w])_[^_]+_(?![\w]))/g).map((part, j) => {
        if (part.startsWith("**")) return <strong key={j}>{part.slice(2, -2)}</strong>;
        if (part.length > 2 && part.startsWith("_") && part.endsWith("_")) return <em key={j}>{part.slice(1, -1)}</em>;
        return part;
      })}
    </p>
  ));
}

const ACCEPT = ".png,.jpg,.jpeg,.webp,.pdf,.pptx";

function uploadPreviewSrc(session, messageText, isLatestUpload) {
  if (!session || !messageText.startsWith("📎 ")) return null;
  const fileName = messageText.slice(2).trim();
  const versions = session.versions ?? [];
  for (let idx = versions.length - 1; idx >= 0; idx--) {
    if (versions[idx].file === fileName && versions[idx].pages?.length > 0) {
      return `/api/session/${session.id}/page/${idx + 1}/1`;
    }
  }
  if (isLatestUpload && session.upload?.name === fileName && session.upload.pages?.length > 0) {
    return `/api/session/${session.id}/page/0/1?u=${session.upload.id}`;
  }
  return null;
}

export default function Chat({
  accounts = [],
  session,
  account,
  ai,
  sending,
  error,
  onSelectAccount,
  onOpenRules,
  onRequestUpload,
  pickerRef,
  onSend,
  onFile,
  onOpenReview,
}) {
  const [draft, setDraft] = useState("");
  const thread = useRef(null);
  const localPicker = useRef(null);
  const picker = pickerRef ?? localPicker;
  const messages = session?.messages ?? [];
  const busy = !!sending || !!session?.busy;
  const ready = !!session && !!account?.connected;
  const last = messages.length - 1;
  const hasUpload = !!session?.upload;
  const welcome = !!session && !!account && messages.length === 1 && !hasUpload && !sending;

  useEffect(() => {
    const el = thread.current;
    if (!el) return;
    el.scrollTo({ top: welcome ? 0 : el.scrollHeight, behavior: "smooth" });
  }, [messages.length, sending, session?.busy, error, welcome]);

  const submit = async (event) => {
    event.preventDefault();
    const text = draft.trim();
    if (!text || busy || !session) return;
    setDraft("");
    if (!(await onSend(text))) setDraft((d) => d || text);
  };

  const openUpload = () => {
    if (onRequestUpload) onRequestUpload();
    else picker.current?.click();
  };

  const choose = (chip) => {
    if (chip === "Upload a corrected version" || chip === "Upload creative") openUpload();
    else if (chip === "Check rules") onOpenRules?.();
    else onSend(chip);
  };

  let latestUploadIdx = -1;
  for (let i = messages.length - 1; i >= 0; i--) {
    if (messages[i].role === "user" && messages[i].text.startsWith("📎 ")) {
      latestUploadIdx = i;
      break;
    }
  }

  return (
    <section className="chat" aria-label={`Conversation for ${account?.name ?? "the selected account"}`}>
      <div className="thread" ref={thread} aria-live="polite">
        <div className="column">
          {!hasUpload && (
            <header className="canvas-hero">
              <h1 className="canvas-title">What shall we review today?</h1>
              {accounts.length > 0 && (
                <div className="canvas-tabs" role="tablist" aria-label="Accounts">
                  {accounts.map((a, i) => (
                    <button
                      key={a.id}
                      type="button"
                      role="tab"
                      aria-selected={a.id === account?.id}
                      className={a.id === account?.id ? "on" : ""}
                      style={{ animationDelay: `${i * 0.08}s` }}
                      onClick={() => onSelectAccount?.(a.id)}
                    >
                      <b>{a.name}</b>
                      <span className={a.connected ? "ok" : "off"}>
                        {a.connected ? `${a.rules} rules connected` : "Not connected"}
                      </span>
                    </button>
                  ))}
                </div>
              )}
            </header>
          )}

          {!session && !error && (
            <div className="skeleton" role="status" aria-label="Opening the conversation"><i /><i /><i /></div>
          )}

          {welcome && (
            <div className="msg agent">
              <AccountLogo account={account} size={30} />
              <div className="bubble">
                {account.connected ? (
                  <>
                    <p>
                      Hi. I have <strong>{account.rules} {account.name} rules</strong> ready. Upload a creative (PNG, JPG, WEBP, PDF, or PPTX) to start.
                    </p>
                    {!ai && (
                      <p className="ai-note">
                        Visual AI review is off (logo, layout &amp; imagery skipped). Add <code>OPENROUTER_API_KEY</code> in <code>.env</code> to enable it.
                      </p>
                    )}
                    <div className="chips">
                      {!session.rules_ok && (
                        <button type="button" onClick={() => choose("Check rules")}>Check rules</button>
                      )}
                      {(messages[0].chips ?? []).map((chip) => (
                        <button key={chip} type="button" onClick={() => choose(chip)}>{chip}</button>
                      ))}
                    </div>
                  </>
                ) : (
                  <p>{account.name} is not connected yet. Add its rules under <code>knowledge/clients/</code> to start reviewing.</p>
                )}
              </div>
            </div>
          )}

          {!welcome && messages.map((m, i) => {
            const artSrc = m.role === "user" ? uploadPreviewSrc(session, m.text, i === latestUploadIdx) : null;
            const rev = m.review ? session.versions?.[m.review - 1] : null;
            const activeFindings = rev ? rev.findings.filter((f) => !f.dismissed) : [];

            return (
              <React.Fragment key={i}>
                <div className={`msg ${m.role} ${artSrc ? "art" : ""}`}>
                  {m.role === "agent" && <AccountLogo account={account} size={30} />}
                  <div className="bubble">
                    {artSrc ? (
                      <div className="art-card">
                        <img src={artSrc} alt={m.text.slice(2).trim()} />
                        <span>{m.text.slice(2).trim()}</span>
                      </div>
                    ) : (
                      <Rich text={m.text} />
                    )}
                    {m.review && (
                      <div className="actions">
                        <button type="button" className="link" onClick={() => onOpenReview(m.review, m.focus)}>
                          Open review board {m.review > 1 ? `(v${m.review})` : ""}
                        </button>
                      </div>
                    )}
                    {m.report && (
                      <div className="actions">
                        <a className="button" href={`/api/session/${session.id}/report/${m.report}.pdf`}>PDF report</a>
                        <a className="button ghost" href={`/api/session/${session.id}/report/${m.report}.html`}>HTML report</a>
                      </div>
                    )}
                    {i === last && !busy && m.chips?.length > 0 && (
                      <div className="chips">
                        {m.chips.map((chip) => (
                          <button key={chip} type="button" onClick={() => choose(chip)}>{chip}</button>
                        ))}
                      </div>
                    )}
                  </div>
                </div>

                {rev && activeFindings.length > 0 && (
                  <div className="deck" aria-label={`Findings for version ${m.review}`}>
                    {activeFindings.slice(0, 8).map((f, idx) => (
                      <details key={f.n} style={{ animationDelay: `${idx * 0.06}s` }}>
                        <summary>
                          <span className={`deck-sev ${f.severity}`}>{f.n}</span>
                          <span className="deck-title">{f.title}</span>
                          <span className="deck-pill">{f.severity}</span>
                        </summary>
                        <div className="deck-body">
                          <p>{f.fix || f.detail}</p>
                          <div className="deck-meta">
                            {f.rule_id && <span className="deck-rule">Rule {f.rule_id}</span>}
                            <button type="button" className="link" onClick={() => onOpenReview(m.review, f.n)}>
                              Show on creative
                            </button>
                          </div>
                        </div>
                      </details>
                    ))}
                  </div>
                )}
              </React.Fragment>
            );
          })}

          {sending && (
            <div className="msg user pending">
              <div className="bubble"><p>{sending}</p></div>
            </div>
          )}

          {busy && (
            <div className="msg agent">
              <AccountLogo account={account} size={30} />
              <div className="bubble typing" role="status">
                <span className="dots"><i /><i /><i /></span>
                <span>{session?.step ? `Checking: ${session.step}…` : "Thinking…"}</span>
              </div>
            </div>
          )}

          {error && <div className="error" role="alert">{error}</div>}
        </div>
      </div>

      <form className="bar-composer" onSubmit={submit}>
        <input
          ref={picker}
          type="file"
          hidden
          accept={ACCEPT}
          onChange={(e) => { if (e.target.files[0]) onFile(e.target.files[0]); e.target.value = ""; }}
        />
        <textarea
          rows={1}
          value={draft}
          maxLength={4000}
          aria-label="Message"
          disabled={!ready}
          placeholder={ready ? "Ask a rule, paste a caption, or drop a file…" : "Account not connected"}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) submit(e); }}
        />
        <div className="bar-actions">
          {draft.trim() && (
            <button type="submit" className="send-pill" disabled={busy || !ready} aria-label="Send message">
              <Icon name="send" size={16} />
            </button>
          )}
          <button
            type="button"
            className="run"
            onClick={openUpload}
            disabled={busy || !ready}
          >
            ＋ {hasUpload ? "Upload" : "Upload creative"}
          </button>
        </div>
      </form>
    </section>
  );
}
