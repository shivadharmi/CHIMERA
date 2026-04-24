// content.ts — runs in every page the user (or our test harness)
// navigates to. Minimal job: announce our presence to the background
// service worker so it knows which tabs are inspectable, and listen
// for synchronous DOM queries the SW passes through.
//
// Most real work happens in background.ts via chrome.debugger (CDP).
// This file exists so the Python-side `browser-ext` adapter can verify
// the extension is loaded on the target page before starting a run.

interface PingMessage {
  kind: "chimera.ping";
}

interface PongMessage {
  kind: "chimera.pong";
  url: string;
  title: string;
}

chrome.runtime.onMessage.addListener(
  (message: unknown, _sender, sendResponse) => {
    if (
      message &&
      typeof message === "object" &&
      (message as PingMessage).kind === "chimera.ping"
    ) {
      const pong: PongMessage = {
        kind: "chimera.pong",
        url: location.href,
        title: document.title,
      };
      sendResponse(pong);
      return true; // keep the channel open for async sendResponse
    }
    return false;
  },
);
