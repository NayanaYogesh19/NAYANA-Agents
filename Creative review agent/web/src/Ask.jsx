import React, { useState } from "react";

/** After every review: each word the agent was unsure about, the website, then all the wording, to confirm or correct. */
export default function Ask({ review, busy, onAnswer, onWebsite, onWording }) {
  const [later, setLater] = useState(false);
  const [typed, setTyped] = useState({}); // point number -> the wording the user typed
  const [lines, setLines] = useState({}); // line number -> new wording
  const waiting = review.findings.filter((f) => f.ask && !f.dismissed);
  const read = review.wording ?? [];
  const site = review.website && !review.website.confirmed ? review.website : null;
  if (later || (waiting.length === 0 && !site && (review.wording_confirmed || read.length === 0))) return null;
  if (waiting.length === 0 && site) {
    const found = site.state === "found";
    return (
      <div className="ask-veil">
        <div className="ask-box" role="dialog" aria-modal="true" aria-labelledby="ask-title">
          <small>Website</small>
          <h3 id="ask-title">
            {found ? `${site.url} is at the bottom left` : site.state === "missing" ? `${site.url} is missing` : `${site.url} is not at the bottom left`}
          </h3>
          <p>
            {found ? "Please check that this is right." : site.state === "missing"
              ? `Add ${site.url} at the bottom left of the creative.` : `Move ${site.url} to the bottom left of the creative.`}
          </p>
          <div className="ask-actions">
            <button type="button" className="button" disabled={busy} onClick={() => onWebsite(found)}>
              {found ? "Yes, it is correct" : "OK, keep it in the fixes"}
            </button>
            <button type="button" className="button ghost" disabled={busy} onClick={() => onWebsite(!found)}>
              {found ? "No, add a fix" : "It is already there"}
            </button>
            <button type="button" className="link" onClick={() => setLater(true)}>Ask me later</button>
          </div>
        </div>
      </div>
    );
  }
  if (waiting.length === 0) {
    const changes = Object.fromEntries(Object.entries(lines).filter(([i, t]) => t.trim() !== read[i]));
    const count = Object.keys(changes).length;
    return (
      <div className="ask-veil">
        <form className="ask-box wide" role="dialog" aria-modal="true" aria-labelledby="ask-title"
          onSubmit={(e) => { e.preventDefault(); onWording(changes); }}>
          <h3 id="ask-title">Is every word here correct and necessary?</h3>
          <p>This is the wording read from your creative. Correct a line, or remove one that is not needed.</p>
          <ul className="ask-lines">
            {read.map((line, i) => {
              const value = lines[i] ?? line;
              return (
                <li key={i} className={value === "" ? "gone" : value !== line ? "edited" : ""}>
                  <input type="text" value={value} maxLength={200} aria-label={`Line ${i + 1}`}
                    placeholder={`Remove: ${line}`} onChange={(e) => setLines({ ...lines, [i]: e.target.value })} />
                  <button type="button" className="link"
                    onClick={() => setLines({ ...lines, [i]: value === "" ? line : "" })}>
                    {value === "" ? "Undo" : "Remove"}
                  </button>
                </li>
              );
            })}
          </ul>
          <div className="ask-actions">
            <button type="submit" className="button" disabled={busy}>
              {count ? `Save ${count} ${count === 1 ? "change" : "changes"}` : "Yes, all correct"}
            </button>
            <button type="button" className="link" onClick={() => setLater(true)}>Ask me later</button>
          </div>
        </form>
      </div>
    );
  }
  const f = waiting[0];
  const text = typed[f.n] ?? f.ask.word;
  const changed = text.trim() && text.trim() !== f.ask.word;
  return (
    <div className="ask-veil">
      <div className="ask-box" role="dialog" aria-modal="true" aria-labelledby="ask-title">
        <small>{waiting.length === 1 ? "1 question" : `${waiting.length} questions`}</small>
        <h3 id="ask-title">Is “{f.ask.word}” necessary?</h3>
        <p>{f.ask.reason}</p>
        {f.ask.sentence && <p className="ask-line">“{f.ask.sentence}”</p>}
        <form onSubmit={(e) => { e.preventDefault(); if (changed) onAnswer(f.n, false, text.trim()); }}>
          <label htmlFor="ask-text">Correct wording</label>
          <input id="ask-text" type="text" value={text} maxLength={200}
            onChange={(e) => setTyped({ ...typed, [f.n]: e.target.value })} />
        </form>
        <div className="ask-actions">
          {changed
            ? <button type="button" className="button" disabled={busy} onClick={() => onAnswer(f.n, false, text.trim())}>Save change</button>
            : <button type="button" className="button" disabled={busy} onClick={() => onAnswer(f.n, true)}>Yes, keep it</button>}
          <button type="button" className="button ghost" disabled={busy} onClick={() => onAnswer(f.n, false)}>No, remove it</button>
          <button type="button" className="link" onClick={() => setLater(true)}>Ask me later</button>
        </div>
      </div>
    </div>
  );
}
