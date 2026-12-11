import React, { useEffect, useRef, useState } from "react";

const AREAS = [
  ["Logo", "present, correct version, untouched"],
  ["Colour", "brand palette, measured"],
  ["Typography", "brand fonts and hierarchy"],
  ["Layout", "space, order, emphasis"],
  ["Imagery", "style and what to avoid"],
  ["Text & names", "approved names, spelling"],
  ["Readability", "contrast you can read"],
  ["Platform fit", "size and shape"],
];
const STATE = { fix: "Fix", look: "Look", pass: "Pass", skipped: "Not checked", part: "Part checked" };
const STEPS = [
  "Pulling the rules that apply",
  "Measuring colour, size and format",
  "Reading fonts and testing contrast",
  "Looking at the design with AI",
  "Checking names, taglines and buttons",
  "Writing the verdict",
];

export default function Desk({ session, ai, version, setVersion, focus, setFocus, onFile, onAsk, onDismiss }) {
  const reviews = session?.versions ?? [];
  const review = !session?.busy && session?.stage !== "await_type" && session?.stage !== "await_platform"
    && session?.stage !== "await_copy" ? reviews[version - 1] : null;

  if (review) {
    return <Result key={`${session.id}-${version}`} {...{ session, review, version, setVersion, focus, setFocus, onAsk, onDismiss }} />;
  }
  if (session?.upload) return <Preview session={session} />;
  return <Empty ai={ai} onFile={onFile} />;
}

function Empty({ ai, onFile }) {
  const picker = useRef(null);
  return (
    <section className="desk empty">
      <button className="dropzone" onClick={() => picker.current.click()}>
        <span className="reticle" aria-hidden="true" />
        <strong>Put your creative on the desk</strong>
        <span>Drop, paste or click · PNG, JPG, WEBP, PDF, PPTX</span>
      </button>
      <input ref={picker} type="file" hidden accept=".png,.jpg,.jpeg,.webp,.pdf,.pptx"
        onChange={(e) => { if (e.target.files[0]) onFile(e.target.files[0]); e.target.value = ""; }} />
      <ol className="areas">
        {AREAS.map(([name, what]) => (
          <li key={name}><b>{name}</b><span>{what}</span></li>
        ))}
      </ol>
      {!ai && (
        <p className="banner">
          The visual AI review is off. Names, fonts, colour, contrast and size are still checked.
          Add <code>OPENROUTER_API_KEY</code> to <code>.env</code> to switch it on.
        </p>
      )}
    </section>
  );
}

function Preview({ session }) {
  const { upload, busy, step, id } = session;
  const reached = STEPS.indexOf(step);
  return (
    <section className="desk preview">
      <div className={`sheet ${busy ? "scanning" : ""}`}>
        {upload.pages.length > 0
          ? <img src={`/api/session/${id}/page/0/1?u=${upload.id}`} alt={`Preview of ${upload.name}`} />
          : <div className="nopreview">{upload.name}<small>{upload.slides.length} slides · text and font check</small></div>}
        {busy && <span className="beam" aria-hidden="true" />}
      </div>
      {busy && (
        <ul className="steps">
          {STEPS.map((s, i) => (
            <li key={s} className={i < reached ? "done" : i === reached ? "now" : ""}>{s}</li>
          ))}
        </ul>
      )}
    </section>
  );
}

function Result({ session, review, version, setVersion, focus, setFocus, onAsk, onDismiss }) {
  const [page, setPage] = useState(1);
  const [area, setArea] = useState(null);
  const cards = useRef({});
  const findings = review.findings.filter((f) => !area || f.category === area);
  const total = review.pages.length;

  useEffect(() => {
    const point = review.findings.find((f) => f.n === focus);
    if (!point) return;
    setArea(null);
    if (point.page <= total) setPage(point.page);
    requestAnimationFrame(() => cards.current[focus]?.scrollIntoView({ behavior: "smooth", block: "center" }));
  }, [focus]);

  const base = `/api/session/${session.id}`;
  return (
    <section className="desk result">
      <header className="verdictbar">
        <div className={`stamp ${review.verdict.key}`}>{review.verdict.label}</div>
        <div className="fileinfo">
          <b>{review.file}</b>
          <span>{review.context.type_label} · {review.context.platform_label} · {review.rules_checked} rules · {review.created}</span>
        </div>
        <div className="downloads">
          <a className="button" href={`${base}/report/${version}.pdf`}>PDF</a>
          <a className="button ghost" href={`${base}/report/${version}.html`}>HTML</a>
        </div>
      </header>

      {session.versions.length > 1 && (
        <nav className="tabs" aria-label="Versions">
          {session.versions.map((v, i) => (
            <button key={i} className={version === i + 1 ? "on" : ""} onClick={() => setVersion(i + 1)}>
              Version {i + 1}
            </button>
          ))}
          {review.changes && (
            <span className="changes">
              <b className="good">{review.changes.fixed.length} fixed</b> · {review.changes.open.length} still open · {review.changes.new.length} new
            </span>
          )}
        </nav>
      )}

      <div className="scorecard">
        {review.scorecard.map((c) => (
          <button key={c.key} className={`score ${c.state} ${area === c.key ? "on" : ""}`}
            onClick={() => setArea(area === c.key ? null : c.key)} aria-pressed={area === c.key}>
            <span>{c.name}</span>
            <b>{STATE[c.state]}{c.count ? ` · ${c.count}` : ""}</b>
          </button>
        ))}
      </div>

      <div className="split">
        <div className="canvas">
          {total > 1 && (
            <div className="pager">
              <button onClick={() => setPage(page - 1)} disabled={page === 1} aria-label="Previous page">‹</button>
              Page {page} of {total}
              <button onClick={() => setPage(page + 1)} disabled={page === total} aria-label="Next page">›</button>
            </div>
          )}
          {total > 0 ? (
            <div className="sheet">
              <img src={`${base}/page/${version}/${page}`} alt={`Page ${page} of ${review.file}`} />
              {review.findings.filter((f) => f.box && f.page === page && !f.dismissed).map((f) => (
                <button key={f.n} className={`mark ${f.severity} ${focus === f.n ? "on" : ""}`}
                  style={{ left: `${f.box[0] * 100}%`, top: `${f.box[1] * 100}%`, width: `${f.box[2] * 100}%`, height: `${f.box[3] * 100}%` }}
                  onClick={() => setFocus(f.n)} aria-label={`Point ${f.n}: ${f.title}`}>
                  <i>{f.n}</i>
                </button>
              ))}
            </div>
          ) : (
            <div className="sheet"><div className="nopreview">{review.file}<small>No picture preview for PowerPoint</small></div></div>
          )}
          {review.palette.length > 0 && (
            <div className="palette">
              <h3>Colour DNA</h3>
              <div className="ribbon">
                {review.palette.map((s) => (
                  <span key={s.hex} style={{ background: s.hex, flexGrow: Math.max(s.share, 0.03) }}
                    title={`${s.hex} · ${Math.round(s.share * 100)}%`} />
                ))}
              </div>
              <ul>
                {review.palette.slice(0, 6).map((s) => (
                  <li key={s.hex}>
                    <i style={{ background: s.hex }} />
                    {s.hex} <small>{Math.round(s.share * 100)}%</small>
                    <em className={s.brand ? "brand" : s.neutral ? "neutral" : "off"}>
                      {s.brand ? "brand" : s.neutral ? "neutral" : "other"}
                    </em>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>

        <ol className="points">
          {findings.length === 0 && (
            <li className="clean">{area ? "Nothing raised in this area." : "No points in the areas that were checked."}</li>
          )}
          {findings.map((f) => (
            <li key={f.n} ref={(el) => (cards.current[f.n] = el)}
              className={`point ${f.severity} ${focus === f.n ? "on" : ""} ${f.dismissed ? "aside" : ""}`}
              onClick={() => setFocus(f.n)}>
              <span className="num">{f.n}</span>
              <div>
                <div className="tags">
                  <span className={`tag sev ${f.severity}`}>{f.severity}</span>
                  <span className="tag">{f.label}</span>
                  {f.kind === "check" && <span className="tag ask">needs a person</span>}
                  {total > 1 && <span className="tag">page {f.page}</span>}
                </div>
                <h4>{f.title}</h4>
                <p>{f.detail}</p>
                <p className="fix"><b>Fix</b> {f.fix}</p>
                {f.rule_id && (
                  <details>
                    <summary>Why? Rule {f.rule_id}</summary>
                    <p>{f.rule_wording}</p>
                    <p className="source">{f.source}</p>
                  </details>
                )}
                {f.questions.map((q) => <p key={q} className="openq">Open question: {q}</p>)}
                {f.dismissed ? (
                  <p className="asidewhy">Set aside: {f.dismissed}
                    <button className="link" onClick={() => onDismiss(version, f.n, "")}>Undo</button>
                  </p>
                ) : (
                  <div className="pointactions">
                    <button className="link" onClick={() => onAsk(`Why #${f.n}`)}>Ask about this</button>
                    <SetAside onSave={(reason) => onDismiss(version, f.n, reason)} />
                  </div>
                )}
              </div>
            </li>
          ))}
          {review.notes.map((n) => <li key={n} className="limit">{n}</li>)}
        </ol>
      </div>
    </section>
  );
}

function SetAside({ onSave }) {
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState("");
  if (!open) return <button className="link muted" onClick={() => setOpen(true)}>Not an issue</button>;
  return (
    <form className="why" onSubmit={(e) => { e.preventDefault(); if (reason.trim()) onSave(reason); }}>
      <input autoFocus value={reason} maxLength={300} placeholder="Why is it not an issue?" aria-label="Reason"
        onChange={(e) => setReason(e.target.value)} />
      <button type="submit" disabled={!reason.trim()}>Set aside</button>
    </form>
  );
}
