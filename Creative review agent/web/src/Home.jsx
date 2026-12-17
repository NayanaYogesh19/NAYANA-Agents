import React from "react";
import { AccountLogo } from "./AccountMenu.jsx";
import { AREAS } from "./Start.jsx";
import Icon from "./Icon.jsx";

const STEPS = [
  ["check", "Check the rules", "See the top rules for the account and correct anything that has changed."],
  ["upload", "Add the creative", "Upload a PNG, JPG, WEBP, PDF or PPTX file."],
  ["search", "Get the review", "See what to fix, marked on the creative, and ask questions about it."],
];

/** The agent's front page: what it does, which account, and one button to begin. */
export default function Home({ accounts, account, onSelect, onStart }) {
  const ready = account.connected;
  return (
    <section className="home" aria-label="Creative Review Agent">
      <div className="home-wrap">
        <div className="hero">
          <div className="hero-copy">
            <span className="eyebrow"><i />Creative Review Agent</span>
            <h2>Check every creative before the client sees it</h2>
            <p>
              The agent reviews your design against the account’s own brand rules and feedback, then tells you
              clearly what needs to change.
            </p>
            <div className="hero-actions">
              <button type="button" className="button cta" onClick={onStart} disabled={!ready}>
                Start review <Icon name="send" size={16} />
              </button>
              <span>{ready ? `${account.name} · ${account.rules} rules connected` : `${account.name} has no rules connected yet`}</span>
            </div>
          </div>
          <div className="hero-art" aria-hidden="true">
            <div className="mockup">
              <i className="mockup-logo" /><i className="mockup-head" /><i className="mockup-head short" />
              <i className="mockup-image" /><i className="mockup-line" /><i className="mockup-cta" />
              <i className="mockup-scan" />
            </div>
            <span className="art-tag one"><Icon name="check" size={13} /> Logo</span>
            <span className="art-tag two"><Icon name="check" size={13} /> Colour</span>
            <span className="art-tag three"><Icon name="check" size={13} /> Typography</span>
          </div>
        </div>

        <h3>Choose an account</h3>
        <div className="home-accounts">
          {accounts.map((a) => (
            <button type="button" key={a.id} aria-pressed={a.id === account.id} onClick={() => onSelect(a.id)}>
              <AccountLogo account={a} size={38} />
              <span>
                <b>{a.name}</b>
                <small className={a.connected ? "ok" : "warn"}>{a.connected ? `${a.rules} rules connected` : "No rules connected yet"}</small>
              </span>
              {a.id === account.id && <Icon name="check" size={18} />}
            </button>
          ))}
        </div>

        <h3>How it works</h3>
        <ol className="home-steps">
          {STEPS.map(([icon, title, text], i) => (
            <li key={title}>
              <span className="upload-icon"><Icon name={icon} size={20} /></span>
              <b>{i + 1}. {title}</b>
              <p>{text}</p>
            </li>
          ))}
        </ol>

        {ready && account.brand.areas.length > 0 && (
          <>
            <h3>What gets checked for {account.name}</h3>
            <ul className="home-areas">
              {account.brand.areas.map((a) => <li key={a.name} title={AREAS[a.name]}>{a.name}<small>{a.count}</small></li>)}
            </ul>
          </>
        )}
      </div>
    </section>
  );
}
