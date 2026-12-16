import React, { useEffect, useRef, useState } from "react";

export function AccountLogo({ account, size = 28 }) {
  const [broken, setBroken] = useState("");
  const style = { width: size, height: size, fontSize: size * 0.4 };
  if (account?.logo && broken !== account.logo) {
    return <span className="acct-logo" style={style}><img src={account.logo} alt="" onError={() => setBroken(account.logo)} /></span>;
  }
  const initials = (account?.name ?? "?").split(/\s+/).slice(0, 2).map((w) => w[0]).join("").toUpperCase();
  return <span className="acct-logo initials" style={style} aria-hidden="true">{initials}</span>;
}

const status = (a) => (a.connected ? `${a.rules} rules connected` : "No rules connected yet");

export default function AccountMenu({ accounts, active, onSelect, onOpen }) {
  const [open, setOpen] = useState(false);
  const [cursor, setCursor] = useState(0);
  const root = useRef(null);
  const trigger = useRef(null);
  const options = useRef([]);
  const current = accounts.find((a) => a.id === active);

  useEffect(() => {
    if (!open) return undefined;
    const outside = (e) => { if (!root.current.contains(e.target)) setOpen(false); };
    document.addEventListener("pointerdown", outside);
    return () => document.removeEventListener("pointerdown", outside);
  }, [open]);

  useEffect(() => {
    if (!open) return undefined;
    const frame = requestAnimationFrame(() => options.current[cursor]?.focus());
    return () => cancelAnimationFrame(frame);
  }, [open, cursor]);

  const show = () => {
    setCursor(Math.max(accounts.findIndex((a) => a.id === active), 0));
    setOpen(true);
    onOpen?.();
  };
  const close = () => { setOpen(false); trigger.current.focus(); };
  const keys = (e) => {
    if (!open) return;
    if (e.key === "Escape") { e.preventDefault(); close(); }
    else if (e.key === "ArrowDown") { e.preventDefault(); setCursor((c) => (c + 1) % accounts.length); }
    else if (e.key === "ArrowUp") { e.preventDefault(); setCursor((c) => (c - 1 + accounts.length) % accounts.length); }
    else if (e.key === "Tab") setOpen(false);
  };

  return (
    <div className={`account ${open ? "open" : ""}`} ref={root} onKeyDown={keys}>
      <button type="button" ref={trigger} className="account-trigger" aria-haspopup="listbox" aria-expanded={open}
        onClick={() => (open ? close() : show())}>
        <AccountLogo account={current} size={30} />
        <span className="account-name">
          <small>Account</small>
          <b key={active}>{current?.name ?? "Choose an account"}</b>
        </span>
        <span className="chevron" aria-hidden="true" />
      </button>
      <ul className="account-list" role="listbox" aria-label="Accounts">
        {accounts.map((a, i) => (
          <li key={a.id} style={{ "--i": i }}>
            <button type="button" role="option" aria-selected={a.id === active} tabIndex={open ? 0 : -1}
              ref={(el) => (options.current[i] = el)} onClick={() => { close(); onSelect(a.id); }}>
              <AccountLogo account={a} />
              <span className="account-name">
                <b>{a.name}</b>
                <small className={a.connected ? "ok" : "warn"}>{status(a)}</small>
              </span>
              {a.id === active && <span className="tick" aria-hidden="true">✓</span>}
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}
