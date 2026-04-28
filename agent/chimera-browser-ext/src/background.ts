// background.ts — MV3 service worker for chimera-browser-ext.
//
// Responsibilities:
//   * Maintain a long-lived WebSocket connection to the Python core
//     (address + token provided via chrome.storage.local under key
//     "chimera.relay"; the browser_ext client writes this at setup).
//   * Receive JSON-RPC-shaped messages over the socket, each naming a
//     method from proto/browser_ext.proto, and reply in kind.
//   * Drive the attached tab via chrome.debugger (CDP).
//   * Forward Runtime.consoleAPICalled / Log.entryAdded events as a
//     stream when the Python side has requested StreamConsoleMessages.
//
// The wire format is deliberately JSON rather than gRPC-Web: MV3
// service workers can't easily run a gRPC-Web client, and a small
// hand-rolled JSON-RPC that names the proto methods keeps the Python
// client simple. If we later add a gRPC-Web bridge this file becomes
// the only place that cares.

type JsonRpcRequest = {
  id: string;
  method: string;
  params: Record<string, unknown>;
};

type JsonRpcResponse = {
  id: string;
  result?: unknown;
  error?: { code: string; message: string };
};

type RelayConfig = {
  url: string;   // ws://127.0.0.1:<port>/relay
  token: string; // Bearer token expected in the first frame
};

interface AttachedTarget {
  tabId: number;
  targetId: string;
  debuggee: chrome.debugger.Debuggee;
  consoleSubscribers: Set<(evt: ConsoleMessage) => void>;
}

interface ConsoleMessage {
  timestamp: number;
  level: string;
  text: string;
  args: unknown[];
  sourceUrl: string;
  line: number;
  column: number;
  stack: Array<{ functionName: string; url: string; line: number; column: number }>;
}

const PROTOCOL_VERSION = "1.0";

// Hardcoded localhost defaults. The relay is bound to 127.0.0.1, so
// the trust boundary is the local user, not the token. A researcher
// can still override by writing {"chimera.relay": {"url":..., "token":...}}
// into chrome.storage.local — the stored config takes priority.
const DEFAULT_RELAY_URL = "ws://127.0.0.1:7145/relay";
const DEFAULT_RELAY_TOKEN = "chimera-localhost-dev";

const targets = new Map<string, AttachedTarget>();

let socket: WebSocket | null = null;
let reconnectTimer: number | undefined;

// --------------------------------------------------------------------
// Config load + connect
// --------------------------------------------------------------------

async function loadRelayConfig(): Promise<RelayConfig> {
  // Researcher tool: localhost-only, fixed default. To target a
  // different port/token, edit DEFAULT_RELAY_URL / DEFAULT_RELAY_TOKEN
  // above and rebuild — no chrome.storage paste workflow.
  return { url: DEFAULT_RELAY_URL, token: DEFAULT_RELAY_TOKEN };
}

async function ensureSocket(): Promise<void> {
  if (socket && socket.readyState === WebSocket.OPEN) return;
  const cfg = await loadRelayConfig();

  socket = new WebSocket(cfg.url);
  socket.onopen = () => {
    console.info("chimera-ext: relay connected");
    socket?.send(
      JSON.stringify({ type: "hello", version: PROTOCOL_VERSION, token: cfg.token }),
    );
  };
  socket.onmessage = async (event) => {
    try {
      const request = JSON.parse(event.data) as JsonRpcRequest;
      const response = await handleRequest(request);
      socket?.send(JSON.stringify(response));
    } catch (error) {
      console.error("chimera-ext: malformed message or handler error", error);
    }
  };
  socket.onclose = () => {
    console.warn("chimera-ext: relay closed; reconnecting");
    scheduleReconnect();
  };
  socket.onerror = (error) => {
    console.error("chimera-ext: relay error", error);
    socket?.close();
  };
}

function scheduleReconnect(): void {
  if (reconnectTimer !== undefined) return;
  reconnectTimer = self.setTimeout(async () => {
    reconnectTimer = undefined;
    await ensureSocket();
  }, 2000);
}

// --------------------------------------------------------------------
// JSON-RPC handlers — one per browser_ext.proto method
// --------------------------------------------------------------------

async function handleRequest(request: JsonRpcRequest): Promise<JsonRpcResponse> {
  try {
    const result = await dispatch(request.method, request.params);
    return { id: request.id, result };
  } catch (error) {
    return {
      id: request.id,
      error: {
        code: "INTERNAL",
        message: error instanceof Error ? error.message : String(error),
      },
    };
  }
}

async function dispatch(method: string, params: Record<string, unknown>): Promise<unknown> {
  switch (method) {
    case "Health":
      return health();
    case "AttachTarget":
      return attachTarget(params);
    case "DetachTarget":
      return detachTarget(params);
    case "Navigate":
      return navigate(params);
    case "Evaluate":
      return evaluate(params);
    case "QuerySelector":
      return querySelector(params);
    case "StreamConsoleMessages:start":
      return startConsoleStream(params);
    case "StreamConsoleMessages:stop":
      return stopConsoleStream(params);
    default:
      throw new Error(`unknown method: ${method}`);
  }
}

function health() {
  return {
    agentName: "chimera-browser-ext",
    version: "0.1.0",
    capabilities: ["CAPABILITY_CDP", "CAPABILITY_CONSOLE"],
  };
}

async function attachTarget(params: Record<string, unknown>) {
  const tab = await resolveTab(params);
  const debuggee: chrome.debugger.Debuggee = { tabId: tab.id! };
  await chrome.debugger.attach(debuggee, PROTOCOL_VERSION);
  const targetId = `tab-${tab.id}`;
  targets.set(targetId, {
    tabId: tab.id!,
    targetId,
    debuggee,
    consoleSubscribers: new Set(),
  });

  // Enable Runtime + Log so we can stream console events later.
  await chrome.debugger.sendCommand(debuggee, "Runtime.enable");
  await chrome.debugger.sendCommand(debuggee, "Log.enable");

  return { targetId, tabId: tab.id!, currentUrl: tab.url ?? "" };
}

async function detachTarget(params: Record<string, unknown>) {
  const targetId = stringParam(params, "target_id");
  const attached = targets.get(targetId);
  if (!attached) return {};
  await chrome.debugger.detach(attached.debuggee);
  targets.delete(targetId);
  return {};
}

async function navigate(params: Record<string, unknown>) {
  const attached = requireTarget(params);
  const url = stringParam(params, "url");
  const result = (await chrome.debugger.sendCommand(
    attached.debuggee,
    "Page.navigate",
    { url },
  )) as { frameId: string; errorText?: string };
  if (result.errorText) {
    throw new Error(`Page.navigate: ${result.errorText}`);
  }
  // Wait for the load event (best-effort; a fuller lifecycle model
  // lives in the Python adapter).
  await waitForLoad(attached);
  const tab = await chrome.tabs.get(attached.tabId);
  return {
    finalUrl: tab.url ?? url,
    responseStatus: 0,
    completedAt: new Date().toISOString(),
  };
}

async function evaluate(params: Record<string, unknown>) {
  const attached = requireTarget(params);
  const expression = stringParam(params, "expression");
  const returnByValue = (params["return_by_value"] ?? true) !== false;
  const awaitPromise = (params["await_promise"] ?? true) !== false;
  const result = (await chrome.debugger.sendCommand(
    attached.debuggee,
    "Runtime.evaluate",
    { expression, returnByValue, awaitPromise },
  )) as {
    result: { value?: unknown; objectId?: string };
    exceptionDetails?: { text: string; stackTrace?: { callFrames: Array<Record<string, unknown>> } };
  };
  if (result.exceptionDetails) {
    return {
      value: null,
      thrown: true,
      exceptionText: result.exceptionDetails.text,
      exceptionStack:
        result.exceptionDetails.stackTrace?.callFrames.map((f) =>
          `${f.functionName ?? "<anon>"} ${f.url ?? ""}:${f.lineNumber ?? 0}`,
        ) ?? [],
    };
  }
  return {
    value: result.result?.value ?? null,
    objectId: result.result?.objectId ?? "",
    thrown: false,
  };
}

async function querySelector(params: Record<string, unknown>) {
  const attached = requireTarget(params);
  const selector = stringParam(params, "selector");
  // Implemented via Runtime.evaluate so we can return a useful
  // description even when DOM.getDocument is expensive.
  const js = `(() => {
    const el = document.querySelector(${JSON.stringify(selector)});
    if (!el) return null;
    const attrs = {};
    for (const a of el.attributes) attrs[a.name] = a.value;
    return {
      matched: true,
      outerHtmlExcerpt: (el.outerHTML || "").slice(0, 2048),
      innerTextExcerpt: (el.innerText || "").slice(0, 4096),
      attributes: attrs,
    };
  })()`;
  const eval_ = (await chrome.debugger.sendCommand(
    attached.debuggee,
    "Runtime.evaluate",
    { expression: js, returnByValue: true, awaitPromise: false },
  )) as { result: { value?: unknown } };
  const val = eval_.result?.value;
  if (!val) return { matched: false };
  return val;
}

async function startConsoleStream(params: Record<string, unknown>) {
  const attached = requireTarget(params);
  const levels = new Set((params["level_filter"] as string[] | undefined) ?? []);
  const subscriber = (evt: ConsoleMessage) => {
    if (levels.size && !levels.has(evt.level)) return;
    socket?.send(
      JSON.stringify({
        event: "ConsoleMessage",
        target_id: attached.targetId,
        message: evt,
      }),
    );
  };
  attached.consoleSubscribers.add(subscriber);
  return { subscribed: true };
}

async function stopConsoleStream(params: Record<string, unknown>) {
  const attached = requireTarget(params);
  attached.consoleSubscribers.clear();
  return {};
}

// --------------------------------------------------------------------
// CDP event plumbing
// --------------------------------------------------------------------

chrome.debugger.onEvent.addListener((source, method, rawParams) => {
  const attached = [...targets.values()].find((t) => t.tabId === source.tabId);
  if (!attached) return;

  if (method === "Runtime.consoleAPICalled") {
    const params = (rawParams ?? {}) as {
      type: string;
      args: Array<{ value?: unknown; description?: string }>;
      timestamp: number;
      stackTrace?: { callFrames: Array<Record<string, unknown>> };
    };
    const message: ConsoleMessage = {
      timestamp: params.timestamp ?? Date.now(),
      level: params.type ?? "log",
      text: params.args.map((a) => (a.value ?? a.description ?? "")).join(" "),
      args: params.args.map((a) => a.value ?? a.description ?? null),
      sourceUrl: "",
      line: 0,
      column: 0,
      stack:
        params.stackTrace?.callFrames?.map((f) => ({
          functionName: String(f.functionName ?? ""),
          url: String(f.url ?? ""),
          line: Number(f.lineNumber ?? 0),
          column: Number(f.columnNumber ?? 0),
        })) ?? [],
    };
    for (const fn of attached.consoleSubscribers) fn(message);
  }
});

chrome.debugger.onDetach.addListener((source) => {
  for (const [id, attached] of targets.entries()) {
    if (attached.tabId === source.tabId) targets.delete(id);
  }
});

// --------------------------------------------------------------------
// Helpers
// --------------------------------------------------------------------

async function resolveTab(params: Record<string, unknown>): Promise<chrome.tabs.Tab> {
  const tabId = params["tab_id"];
  if (typeof tabId === "number") {
    return await chrome.tabs.get(tabId);
  }
  const urlPrefix = params["url_prefix"];
  if (typeof urlPrefix === "string" && urlPrefix) {
    const all = await chrome.tabs.query({});
    const match = all.find((t) => (t.url ?? "").startsWith(urlPrefix));
    if (!match) throw new Error(`no tab whose url starts with ${urlPrefix}`);
    return match;
  }
  throw new Error("AttachTarget: one of tab_id or url_prefix must be provided");
}

function requireTarget(params: Record<string, unknown>): AttachedTarget {
  const id = stringParam(params, "target_id");
  const attached = targets.get(id);
  if (!attached) throw new Error(`unknown target_id: ${id}`);
  return attached;
}

function stringParam(params: Record<string, unknown>, key: string): string {
  const v = params[key];
  if (typeof v !== "string") throw new Error(`missing or non-string param: ${key}`);
  return v;
}

async function waitForLoad(attached: AttachedTarget): Promise<void> {
  await new Promise<void>((resolve) => {
    const onUpdated = (
      tabId: number,
      changeInfo: chrome.tabs.TabChangeInfo,
    ) => {
      if (tabId === attached.tabId && changeInfo.status === "complete") {
        chrome.tabs.onUpdated.removeListener(onUpdated);
        resolve();
      }
    };
    chrome.tabs.onUpdated.addListener(onUpdated);
    setTimeout(() => {
      chrome.tabs.onUpdated.removeListener(onUpdated);
      resolve();
    }, 30000);
  });
}

// Kick off.
chrome.runtime.onInstalled.addListener(() => ensureSocket());
chrome.runtime.onStartup.addListener(() => ensureSocket());
ensureSocket();
