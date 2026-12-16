import React from "react";
import Icon from "./Icon.jsx";

export const AREAS = {
  Logo: "Present, correct version, untouched",
  Colour: "Brand palette, measured",
  Typography: "Brand fonts and hierarchy",
  Layout: "Space, order and emphasis",
  Imagery: "Style and what to avoid",
  "Text & names": "Approved names and spelling",
  Readability: "Contrast you can read",
  "Platform fit": "Size and shape",
};

/** The first screen of a review: upload, quick questions and what will be checked. */
export default function Start({ account, ai, chips, onPick, onChip }) {
  const ready = account.connected;
  return (
    <div className="start">
      <div className="start-head">
        <h2>{ready ? `Review a creative for ${account.name}` : `${account.name} is not set up yet`}</h2>
        <p>
          {ready
            ? `Checked against ${account.rules} of ${account.name}’s own brand rules and feedback before the client sees it.`
            : "Reviews stay off until this account has approved brand rules, so nothing is judged by guesswork."}
        </p>
      </div>

      <button type="button" className="upload" onClick={onPick} disabled={!ready}>
        <span className="upload-icon"><Icon name="upload" size={24} /></span>
        <span>
          <b>{ready ? "Upload a creative" : "Upload is off for this account"}</b>
          <small>{ready ? "Drop, paste or browse. PNG, JPG, WEBP, PDF or PPTX." : "Add its brand rules to switch it on."}</small>
        </span>
        {ready && <span className="upload-action">Browse files</span>}
      </button>

      {ready && chips.length > 0 && (
        <div className="chips">
          {chips.map((chip) => <button key={chip} type="button" onClick={() => onChip(chip)}>{chip}</button>)}
        </div>
      )}

      <section className="coverage" aria-label="What is checked">
        <h3>What gets checked</h3>
        <ul>
          {account.brand.areas.map((a) => (
            <li key={a.name}>
              <b>{a.name}</b>
              <span>{AREAS[a.name]}</span>
              <small>{a.count} {a.count === 1 ? "rule" : "rules"}</small>
            </li>
          ))}
        </ul>
        {ready && !ai && (
          <p className="notice">
            Visual AI review is off, so logo, layout and imagery are not checked. Add <code>OPENROUTER_API_KEY</code> to{" "}
            <code>.env</code> to switch it on.
          </p>
        )}
      </section>
    </div>
  );
}
