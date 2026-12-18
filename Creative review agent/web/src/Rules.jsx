import React, { useEffect, useState } from "react";
import { api } from "./api.js";
import Icon from "./Icon.jsx";

const BLANK = { title: "", text: "" };
const STEPS = ["Check rules", "Upload creative", "Get review"];
const SHORT = {
  "Team rules for every creative": "Team rules",
  "Official brand and logo rules": "Brand and logo",
  "Client meeting feedback": "Client feedback",
  "Approved names, taglines and calls to action": "Names and taglines",
  "Team requirements": "Requirements",
  "Official website": "Website",
  "Internal team notes": "Notes",
  "Competitor, LinkedIn and accessibility references": "References",
};

/** Colours and sizes written in a rule, drawn so they can be read at a glance. */
function Visuals({ text }) {
  const hexes = [...new Set(text.match(/#[0-9A-Fa-f]{6}/g) ?? [])];
  const sizes = [...text.matchAll(/(?:(A\d) )?(\d{2,4})\s*[x×]\s*(\d{2,4})/g)];
  return (
    <>
      {hexes.length > 1 && /gradient/i.test(text) && (
        <div className="ramp" style={{ background: `linear-gradient(90deg, #fff, ${hexes.join(", ")})` }} />
      )}
      {hexes.length > 0 && (
        <div className="hexes">{hexes.map((h) => <span key={h}><i style={{ background: h }} />{h.toUpperCase()}</span>)}</div>
      )}
      {sizes.length > 1 && (
        <div className="sizes">{sizes.map((m) => <span key={m[0]}>{m[1] && `${m[1]} · `}{m[2]} × {m[3]}</span>)}</div>
      )}
    </>
  );
}

/**
 * The account's rules, editable. Shown on request, and required before each new creative, when nothing else can
 * be done until the team saves them.
 */
export default function Rules({ account, required, error: saveError, onSave, onClose }) {
  const [sections, setSections] = useState(null);
  const [error, setError] = useState("");
  const [query, setQuery] = useState("");
  const [tab, setTab] = useState(0);
  const [edits, setEdits] = useState({}); // rule id -> new text
  const [extra, setExtra] = useState(BLANK);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (!onClose) return undefined;
    const onKey = (e) => { if (e.key === "Escape") onClose(); };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [onClose]);

  const [examples, setExamples] = useState({ items: [], removed: 0 });
  useEffect(() => { api.examples(account.id).then(setExamples).catch(() => {}); }, [account.id]);
  const changeExamples = (request) => request.then(setExamples).then(load).catch((e) => setError(e.message));
  const remove = (e) => {
    if (window.confirm(`Remove “${e.title}” from the approved examples? The file is kept and you can restore it.`)) {
      changeExamples(api.removeExample(account.id, e.id));
    }
  };

  const load = () => api.rules(account.id).then(setSections).catch((e) => setError(e.message));
  useEffect(() => { load(); }, [account.id]); // eslint-disable-line react-hooks/exhaustive-deps

  const q = query.trim().toLowerCase();
  const all = sections ?? [];
  const shown = q
    ? all.map((s) => ({
      ...s,
      rules: s.rules.filter((r) => [r.id, r.title, r.source, ...r.wording].join(" ").toLowerCase().includes(q)),
    })).filter((s) => s.rules.length)
    : all.slice(tab, tab + 1);
  // before a creative only the top rules are asked for: the team's own, or else the first ten
  if (required && shown[0] && shown[0].name !== "Team rules for every creative") {
    shown[0] = { ...shown[0], rules: shown[0].rules.slice(0, 10) };
  }
  const top = shown[0]?.rules.length ?? 0;
  const total = all.reduce((n, s) => n + s.rules.length, 0);
  const adding = extra.title.trim() && extra.text.trim();
  const changes = Object.keys(edits).length + (adding ? 1 : 0);

  const submit = async () => {
    setSaving(true);
    const ok = await onSave({
      changed: Object.entries(edits).map(([id, text]) => ({ id, text })),
      added: adding ? [extra] : [],
    });
    setSaving(false);
    if (ok) {
      setEdits({});
      setExtra(BLANK);
      load();
    }
  };
  const edit = (id, text) => setEdits((e) => ({ ...e, [id]: text }));
  const cancel = (id) => setEdits(({ [id]: _, ...rest }) => rest);

  return (
    <div className="rules" role="dialog" aria-modal="true" aria-label={`${account.name} rules`}
      onMouseDown={(e) => { if (e.target === e.currentTarget) onClose?.(); }}>
      <section className="rules-dialog">
        <div className="rules-top">
          <div className="wrap">
            <div className="rules-title">
              <div>
                <h2>{required ? `Top ${top || ""} rules for this creative` : `${account.name} rules`}</h2>
                <p>
                  {required
                    ? `Review and confirm before uploading. Every other ${account.name} rule that applies is still checked.`
                    : `${total} rules. Changes apply to every review from now on.`}
                </p>
              </div>
              <div className="rules-head-right">
                {required && (
                  <ol className="flow">
                    {STEPS.map((step, i) => <li key={step} className={i ? "" : "current"}><i>{i + 1}</i>{step}</li>)}
                  </ol>
                )}
                {onClose && (
                  <button type="button" className="icon-button" onClick={onClose} aria-label="Close rules popup" title="Close">
                    <Icon name="close" size={18} />
                  </button>
                )}
              </div>
            </div>
          {!required && <label className="search">
            <Icon name="search" size={17} />
            <input type="search" value={query} onChange={(e) => setQuery(e.target.value)}
              placeholder={`Search all ${total || ""} rules`} aria-label="Search rules" />
          </label>}
          {!required && <div className="rule-tabs" role="tablist">
            {all.map((s, i) => (
              <button type="button" role="tab" key={s.name} aria-selected={!q && i === tab} title={s.name}
                onClick={() => { setTab(i); setQuery(""); }}>
                {SHORT[s.name] ?? s.name}<b>{s.rules.length}</b>
              </button>
            ))}
          </div>}
        </div>
      </div>

      <div className="rules-body" key={tab}>
        <div className="wrap">
          {(error || saveError) && <p className="error" role="alert">{error || saveError}</p>}
          {!sections && !error && <p>Loading…</p>}
          {q && shown.length === 0 && <p>No rule matches “{query}”.</p>}
          {shown.map((s) => (
            <div key={s.name}>
              {q && <h3>{s.name}</h3>}
              <div className="cards">
                {s.rules.map((r) => {
                  const editing = r.id in edits;
                  const text = r.wording.join("\n");
                  return (
                    <article key={r.id} className={`card ${editing ? "changed" : ""}`}>
                      <header>
                        <span className={`pill ${r.severity}`}>{r.severity}</span>
                        {onSave && (
                          <button type="button" className="icon-button" onClick={() => (editing ? cancel(r.id) : edit(r.id, text))}
                            title={editing ? "Undo" : "Edit"} aria-label={`${editing ? "Undo changes to" : "Edit"} ${r.title}`}>
                            <Icon name={editing ? "close" : "edit"} size={16} />
                          </button>
                        )}
                      </header>
                      <h4>{r.title}</h4>
                      {editing
                        ? <textarea rows={Math.min(8, Math.max(4, r.wording.length + 1))} value={edits[r.id]} maxLength={2000}
                            aria-label={`Text of ${r.title}`} onChange={(e) => edit(r.id, e.target.value)} />
                        : r.wording.map((line) => <p key={line}>{line}</p>)}
                      <Visuals text={editing ? edits[r.id] : text} />
                      {r.profile && <a className="profile" href={r.profile} target="_blank" rel="noreferrer">LinkedIn profile</a>}
                      <footer>{r.id}{r.source && ` · ${r.source}`}</footer>
                    </article>
                  );
                })}
                {onSave && !q && tab === 0 && (
                  <div className="card add">
                    <h4><Icon name="plus" size={16} /> Add a rule</h4>
                    <input value={extra.title} maxLength={120} placeholder="Short title" aria-label="New rule title"
                      onChange={(e) => setExtra({ ...extra, title: e.target.value })} />
                    <textarea rows={3} value={extra.text} maxLength={2000} placeholder="What every creative must do"
                      aria-label="New rule text" onChange={(e) => setExtra({ ...extra, text: e.target.value })} />
                  </div>
                )}
              </div>
            </div>
          ))}
          {!q && (required || tab === 0) && (examples.items.length > 0 || examples.removed > 0) && (
            <div className="examples">
              <h3>Approved and not-allowed examples</h3>
              {examples.removed > 0 && (
                <p className="removed">
                  {examples.removed} removed.{" "}
                  <button type="button" className="link" onClick={() => changeExamples(api.restoreExamples(account.id))}>
                    Restore
                  </button>
                </p>
              )}
              <ul>
                {examples.items.map((e) => (
                  <li key={e.id}>
                    <a href={`/api/accounts/${account.id}/examples/${e.id}`} target="_blank" rel="noreferrer">
                      <img src={`/api/accounts/${account.id}/examples/${e.id}`} alt={e.title} loading="lazy" />
                      <b>{e.title}</b>
                      <span className={e.kind === "Not allowed" ? "refused" : ""}>{e.kind}</span>
                      {e.reason && <small>{e.reason}</small>}
                    </a>
                    <button type="button" className="delete" onClick={() => remove(e)} title="Delete"
                      aria-label={`Delete ${e.title}`}><Icon name="trash" size={15} /></button>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      </div>

      {onSave && sections && (
        <div className="rules-foot">
          <div className="wrap">
            <span>{changes ? `${changes} unsaved ${changes === 1 ? "change" : "changes"}`
              : required ? "All correct? Save to continue." : "No changes"}</span>
            <button type="button" className="button" onClick={submit} disabled={saving || (!required && !changes)}>
              <Icon name={required ? "upload" : "check"} size={16} />
              {required ? "Save and upload creative" : "Save changes"}
            </button>
          </div>
        </div>
      )}
      </section>
    </div>
  );
}
