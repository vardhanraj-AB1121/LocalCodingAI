import type { StreamEvent } from "./types";

/** Parse newline-delimited JSON, including lines split across network chunks. */
export async function readEventStream(
  response: Response,
  onEvent: (event: StreamEvent) => void,
): Promise<void> {
  if (!response.body) throw new Error("No stream returned by the backend");
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let receivedDone = false;

  function parseLine(line: string) {
    if (!line.trim()) return;
    let event: StreamEvent;
    try {
      event = JSON.parse(line) as StreamEvent;
    } catch {
      throw new Error("The backend returned invalid streaming data");
    }
    if (event.type === "done") receivedDone = true;
    onEvent(event);
  }

  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      let newline = buffer.indexOf("\n");
      while (newline !== -1) {
        parseLine(buffer.slice(0, newline));
        buffer = buffer.slice(newline + 1);
        newline = buffer.indexOf("\n");
      }
    }
    buffer += decoder.decode();
    if (buffer.trim()) parseLine(buffer);
    if (!receivedDone) throw new Error("Stream ended without a completion event");
  } finally {
    reader.releaseLock();
  }
}
