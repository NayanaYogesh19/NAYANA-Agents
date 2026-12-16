import React from "react";
import Icon from "./Icon.jsx";
import { AccountLogo } from "./AccountMenu.jsx";

/** Who the client is, taken from its own records and website. */
export default function BrandPanel({ account, onClose }) {
  const brand = account?.brand;
  if (!account || !brand) return null;
  const most = Math.max(1, ...brand.sources.map((s) => s.count));
  return (
    <aside className="brand-panel" aria-label={`${account.name} brand profile`}>
      <div className="panel-head">
        <h2>Brand profile</h2>
        <button type="button" className="icon-button panel-close" onClick={onClose} aria-label="Close brand profile">
          <Icon name="close" />
        </button>
      </div>

      <div className="profile">
        <AccountLogo account={account} size={44} />
        <div>
          <b>{account.name}</b>
          {account.website && (
            <a href={account.website} target="_blank" rel="noreferrer">
              {account.website.replace(/^https?:\/\/(www\.)?|\/$/g, "")} <Icon name="external" size={12} />
            </a>
          )}
        </div>
      </div>

      {account.connected ? (
        <>
          <section>
            <h3>Brand colours</h3>
            <ul className="swatches">
              {brand.colours.map((hex) => <li key={hex}><i style={{ background: hex }} />{hex}</li>)}
            </ul>
          </section>
          <section>
            <h3>Brand fonts</h3>
            <ul className="fonts">{brand.fonts.map((f) => <li key={f}>{f}</li>)}</ul>
          </section>
          <section>
            <h3>Where the rules come from</h3>
            <ul className="bars">
              {brand.sources.map((s) => (
                <li key={s.name}>
                  <span>{s.name}</span><b>{s.count}</b>
                  <i><em style={{ width: `${(s.count / most) * 100}%` }} /></i>
                </li>
              ))}
            </ul>
          </section>
        </>
      ) : (
        <section>
          <h3>To switch this account on</h3>
          <ol className="how">
            <li>Collect the brand guidelines, naming list and client feedback.</li>
            <li>Add them as records in this account’s knowledge folder.</li>
            <li>Approve at least one brand rule or feedback record.</li>
            <li>Start a new review.</li>
          </ol>
        </section>
      )}
    </aside>
  );
}
