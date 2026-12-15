// src/hooks/useOrchestratorChat.ts
import { useState, useRef, useCallback, useEffect } from "react";
function useOrchestratorChat({
  orchestratorUrl,
  apiKey,
  agentId,
  sessionStorageKey
}) {
  const storageKey = sessionStorageKey ?? (agentId ? `orchestrator-session-id:${agentId}` : "orchestrator-session-id");
  const agentPending = agentId === "";
  const [sessionId, setSessionId] = useState(() => {
    try {
      return sessionStorage.getItem(storageKey);
    } catch {
      return null;
    }
  });
  const [items, setItems] = useState([]);
  const [busy, setBusy] = useState(false);
  const [iterationLimitReached, setIterationLimitReached] = useState(false);
  const [isLoadingHistory, setIsLoadingHistory] = useState(false);
  const abortRef = useRef(null);
  const lastEventIdRef = useRef("");
  const historyLoadedRef = useRef(false);
  const h = () => ({ Authorization: `Bearer ${apiKey}`, "Content-Type": "application/json" });
  const ensureSession = useCallback(async () => {
    if (sessionId) return sessionId;
    const body = {};
    if (agentId) body.agent_id = agentId;
    const resp = await fetch(`${orchestratorUrl}/sessions`, {
      method: "POST",
      headers: h(),
      body: JSON.stringify(body)
    });
    if (!resp.ok) throw new Error(`Failed to create session: ${resp.status}`);
    const data = await resp.json();
    const sid = data.session_id;
    try {
      sessionStorage.setItem(storageKey, sid);
    } catch {
    }
    setSessionId(sid);
    return sid;
  }, [sessionId, orchestratorUrl, apiKey, agentId, storageKey]);
  const runSSEStream = useCallback(async (sid, signal, fromEventId) => {
    const headers = { Authorization: `Bearer ${apiKey}` };
    if (fromEventId) headers["Last-Event-ID"] = fromEventId;
    const streamResp = await fetch(`${orchestratorUrl}/chat/${sid}/stream`, {
      headers,
      signal
    });
    if (!streamResp.ok || !streamResp.body) {
      throw new Error(`Stream failed: ${streamResp.status}`);
    }
    const reader = streamResp.body.getReader();
    const dec = new TextDecoder();
    let buf = "", eventType = "", eventData = "", eventId = "";
    try {
      outer: while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buf += dec.decode(value, { stream: true });
        const lines = buf.split("\n");
        buf = lines.pop() ?? "";
        for (const line of lines) {
          if (line.startsWith("id: ")) eventId = line.slice(4).trim();
          else if (line.startsWith("event: ")) eventType = line.slice(7).trim();
          else if (line.startsWith("data: ")) eventData = line.slice(6).trim();
          else if (line === "" && eventType) {
            if (eventId) {
              lastEventIdRef.current = eventId;
              eventId = "";
            }
            const type = eventType;
            const raw = eventData;
            eventType = "";
            eventData = "";
            const data = raw ? JSON.parse(raw) : {};
            switch (type) {
              case "text_delta": {
                const text = data.text ?? "";
                setItems((prev) => {
                  const last = prev[prev.length - 1];
                  if (last?.kind === "text" && last.role === "assistant" && last.streaming)
                    return [...prev.slice(0, -1), { ...last, content: last.content + text }];
                  return [...prev, { kind: "text", role: "assistant", content: text, streaming: true }];
                });
                break;
              }
              case "tool_call.started":
                setItems((prev) => [...prev, {
                  kind: "tool_call",
                  call_id: data.call_id,
                  tool: data.tool,
                  args: data.args ?? {},
                  done: false
                }]);
                break;
              case "tool_call.result":
                setItems((prev) => prev.map(
                  (item) => item.kind === "tool_call" && item.call_id === data.call_id ? { ...item, result: typeof data.result === "string" ? data.result : JSON.stringify(data.result), done: true } : item
                ));
                break;
              case "approval_request.created":
                setItems((prev) => prev.some((i) => i.kind === "approval" && i.request_id === data.request_id) ? prev : [...prev, {
                  kind: "approval",
                  request_id: data.request_id,
                  tool: data.tool,
                  args: data.args ?? {},
                  risk: data.risk ?? "medium",
                  approver_role: data.approver_role ?? "",
                  state: data.risk === "high" ? "waiting_external" : "pending"
                }]);
                break;
              case "approval_request.resolved":
                setItems((prev) => prev.map(
                  (item) => item.kind === "approval" && item.request_id === data.request_id ? { ...item, state: resolvedState(data.decision), decided_by: data.decided_by } : item
                ));
                break;
              case "session.iteration_limit":
                setIterationLimitReached(true);
                break;
              case "session.completed":
              case "session.cancelled":
                setItems((prev) => prev.map(
                  (item) => item.kind === "text" && item.role === "assistant" && item.streaming ? { ...item, streaming: false } : item
                ));
                break outer;
              case "session.awaiting_input":
                break outer;
              case "error":
                setItems((prev) => [...prev, {
                  kind: "text",
                  role: "assistant",
                  content: `Error: ${data.message ?? "unknown"}`,
                  streaming: false
                }]);
                break outer;
            }
          }
        }
      }
    } finally {
      try {
        await reader.cancel();
      } catch {
      }
    }
  }, [orchestratorUrl, apiKey]);
  const openStream = useCallback((sid) => {
    if (abortRef.current) return;
    const abortCtrl = new AbortController();
    abortRef.current = abortCtrl;
    setBusy(true);
    runSSEStream(sid, abortCtrl.signal, lastEventIdRef.current || void 0).catch((err) => {
      if (err?.name !== "AbortError") {
        setItems((prev) => [...prev, {
          kind: "text",
          role: "assistant",
          content: `Error: ${err.message}`,
          streaming: false
        }]);
      }
    }).finally(() => {
      if (abortRef.current === abortCtrl) {
        setBusy(false);
        abortRef.current = null;
      }
    });
  }, [runSSEStream]);
  const loadSession = useCallback(async (sid) => {
    abortRef.current?.abort();
    abortRef.current = null;
    lastEventIdRef.current = "";
    setBusy(false);
    setIterationLimitReached(false);
    setItems([]);
    try {
      sessionStorage.setItem(storageKey, sid);
    } catch {
    }
    setSessionId(sid);
    setIsLoadingHistory(true);
    try {
      const resp = await fetch(`${orchestratorUrl}/sessions/${sid}`, { headers: h() });
      if (!resp.ok) {
        try {
          sessionStorage.removeItem(storageKey);
        } catch {
        }
        setSessionId(null);
        return;
      }
      const data = await resp.json();
      const loaded = (data.messages ?? []).filter((m) => (m.role === "user" || m.role === "assistant") && m.content).map((m) => ({ kind: "text", role: m.role, content: m.content }));
      const pending = data.pending_approval;
      if (pending) {
        loaded.push({
          kind: "approval",
          request_id: pending.request_id,
          tool: pending.tool,
          args: pending.args ?? {},
          risk: pending.risk,
          approver_role: pending.approver_role ?? "",
          state: pending.risk === "high" ? "waiting_external" : "pending",
          expires_at: pending.expires_at ?? null
        });
      }
      setItems(loaded);
      if (pending) openStream(sid);
    } finally {
      setIsLoadingHistory(false);
    }
  }, [orchestratorUrl, apiKey, storageKey, openStream]);
  useEffect(() => {
    if (historyLoadedRef.current || !sessionId) return;
    historyLoadedRef.current = true;
    loadSession(sessionId);
  }, []);
  const send = useCallback(async (text) => {
    if (!text.trim() || busy || agentPending) return;
    setItems((prev) => [...prev, { kind: "text", role: "user", content: text }]);
    setBusy(true);
    const abortCtrl = new AbortController();
    abortRef.current = abortCtrl;
    try {
      const sid = await ensureSession();
      const postResp = await fetch(`${orchestratorUrl}/chat/${sid}/message`, {
        method: "POST",
        headers: h(),
        body: JSON.stringify({ message: text })
      });
      if (!postResp.ok) throw new Error(`Send failed: ${postResp.status}`);
      await runSSEStream(sid, abortCtrl.signal);
    } catch (err) {
      if (err?.name !== "AbortError") {
        setItems((prev) => [...prev, {
          kind: "text",
          role: "assistant",
          content: `Error: ${err.message}`,
          streaming: false
        }]);
      }
    } finally {
      setBusy(false);
      abortRef.current = null;
    }
  }, [busy, agentPending, ensureSession, orchestratorUrl, apiKey, runSSEStream]);
  const confirm = useCallback(async (requestId, approved, args) => {
    if (!sessionId) return;
    setItems((prev) => prev.map(
      (item) => item.kind === "approval" && item.request_id === requestId ? { ...item, state: approved ? "approved" : "rejected" } : item
    ));
    const resp = await fetch(`${orchestratorUrl}/chat/${sessionId}/confirm`, {
      method: "POST",
      headers: h(),
      body: JSON.stringify({ approved, args: args ?? null })
    });
    if (!resp.ok) {
      setItems((prev) => prev.map(
        (item) => item.kind === "approval" && item.request_id === requestId ? { ...item, state: "pending" } : item
      ));
      const body = await resp.json().catch(() => null);
      setItems((prev) => [...prev, {
        kind: "text",
        role: "assistant",
        content: `Approval failed (${resp.status}): ${body?.detail ?? "unknown error"}`,
        streaming: false
      }]);
      return;
    }
    openStream(sessionId);
  }, [sessionId, orchestratorUrl, apiKey, openStream]);
  const withdraw = useCallback(async (requestId) => {
    if (!sessionId) return;
    const resp = await fetch(`${orchestratorUrl}/approvals/${requestId}/withdraw`, {
      method: "POST",
      headers: h()
    });
    if (!resp.ok) {
      const body = await resp.json().catch(() => null);
      setItems((prev) => [...prev, {
        kind: "text",
        role: "assistant",
        content: `Could not withdraw the request (${resp.status}): ${body?.detail ?? "unknown error"}`,
        streaming: false
      }]);
      return;
    }
    setItems((prev) => prev.map(
      (item) => item.kind === "approval" && item.request_id === requestId ? { ...item, state: "withdrawn" } : item
    ));
    openStream(sessionId);
  }, [sessionId, orchestratorUrl, apiKey, openStream]);
  const cancel = useCallback(async () => {
    if (!sessionId || !busy) return;
    abortRef.current?.abort();
    await fetch(`${orchestratorUrl}/chat/${sessionId}/cancel`, {
      method: "POST",
      headers: h()
    });
  }, [sessionId, busy, orchestratorUrl, apiKey]);
  const clear = useCallback(() => {
    abortRef.current?.abort();
    abortRef.current = null;
    lastEventIdRef.current = "";
    try {
      sessionStorage.removeItem(storageKey);
    } catch {
    }
    setSessionId(null);
    setItems([]);
    setBusy(false);
    setIterationLimitReached(false);
  }, [storageKey]);
  const summarize = useCallback(async () => {
    const parts = [];
    for (const item of items) {
      if (item.kind === "text" && item.content.trim()) {
        parts.push(`${item.role === "user" ? "User" : "Assistant"}: ${item.content.trim()}`);
      }
    }
    let history = parts.join("\n\n");
    if (history.length > 5e3) history = "[Earlier messages omitted]\n\n" + history.slice(-5e3);
    const ctxMsg = `You are resuming a conversation that hit its iteration limit. Below is the conversation history from the previous session:

${history}

Briefly acknowledge that you have this context and are ready to continue.`;
    abortRef.current?.abort();
    abortRef.current = null;
    lastEventIdRef.current = "";
    try {
      sessionStorage.removeItem(storageKey);
    } catch {
    }
    setIterationLimitReached(false);
    setItems([]);
    setBusy(true);
    const abortCtrl = new AbortController();
    abortRef.current = abortCtrl;
    try {
      const body = {};
      if (agentId) body.agent_id = agentId;
      const sessResp = await fetch(`${orchestratorUrl}/sessions`, {
        method: "POST",
        headers: h(),
        body: JSON.stringify(body)
      });
      if (!sessResp.ok) throw new Error(`Session creation failed: ${sessResp.status}`);
      const { session_id: sid } = await sessResp.json();
      try {
        sessionStorage.setItem(storageKey, sid);
      } catch {
      }
      setSessionId(sid);
      const postResp = await fetch(`${orchestratorUrl}/chat/${sid}/message`, {
        method: "POST",
        headers: h(),
        body: JSON.stringify({ message: ctxMsg })
      });
      if (!postResp.ok) throw new Error(`Send failed: ${postResp.status}`);
      await runSSEStream(sid, abortCtrl.signal);
    } catch (err) {
      if (err?.name !== "AbortError") {
        setItems((prev) => [...prev, {
          kind: "text",
          role: "assistant",
          content: `Error: ${err.message}`,
          streaming: false
        }]);
      }
    } finally {
      setBusy(false);
      abortRef.current = null;
    }
  }, [items, agentId, orchestratorUrl, apiKey, storageKey, runSSEStream]);
  return { items, busy, iterationLimitReached, agentPending, isLoadingHistory, sessionId, send, confirm, withdraw, cancel, clear, summarize, loadSession };
}
function resolvedState(decision) {
  switch (decision) {
    case "approved":
      return "approved";
    case "withdrawn":
      return "withdrawn";
    case "time_out":
      return "expired";
    default:
      return "rejected";
  }
}

// src/hooks/useOrchestratorSessions.ts
import { useState as useState2, useCallback as useCallback2, useEffect as useEffect2 } from "react";
function useOrchestratorSessions({
  orchestratorUrl,
  apiKey
}) {
  const [sessions, setSessions] = useState2([]);
  const [loading, setLoading] = useState2(false);
  const h = () => ({ Authorization: `Bearer ${apiKey}`, "Content-Type": "application/json" });
  const refresh = useCallback2(async () => {
    setLoading(true);
    try {
      const resp = await fetch(`${orchestratorUrl}/sessions`, { headers: h() });
      if (resp.ok) setSessions(await resp.json());
    } finally {
      setLoading(false);
    }
  }, [orchestratorUrl, apiKey]);
  const deleteSession = useCallback2(async (sessionId) => {
    let resp;
    try {
      resp = await fetch(`${orchestratorUrl}/sessions/${sessionId}`, { method: "DELETE", headers: h() });
    } catch (err) {
      return `Could not delete the session: ${err.message}`;
    }
    if (!resp.ok) {
      const body = await resp.json().catch(() => null);
      return body?.detail ?? `Could not delete the session (${resp.status}).`;
    }
    setSessions((prev) => prev.filter((s) => s.session_id !== sessionId));
    return null;
  }, [orchestratorUrl, apiKey]);
  useEffect2(() => {
    refresh();
  }, [refresh]);
  return { sessions, loading, refresh, deleteSession };
}

// src/components/AgentPicker.tsx
import { jsx, jsxs } from "react/jsx-runtime";
function AgentPicker({ agents, value, onChange, label = "Agent", disabled }) {
  const chosen = agents.find((a) => a.agent_id === value);
  return /* @__PURE__ */ jsxs("div", { style: { display: "flex", flexDirection: "column", gap: 4 }, children: [
    /* @__PURE__ */ jsxs("label", { style: { display: "inline-flex", alignItems: "center", gap: 8, fontSize: 13, color: "var(--text-muted, #888)" }, children: [
      label,
      /* @__PURE__ */ jsxs(
        "select",
        {
          value,
          disabled: disabled || agents.length === 0,
          onChange: (e) => onChange(e.target.value),
          style: {
            padding: "4px 8px",
            borderRadius: 6,
            border: "1px solid var(--border, #ddd)",
            background: "var(--surface, #fff)",
            color: "var(--text, inherit)",
            fontSize: 13
          },
          children: [
            !chosen && /* @__PURE__ */ jsx("option", { value: "", children: agents.length === 0 ? "No agents available" : "Choose an agent\u2026" }),
            agents.map((a) => /* @__PURE__ */ jsx("option", { value: a.agent_id, title: a.description, children: a.name }, a.agent_id))
          ]
        }
      )
    ] }),
    chosen?.description && /* @__PURE__ */ jsx("span", { style: { fontSize: 12, color: "var(--text-muted, #888)" }, children: chosen.description })
  ] });
}

// src/components/ApprovalCard.tsx
import { useState as useState3 } from "react";
import { jsx as jsx2, jsxs as jsxs2 } from "react/jsx-runtime";
function resolveFieldLabel(key, fieldLabels) {
  return fieldLabels?.[key] ?? key.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}
function resolveFieldValue(key, val, formatValue) {
  if (formatValue) return formatValue(key, val);
  if (val === null || val === void 0 || val === "") return "\u2014";
  if (typeof val === "boolean") return val ? "Yes" : "No";
  return String(val);
}
function ApprovalCard({ item, onConfirm, onWithdraw, toolLabels, fieldLabels, formatValue }) {
  const [editMode, setEditMode] = useState3(false);
  const [editedArgs, setEditedArgs] = useState3({});
  const isHigh = item.risk === "high";
  const riskColor = isHigh ? "var(--error, #e53e3e)" : "#e07b39";
  const riskLabel = isHigh ? "High risk" : "Needs approval";
  const toolLabel = toolLabels?.[item.tool] ?? item.tool.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
  const visibleArgs = Object.entries(item.args).filter(([, v]) => v !== null && v !== void 0 && v !== "");
  function startEdit() {
    const initial = {};
    for (const [k, v] of visibleArgs) initial[k] = String(v);
    setEditedArgs(initial);
    setEditMode(true);
  }
  function approveWithEdits() {
    const converted = { ...item.args };
    for (const [k, v] of Object.entries(editedArgs)) {
      const orig = item.args[k];
      if (typeof orig === "number") {
        const n = Number(v);
        converted[k] = isNaN(n) ? v : n;
      } else if (typeof orig === "boolean") {
        converted[k] = v === "true";
      } else {
        converted[k] = v;
      }
    }
    onConfirm(item.request_id, true, converted);
  }
  return /* @__PURE__ */ jsxs2("div", { style: {
    border: `1px solid ${riskColor}`,
    borderRadius: 8,
    padding: "12px 14px",
    background: "var(--surface2, #f8f8f8)",
    // Paired with the background: an app that sets neither still gets dark text on light.
    color: "var(--text, #1a1a1a)",
    maxWidth: "80%",
    fontSize: 13
  }, children: [
    /* @__PURE__ */ jsxs2("div", { style: { display: "flex", alignItems: "center", gap: 8, marginBottom: 10 }, children: [
      /* @__PURE__ */ jsx2("span", { style: {
        background: riskColor,
        color: "#fff",
        borderRadius: 4,
        padding: "2px 8px",
        fontSize: 11,
        fontWeight: 600
      }, children: riskLabel }),
      /* @__PURE__ */ jsx2("span", { style: { fontWeight: 600 }, children: toolLabel })
    ] }),
    visibleArgs.length > 0 && /* @__PURE__ */ jsx2("div", { style: { marginBottom: 12, display: "flex", flexDirection: "column", gap: 6 }, children: visibleArgs.map(([key, val]) => /* @__PURE__ */ jsxs2("div", { style: { display: "flex", gap: 8, alignItems: "center" }, children: [
      /* @__PURE__ */ jsx2("span", { style: { color: "var(--text-muted, #888)", minWidth: 130, fontSize: 12, flexShrink: 0 }, children: resolveFieldLabel(key, fieldLabels) }),
      editMode ? /* @__PURE__ */ jsx2(
        "input",
        {
          type: typeof val === "number" ? "number" : "text",
          value: editedArgs[key] ?? String(val),
          onChange: (e) => setEditedArgs((prev) => ({ ...prev, [key]: e.target.value })),
          style: {
            padding: "2px 6px",
            fontSize: 13,
            width: 200,
            border: "1px solid var(--border, #ddd)",
            borderRadius: 4,
            background: "var(--surface, #fff)",
            color: "inherit"
          }
        }
      ) : /* @__PURE__ */ jsx2("span", { style: { fontWeight: 500 }, children: resolveFieldValue(key, val, formatValue) })
    ] }, key)) }),
    item.state === "pending" && !editMode && /* @__PURE__ */ jsxs2("div", { style: { display: "flex", gap: 8, alignItems: "center" }, children: [
      /* @__PURE__ */ jsx2(Btn, { color: "#4caf50", onClick: () => onConfirm(item.request_id, true), children: "Approve" }),
      /* @__PURE__ */ jsx2(Btn, { color: "#e53e3e", onClick: () => onConfirm(item.request_id, false), children: "Reject" }),
      visibleArgs.length > 0 && /* @__PURE__ */ jsx2(Btn, { color: "#888", onClick: startEdit, children: "Edit" })
    ] }),
    item.state === "pending" && editMode && /* @__PURE__ */ jsxs2("div", { style: { display: "flex", gap: 8, alignItems: "center" }, children: [
      /* @__PURE__ */ jsx2(Btn, { color: "#4caf50", onClick: approveWithEdits, children: "Approve with changes" }),
      /* @__PURE__ */ jsx2(Btn, { color: "#888", onClick: () => setEditMode(false), children: "Cancel" })
    ] }),
    item.state === "approved" && /* @__PURE__ */ jsxs2("div", { style: { color: "var(--success, #38a169)", fontWeight: 600, fontSize: 12 }, children: [
      "\u2713 Approved",
      item.decided_by ? ` by ${item.decided_by}` : ""
    ] }),
    item.state === "rejected" && /* @__PURE__ */ jsxs2("div", { style: { color: "var(--error, #e53e3e)", fontWeight: 600, fontSize: 12 }, children: [
      "\u2717 Rejected",
      item.decided_by ? ` by ${item.decided_by}` : ""
    ] }),
    item.state === "waiting_external" && /* @__PURE__ */ jsxs2("div", { style: { display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }, children: [
      /* @__PURE__ */ jsxs2("span", { style: { color: "var(--text-muted, #888)", fontSize: 12 }, children: [
        "Waiting for ",
        item.approver_role || "external",
        " approval\u2026",
        item.expires_at ? ` Expires ${formatWhen(item.expires_at)}.` : "",
        " ",
        "The approver will see this conversation."
      ] }),
      onWithdraw && /* @__PURE__ */ jsx2(Btn, { color: "#888", onClick: () => onWithdraw(item.request_id), children: "Withdraw" })
    ] }),
    item.state === "withdrawn" && /* @__PURE__ */ jsx2("div", { style: { color: "var(--text-muted, #888)", fontWeight: 600, fontSize: 12 }, children: "Withdrawn \u2014 the action did not run" }),
    item.state === "expired" && /* @__PURE__ */ jsx2("div", { style: { color: "var(--text-muted, #888)", fontWeight: 600, fontSize: 12 }, children: "Expired before anyone decided \u2014 the action did not run" })
  ] });
}
function formatWhen(iso) {
  const d = new Date(iso);
  return isNaN(d.getTime()) ? iso : d.toLocaleString(void 0, { dateStyle: "medium", timeStyle: "short" });
}
function Btn({ color, onClick, children }) {
  return /* @__PURE__ */ jsx2(
    "button",
    {
      onClick,
      style: {
        padding: "4px 14px",
        fontSize: 12,
        background: color,
        color: "#fff",
        border: "none",
        borderRadius: 6,
        cursor: "pointer"
      },
      children
    }
  );
}

// src/components/ToolCallBadge.tsx
import { Fragment, jsx as jsx3, jsxs as jsxs3 } from "react/jsx-runtime";
var SPIN_CSS = `@keyframes orchestrator-spin { from { transform: rotate(0deg) } to { transform: rotate(360deg) } }`;
function ToolCallBadge({ item, resultPreviewLength = 60 }) {
  return /* @__PURE__ */ jsxs3(Fragment, { children: [
    /* @__PURE__ */ jsx3("style", { children: SPIN_CSS }),
    /* @__PURE__ */ jsxs3("div", { style: {
      display: "inline-flex",
      alignItems: "center",
      gap: 6,
      padding: "4px 10px",
      borderRadius: 6,
      background: "var(--surface, #f5f5f5)",
      border: "1px solid var(--border, #ddd)",
      fontSize: 12,
      color: "var(--text-muted, #666)",
      maxWidth: "80%"
    }, children: [
      !item.done ? /* @__PURE__ */ jsx3("span", { style: { animation: "orchestrator-spin 1s linear infinite", display: "inline-block" }, children: "\u27F3" }) : /* @__PURE__ */ jsx3("span", { children: "\u2713" }),
      /* @__PURE__ */ jsx3("code", { style: { fontSize: 11 }, children: item.tool }),
      item.done && item.result && /* @__PURE__ */ jsxs3("span", { style: {
        color: "var(--text-muted, #888)",
        overflow: "hidden",
        textOverflow: "ellipsis",
        whiteSpace: "nowrap",
        maxWidth: 200
      }, children: [
        "\u2192 ",
        item.result.slice(0, resultPreviewLength),
        item.result.length > resultPreviewLength ? "\u2026" : ""
      ] })
    ] })
  ] });
}

// src/utils/url.ts
function normalizeInternalPath(rawHref) {
  let href = rawHref;
  try {
    href = new URL(rawHref).pathname;
  } catch {
  }
  if (/^[a-z]/.test(href) && !href.startsWith("//")) {
    href = "/" + href;
  }
  return href;
}

// src/components/MarkdownMessage.tsx
import { Fragment as Fragment2, jsx as jsx4, jsxs as jsxs4 } from "react/jsx-runtime";
function InlineFormatted({ text, onNavigate }) {
  const parts = [];
  let remaining = text;
  let key = 0;
  while (remaining) {
    const boldMatch = remaining.match(/\*\*(.+?)\*\*/);
    const codeMatch = remaining.match(/`(.+?)`/);
    const linkMatch = remaining.match(/\[([^\]]+)\]\(([^)\s]+)\)/);
    const first = [boldMatch, codeMatch, linkMatch].filter(Boolean).sort((a, b) => (a.index ?? 0) - (b.index ?? 0))[0];
    if (!first) {
      parts.push(remaining);
      break;
    }
    const idx = first.index ?? 0;
    if (idx > 0) parts.push(remaining.slice(0, idx));
    if (first === boldMatch) {
      parts.push(/* @__PURE__ */ jsx4("strong", { children: first[1] }, key++));
    } else if (first === codeMatch) {
      parts.push(
        /* @__PURE__ */ jsx4("code", { style: { background: "var(--surface, #f5f5f5)", color: "var(--text, #1a1a1a)", padding: "1px 4px", borderRadius: 3, fontSize: 12 }, children: first[1] }, key++)
      );
    } else if (first === linkMatch) {
      const href = normalizeInternalPath(linkMatch[2]);
      if (href.startsWith("/") && onNavigate) {
        parts.push(
          /* @__PURE__ */ jsx4(
            "a",
            {
              href,
              onClick: (e) => {
                e.preventDefault();
                onNavigate(href);
              },
              style: { color: "var(--primary, #3b82f6)", textDecoration: "underline", cursor: "pointer" },
              children: linkMatch[1]
            },
            key++
          )
        );
      } else {
        parts.push(
          /* @__PURE__ */ jsx4("a", { href, style: { color: "var(--primary, #3b82f6)", textDecoration: "underline" }, children: linkMatch[1] }, key++)
        );
      }
    }
    remaining = remaining.slice(idx + first[0].length);
  }
  return /* @__PURE__ */ jsx4(Fragment2, { children: parts });
}
function renderMarkdown(text, onNavigate) {
  const lines = text.split("\n");
  const elements = [];
  let i = 0;
  while (i < lines.length) {
    const line = lines[i];
    if (line.includes("|") && i + 1 < lines.length && /^\|?[\s\-:|]+\|?$/.test(lines[i + 1])) {
      const headers = line.split("|").map((s) => s.trim()).filter(Boolean);
      i += 2;
      const rows = [];
      while (i < lines.length && lines[i].includes("|")) {
        rows.push(lines[i].split("|").map((s) => s.trim()).filter(Boolean));
        i++;
      }
      elements.push(
        /* @__PURE__ */ jsxs4("table", { style: { borderCollapse: "collapse", margin: "8px 0", fontSize: 13, width: "100%" }, children: [
          /* @__PURE__ */ jsx4("thead", { children: /* @__PURE__ */ jsx4("tr", { children: headers.map((h, j) => /* @__PURE__ */ jsx4("th", { style: { border: "1px solid var(--border, #ddd)", padding: "4px 8px", textAlign: "left", background: "var(--surface, #f5f5f5)", color: "var(--text, #1a1a1a)", fontWeight: 600 }, children: /* @__PURE__ */ jsx4(InlineFormatted, { text: h, onNavigate }) }, j)) }) }),
          /* @__PURE__ */ jsx4("tbody", { children: rows.map((row, ri) => /* @__PURE__ */ jsx4("tr", { children: row.map((cell, ci) => /* @__PURE__ */ jsx4("td", { style: { border: "1px solid var(--border, #ddd)", padding: "4px 8px" }, children: /* @__PURE__ */ jsx4(InlineFormatted, { text: cell, onNavigate }) }, ci)) }, ri)) })
        ] }, `t${i}`)
      );
      continue;
    }
    if (!line.trim()) {
      elements.push(/* @__PURE__ */ jsx4("div", { style: { height: 8 } }, `s${i}`));
      i++;
      continue;
    }
    const hm = line.match(/^(#{1,3})\s+(.+)$/);
    if (hm) {
      const size = hm[1].length === 1 ? 16 : hm[1].length === 2 ? 14 : 13;
      elements.push(
        /* @__PURE__ */ jsx4("div", { style: { fontWeight: 600, fontSize: size, margin: "6px 0" }, children: /* @__PURE__ */ jsx4(InlineFormatted, { text: hm[2], onNavigate }) }, `h${i}`)
      );
      i++;
      continue;
    }
    if (/^\s*[-*]\s/.test(line)) {
      elements.push(
        /* @__PURE__ */ jsxs4("div", { style: { paddingLeft: 16 }, children: [
          "\u2022 ",
          /* @__PURE__ */ jsx4(InlineFormatted, { text: line.replace(/^\s*[-*]\s/, ""), onNavigate })
        ] }, `l${i}`)
      );
      i++;
      continue;
    }
    const nm = line.match(/^\s*(\d+)\.\s(.+)$/);
    if (nm) {
      elements.push(
        /* @__PURE__ */ jsxs4("div", { style: { paddingLeft: 16 }, children: [
          nm[1],
          ". ",
          /* @__PURE__ */ jsx4(InlineFormatted, { text: nm[2], onNavigate })
        ] }, `n${i}`)
      );
      i++;
      continue;
    }
    elements.push(
      /* @__PURE__ */ jsx4("div", { children: /* @__PURE__ */ jsx4(InlineFormatted, { text: line, onNavigate }) }, `p${i}`)
    );
    i++;
  }
  return /* @__PURE__ */ jsx4(Fragment2, { children: elements });
}
function MarkdownMessage({ content, onNavigate }) {
  return /* @__PURE__ */ jsx4(Fragment2, { children: renderMarkdown(content, onNavigate) });
}
export {
  AgentPicker,
  ApprovalCard,
  MarkdownMessage,
  ToolCallBadge,
  normalizeInternalPath,
  renderMarkdown,
  useOrchestratorChat,
  useOrchestratorSessions
};
//# sourceMappingURL=index.mjs.map