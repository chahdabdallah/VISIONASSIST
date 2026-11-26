import { useState } from "react";
import type { FormEvent } from "react";

// Typed messages from the helper. The phone reads each one aloud with its
// own voice and shows it on screen; useful when talking is not practical.

export interface SentMessage {
  id: number;
  text: string;
  language: "en" | "fr";
  at: Date;
}

const QUICK_PHRASES: Record<"en" | "fr", string[]> = {
  en: ["Stop!", "Wait here.", "Turn left.", "Turn right.", "Step ahead, be careful.", "You are doing great."],
  fr: ["Stop !", "Attendez ici.", "Tournez à gauche.", "Tournez à droite.", "Marche devant, attention.", "Vous vous débrouillez très bien."],
};

const MAX_LENGTH = 200;

export default function HelperMessages({ onSend, sent, disabled }: { onSend: (text: string, language: "en" | "fr") => Promise<boolean>; sent: SentMessage[]; disabled: boolean }) {
  const [text, setText] = useState("");
  const [language, setLanguage] = useState<"en" | "fr">("en");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState("");

  async function send(value: string) {
    const message = value.trim();
    if (!message || sending) return;
    setSending(true);
    setError("");
    const ok = await onSend(message.slice(0, MAX_LENGTH), language);
    setSending(false);
    if (ok) setText("");
    else setError("The message could not be sent. Check that the phone is connected.");
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void send(text);
  }

  return <section className="helper-messages" aria-labelledby="helper-messages-title">
    <div className="helper-call-head">
      <h2 id="helper-messages-title">Send a spoken message</h2>
      <div className="message-language" role="group" aria-label="Message language">
        <button type="button" aria-pressed={language === "en"} onClick={() => setLanguage("en")}>EN</button>
        <button type="button" aria-pressed={language === "fr"} onClick={() => setLanguage("fr")}>FR</button>
      </div>
    </div>
    <div className="quick-phrases" role="group" aria-label="Quick phrases">
      {QUICK_PHRASES[language].map((phrase) => <button key={phrase} type="button" disabled={disabled || sending} onClick={() => void send(phrase)}>{phrase}</button>)}
    </div>
    <form className="message-form" onSubmit={submit}>
      <label htmlFor="helper-message-text">Message</label>
      <div className="message-form-row">
        <input id="helper-message-text" value={text} maxLength={MAX_LENGTH} onChange={(event) => setText(event.target.value)} placeholder={language === "fr" ? "Ex. : La porte est à votre droite." : "e.g. The door is on your right."} disabled={disabled} autoComplete="off" />
        <button type="submit" disabled={disabled || sending || !text.trim()}>{sending ? "Sending…" : "Send"}</button>
      </div>
    </form>
    {error && <p role="alert" className="live-viewer-error">{error}</p>}
    {sent.length > 0 && <ol className="sent-messages" aria-label="Messages sent">
      {sent.map((message) => <li key={message.id}><time dateTime={message.at.toISOString()}>{message.at.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}</time> <span>{message.text}</span></li>)}
    </ol>}
    <p className="helper-call-note">The phone reads the message aloud with its own voice and shows it on screen.</p>
  </section>;
}
