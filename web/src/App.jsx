import { useEffect, useState } from "react";
import { Renderer } from "@openuidev/react-lang";
import { openuiLibrary } from "@openuidev/react-ui/genui-lib";

export function App() {
  const [examples, setExamples] = useState([]);
  const [draft, setDraft] = useState("");
  const [turns, setTurns] = useState([]);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    fetch("/api/examples")
      .then((response) => response.json())
      .then((payload) => setExamples(payload.examples || []))
      .catch(() => setExamples([]));
  }, []);

  async function ask(message) {
    const text = message.trim();
    if (!text || busy) return;
    setDraft("");
    setBusy(true);
    const assistant = { role: "assistant", text: "", streaming: true };
    setTurns((current) => [...current, { role: "user", text }, assistant]);
    try {
      const response = await fetch("/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message: text }),
      });
      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      let full = "";
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const parts = buffer.split("\n\n");
        buffer = parts.pop() || "";
        for (const part of parts) {
          const line = part.split("\n").find((item) => item.startsWith("data:"));
          if (!line) continue;
          const payload = JSON.parse(line.slice(5).trim());
          if (payload.text) {
            full += payload.text;
            const snapshot = full;
            setTurns((current) =>
              current.map((turn, index) =>
                index === current.length - 1 ? { ...turn, text: snapshot, streaming: true } : turn,
              ),
            );
          }
        }
      }
      setTurns((current) =>
        current.map((turn, index) =>
          index === current.length - 1 ? { ...turn, text: full, streaming: false } : turn,
        ),
      );
    } catch (error) {
      setTurns((current) =>
        current.map((turn, index) =>
          index === current.length - 1
            ? { ...turn, text: "", streaming: false, failed: String(error) }
            : turn,
        ),
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="shell">
      <aside>
        <p className="mark">Metrics</p>
        <h1>Ask the warehouse.</h1>
        <p className="lede">
          Answers come from named metrics on the dbt models. The reply is a chart or a table.
        </p>
        <ul>
          {examples.map((example) => (
            <li key={example}>
              <button type="button" onClick={() => ask(example)} disabled={busy}>
                {example}
              </button>
            </li>
          ))}
        </ul>
      </aside>
      <main>
        <div className="transcript">
          {turns.length === 0 ? (
            <p className="empty">Pick a question, or type one about revenue, orders, customers, or MRR.</p>
          ) : null}
          {turns.map((turn, index) =>
            turn.role === "user" ? (
              <p className="user" key={index}>
                {turn.text}
              </p>
            ) : (
              <div className="assistant" key={index}>
                {turn.failed ? <p className="failed">{turn.failed}</p> : null}
                {turn.text ? (
                  <Renderer library={openuiLibrary} response={turn.text} isStreaming={turn.streaming} />
                ) : null}
              </div>
            ),
          )}
        </div>
        <form
          onSubmit={(event) => {
            event.preventDefault();
            ask(draft);
          }}
        >
          <label htmlFor="question">Metric question</label>
          <div className="composer">
            <input
              id="question"
              value={draft}
              onChange={(event) => setDraft(event.target.value)}
              placeholder="What is completed revenue by month in 2025?"
              disabled={busy}
            />
            <button type="submit" disabled={busy || !draft.trim()}>
              {busy ? "Asking" : "Ask"}
            </button>
          </div>
        </form>
      </main>
    </div>
  );
}
