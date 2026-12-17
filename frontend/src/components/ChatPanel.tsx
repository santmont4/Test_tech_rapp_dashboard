import { useEffect, useRef, useState } from "react";
import { ApiError, api } from "../api/client";
import type { ChatResponse, Range } from "../api/types";
import { fmtDateTime } from "../lib/format";

interface Message {
  role: "user" | "bot";
  text: string;
  response?: ChatResponse;
  error?: boolean;
}

const START_SUGGESTIONS = ["Dame un resumen", "¿Hubo algo inusual?", "¿Qué datos hay?"];

/** Botón flotante y panel de chat. Envía el rango visible del panel con cada pregunta. */
export function ChatPanel({
  open,
  onOpen,
  onClose,
  range,
}: {
  open: boolean;
  onOpen: () => void;
  onClose: () => void;
  range: Range | null;
}) {
  const [messages, setMessages] = useState<Message[]>([
    {
      role: "bot",
      text: "Hola. Pregúntame sobre las tiendas visibles del rango que estás viendo. Respondo por reglas, solo con datos del panel.",
    },
  ]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const listRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    listRef.current?.scrollTo({ top: listRef.current.scrollHeight });
  }, [messages, open]);
  useEffect(() => {
    if (open) inputRef.current?.focus();
  }, [open]);

  const send = async (text: string) => {
    const message = text.trim();
    if (!message || busy) return;
    setInput("");
    setMessages((m) => [...m, { role: "user", text: message }]);
    setBusy(true);
    try {
      const response = await api.chat(message, range);
      setMessages((m) => [...m, { role: "bot", text: response.answer, response }]);
    } catch (err) {
      const text =
        err instanceof ApiError && err.status === 429
          ? `Vas muy rápido: ${err.message}`
          : err instanceof ApiError
            ? err.message
            : "No pude responder por un error inesperado. Intenta de nuevo.";
      setMessages((m) => [...m, { role: "bot", text, error: true }]);
    } finally {
      setBusy(false);
    }
  };

  const last = [...messages].reverse().find((m) => m.response)?.response;
  const suggestions = last?.suggestions ?? START_SUGGESTIONS;

  if (!open) {
    return (
      <button className="chat-fab" onClick={onOpen} aria-label="Abrir el chat">
        💬 <span>Preguntar</span>
      </button>
    );
  }
  return (
    <section className="chat-panel" role="dialog" aria-label="Chat sobre los datos">
      <header className="chat-header">
        <div>
          <strong>Asistente de datos</strong>
          {range && (
            <div className="muted small">
              Rango visible: {fmtDateTime(range.from)} – {fmtDateTime(range.to)}
            </div>
          )}
        </div>
        <button className="icon-button" onClick={onClose} aria-label="Cerrar el chat">
          ✕
        </button>
      </header>
      <div className="chat-messages" ref={listRef} aria-live="polite">
        {messages.map((m, i) => (
          <div
            key={i}
            className={`bubble ${m.role} ${m.error ? "error" : ""} ${m.response && !m.response.found ? "not-found" : ""}`}
          >
            <p>{m.text}</p>
            {m.response && (
              <p className="bubble-meta">
                {m.response.range_used &&
                  `Rango usado: ${fmtDateTime(m.response.range_used.from)} – ${fmtDateTime(m.response.range_used.to)}. `}
                {m.response.source.length > 0 && `Fuente: ${m.response.source.join(", ")}.`}
              </p>
            )}
          </div>
        ))}
        {busy && (
          <div className="bubble bot" role="status">
            <span className="spinner" aria-hidden="true" /> Pensando…
          </div>
        )}
      </div>
      <div className="chat-suggestions" aria-label="Preguntas sugeridas">
        {suggestions.map((s) => (
          <button key={s} className="suggestion" onClick={() => send(s)} disabled={busy}>
            {s}
          </button>
        ))}
      </div>
      <form
        className="chat-input"
        onSubmit={(e) => {
          e.preventDefault();
          send(input);
        }}
      >
        <label className="sr-only" htmlFor="chat-input">
          Tu pregunta
        </label>
        <input
          id="chat-input"
          ref={inputRef}
          value={input}
          maxLength={500}
          placeholder="Ej.: ¿cuál fue la mayor caída?"
          onChange={(e) => setInput(e.target.value)}
        />
        <button className="button primary" type="submit" disabled={busy || !input.trim()}>
          Enviar
        </button>
      </form>
    </section>
  );
}
