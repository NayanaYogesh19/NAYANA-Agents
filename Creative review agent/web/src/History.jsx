import React, { useEffect, useRef, useState } from "react";
import { api } from "./api.js";
import Icon from "./Icon.jsx";

/** This account's earlier reviews, behind one button. The list is read each time it is opened. */
export default function History({ account, current, onPick }) {
  const [open, setOpen] = useState(false);
  const [items, setItems] = useState(null);
  const [error, setError] = useState("");
  const root = useRef(null);

  useEffect(() => { setOpen(false); }, [account]);
  useEffect(() => {
    if (!open) return undefined;
    let live = true;
    setItems(null);
    setError("");
    api.history(account).then((list) => { if (live) setItems(list); }).catch((e) => { if (live) setError(e.message); });
    const outside = (e) => { if (!root.current.contains(e.target)) setOpen(false); };
    const escape = (e) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("pointerdown", outside);
    document.addEventListener("keydown", escape);
    return () => {
      live = false;
      document.removeEventListener("pointerdown", outside);
      document.removeEventListener("keydown", escape);
    };
  }, [open, account]);

  return (
    <div className="history" ref={root}>
      <button type="button" className={`button ghost ${open ? "on" : ""}`} aria-expanded={open} disabled={!account}
        onClick={() => setOpen(!open)}>
        <Icon name="history" size={16} /> <span>History</span>
      </button>
      {open && (
        <div className="history-list">
          {error ? <p>{error}</p> : !items ? <p>Loading…</p> : items.length === 0 ? <p>No reviews yet.</p> : (
            <ul>
              {items.map((h) => (
                <li key={h.id}>
                  <button type="button" className={current === h.id ? "on" : ""}
                    onClick={() => { setOpen(false); onPick(h.id); }}>
                    <b>{h.file}</b>
                    <span><i className={`dot ${h.verdict.key}`} />{h.verdict.label}</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}
