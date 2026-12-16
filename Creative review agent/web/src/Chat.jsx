import React, { useEffect, useRef, useState } from "react";
import { AccountLogo } from "./AccountMenu.jsx";
import Icon from "./Icon.jsx";
import Start from "./Start.jsx";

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

export default function Chat({ session, account, ai, sending, error, onSend, onFile, onOpenReview }) {
  const [draft, setDraft] = useState("");
  const thread = useRef(null);
  const picker = useRef(null);
  const messages = session?.messages ?? [];
  const busy = !!sending || !!session?.busy;
  const ready = !!session && !!account?.connected;
  const last = messages.length - 1;
  const welcome = !!session && !!account && messages.length === 1 && !session.upload && !sending;

  useEffect(() => {
    const el = thread.current;
    el.scrollTo({ top: welcome ? 0 : el.scrollHeight, behavior: "smooth" });
  }, [messages.length, sending, session?.busy, error, welcome]);

  const submit = async (event) => {
    event.preventDefault();
    const text = draft.trim();
    if (!text || busy || !session) return;
    setDraft("");
    if (!(await onSend(text))) setDraft((d) => d || text); // give the words back if it failed
  };

  const choose = (chip) => {
    if (chip === "Upload a corrected version" || chip === "Upload creative") picker.current.click();
    else onSend(chip);
  };

  return (
    <section className="chat" aria-label={`Conversation for ${account?.name ?? "the selected account"}`}>
      <div className="thread" ref={thread} aria-live="polite">
        <div className="column">
          {!session && !error && (
            <div className="skeleton" role="status" aria-label="Opening the conversation"><i /><i /><i /></div>
          )}

          {welcome && (
            <Start account={account} ai={ai} chips={messages[0].chips ?? []}
              onPick={() => picker.current.click()} onChip={choose} />
          )}

          {!welcome && messages.map((m, i) => (
            <div key={i} className={`msg ${m.role}`}>
              {m.role === "agent" && <AccountLogo account={account} size={30} />}
              <div className="bubble">
                <Rich text={m.text} />
                {m.review && (
                  <div className="actions">
                    <button className="link" onClick={() => onOpenReview(m.review, m.focus)}>
                      View review {m.review > 1 ? `(version ${m.review})` : ""}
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
                    {m.chips.map((chip) => <button key={chip} onClick={() => choose(chip)}>{chip}</button>)}
                  </div>
                )}
              </div>
            </div>
          ))}
          {sending && <div className="msg user pending"><div className="bubble"><p>{sending}</p></div></div>}
          {busy && (
            <div className="msg agent">
              <AccountLogo account={account} size={30} />
              <div className="bubble typing" role="status">
                <i /><i /><i />
                <span>{session?.step || "Thinking"}</span>
              </div>
            </div>
          )}
          {error && <div className="error" role="alert">{error}</div>}
        </div>
      </div>

      <form className="composer" onSubmit={submit}>
        <button type="button" className="icon-button" onClick={() => picker.current.click()} disabled={busy || !ready}
          title="Attach a creative" aria-label="Attach a creative"><Icon name="clip" /></button>
        <input ref={picker} type="file" hidden accept={ACCEPT}
          onChange={(e) => { if (e.target.files[0]) onFile(e.target.files[0]); e.target.value = ""; }} />
        <textarea rows={1} value={draft} maxLength={4000} aria-label="Message" disabled={!ready}
          placeholder={ready ? "Ask a rule or paste a caption…" : "This account is not connected"}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) submit(e); }} />
        <button type="submit" className="send" disabled={busy || !ready || !draft.trim()} aria-label="Send">
          <Icon name="send" />
        </button>
      </form>
    </section>
  );
}
