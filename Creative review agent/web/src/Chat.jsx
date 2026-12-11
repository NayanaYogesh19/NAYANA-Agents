import React, { useEffect, useRef, useState } from "react";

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

export default function Chat({ session, sending, error, onSend, onFile, onOpenReview }) {
  const [draft, setDraft] = useState("");
  const end = useRef(null);
  const picker = useRef(null);
  const messages = session?.messages ?? [];
  const busy = sending || session?.busy;
  const last = messages.length - 1;

  useEffect(() => {
    end.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages.length, session?.busy, error]);

  const submit = (event) => {
    event.preventDefault();
    if (!draft.trim() || busy) return;
    onSend(draft);
    setDraft("");
  };

  const choose = (chip) => {
    if (chip === "Upload a corrected version") picker.current.click();
    else onSend(chip);
  };

  return (
    <section className="chat" aria-label="Conversation">
      <div className="thread" aria-live="polite">
        {messages.map((m, i) => (
          <div key={i} className={`msg ${m.role}`}>
            {m.role === "agent" && <span className="avatar" aria-hidden="true">✓</span>}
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
                  {m.chips.map((chip) => (
                    <button key={chip} onClick={() => choose(chip)}>{chip}</button>
                  ))}
                </div>
              )}
            </div>
          </div>
        ))}
        {busy && (
          <div className="msg agent">
            <span className="avatar" aria-hidden="true">✓</span>
            <div className="bubble typing">
              <i /><i /><i />
              <span>{session?.step || "Thinking"}</span>
            </div>
          </div>
        )}
        {error && <div className="error" role="alert">{error}</div>}
        <div ref={end} />
      </div>

      <form className="composer" onSubmit={submit}>
        <button type="button" className="attach" onClick={() => picker.current.click()} disabled={busy}
          title="Attach a creative" aria-label="Attach a creative">＋</button>
        <input ref={picker} type="file" hidden accept=".png,.jpg,.jpeg,.webp,.pdf,.pptx"
          onChange={(e) => { if (e.target.files[0]) onFile(e.target.files[0]); e.target.value = ""; }} />
        <textarea rows={1} value={draft} placeholder="Ask about a rule, or paste your caption…"
          aria-label="Message" maxLength={4000} onChange={(e) => setDraft(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) submit(e); }} />
        <button type="submit" className="send" disabled={busy || !draft.trim()}>Send</button>
      </form>
    </section>
  );
}
