import { Check, ChevronDown, ChevronRight, Clock, Loader2, MessageSquare, Minus, Plug, Undo2, Unplug, X, XCircle } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import { useI18n } from "@/i18n";
import { clock, describeCounts, isOpen, isSendKey, say, type AgentRequest, type LocalAgentStatus } from "@/lib/agent-requests";
import { useFloatingDrag } from "@/lib/useFloatingDrag";
import { cn } from "@/lib/utils";

/** The "ask the AI" panel: what is picked, a box to say what to do with it, and the requests sent so far with their state.
 * Sending queues the request in the editor; whatever AI is connected to it takes it and edits the notebook, and the model
 * updates on the page as it goes.  The panel says whether any AI is connected, so a request does not wait unseen. */
export function AskAiPanel({
  open,
  targets,
  requests,
  loaded,
  agents,
  localAgent,
  onLocalAgent,
  onSubmit,
  onCancel,
  onClose,
  onOpen,
}: {
  open: boolean;
  /** What is picked, in words ("1 个面"); empty: nothing picked. */
  targets: string;
  requests: readonly AgentRequest[];
  /** Whether the list the page opened with has arrived: requests finished before that count as seen (no pop-up on reload). */
  loaded: boolean;
  /** How many AIs listen for requests (null: not known yet). */
  agents: number | null;
  /** The agents installed on this computer and the one the editor runs (null: not known yet). */
  localAgent: LocalAgentStatus | null;
  /** Connect an agent of this computer (its id) or disconnect the one connected. */
  onLocalAgent: (action: "connect" | "disconnect", id?: string) => Promise<void>;
  /** Send the note; resolves when the server has taken it (the agent then runs on its own). */
  onSubmit: (note: string) => Promise<void>;
  /** Take back a request no AI has taken yet. */
  onCancel: (id: number) => Promise<void>;
  onClose: () => void;
  /** Bring the box back (the panel stays up for results after it was closed). */
  onOpen: () => void;
}) {
  const { t } = useI18n();
  const [note, setNote] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const box = useRef<HTMLTextAreaElement>(null);
  useEffect(() => {
    if (open) box.current?.focus();
  }, [open]);
  const recent = requests.slice(-20).reverse();
  const working = requests.some(isOpen); // waiting for an AI or being worked on: the panel keeps showing it
  const [seenUntil, setSeenUntil] = useState<number | null>(null);
  useEffect(() => {
    if (loaded && seenUntil === null) setSeenUntil(requests.reduce((top, item) => (!isOpen(item) ? Math.max(top, item.id) : top), 0));
  }, [loaded, seenUntil, requests]);
  const [expanded, setExpanded] = useState<Record<number, boolean>>({});
  const [showOlder, setShowOlder] = useState(false);
  const [now, setNow] = useState(() => Date.now() / 1000);
  useEffect(() => {
    if (!working) return;
    const tick = window.setInterval(() => setNow(Date.now() / 1000), 1000);
    return () => window.clearInterval(tick);
  }, [working]);
  // Folded to a small bar at the corner (minimise, or close while the agent still works): out of the way, still showing it moves.
  const [collapsed, setCollapsed] = useState(false);
  const panelDrag = useFloatingDrag("sca.floating.ask-ai.at");
  useEffect(() => {
    if (open) setCollapsed(false); // asking again brings the whole panel back
  }, [open]);
  // A request that finished stays in view until the person closes the panel: the agent's sentence is the answer they wait for.
  const seen = seenUntil ?? Infinity; // until the first list arrives nothing counts as new
  const unseen = requests.some((item) => !isOpen(item) && item.id > seen);
  const unseenCount = requests.filter((item) => !isOpen(item) && item.id > seen).length;
  if (!open && !working && !unseen) return null;
  const markSeen = () => setSeenUntil(requests.reduce((top, item) => (!isOpen(item) ? Math.max(top, item.id) : top), seenUntil ?? 0));
  const close = () => {
    markSeen();
    setCollapsed(working); // the agent still works: fold to the bar instead of hiding what it is doing
    onClose();
  };
  const minimise = () => {
    setCollapsed(true);
    onClose();
  };

  if (collapsed) {
    const current = requests.find((item) => item.state === "working") ?? requests.find((item) => item.state === "waiting");
    const phase = current?.phases?.[Math.min(current.phase ?? 0, (current.phases?.length ?? 1) - 1)];
    return (
      <button
        type="button"
        className="pointer-events-auto absolute bottom-24 right-3 z-30 flex items-center gap-2 border-2 border-focus bg-background px-3 py-1.5 text-[12px] shadow-lg hover:bg-accent"
        title={t("Show the AI panel")}
        // the bar sits where the panel was moved to (both are anchored at the same corner)
        style={panelDrag.bind.style}
        data-testid="ask-ai-bar"
        onClick={() => setCollapsed(false)}
      >
        {current?.state === "waiting" ? (
          <>
            <Clock className="size-3.5 text-focus" />
            <span>{agents === 0 ? t("No AI connected: the request waits") : t("Waiting for an AI to take it")}</span>
          </>
        ) : current ? (
          <>
            <Loader2 className="size-3.5 animate-spin text-focus" />
            <span>{t("AI is working")}</span>
            {phase && <span className="text-focus">· {t(phase)}</span>}
            <span className="tabular-nums text-muted-foreground">· {clock(now - current.created)}</span>
          </>
        ) : (
          <>
            <Check className="size-3.5 text-pass" />
            <span>{t("{{count}} new results", { count: unseenCount })}</span>
          </>
        )}
      </button>
    );
  }

  const send = async () => {
    if (!note.trim() || sending) return;
    setSending(true);
    setError(null);
    try {
      await onSubmit(note.trim());
      setNote("");
    } catch (failure) {
      setError(t(failure instanceof Error ? failure.message : String(failure)));
    } finally {
      setSending(false);
    }
  };

  return (
    <div
      className="pointer-events-auto absolute bottom-24 right-3 z-30 flex max-h-[calc(100%-120px)] w-[340px] max-w-[calc(100%-24px)] flex-col gap-2 border-2 border-focus bg-background p-3 text-[12px] shadow-lg"
      onKeyDown={(event) => event.stopPropagation()}
      {...panelDrag.bind}
    >
      <div className="flex cursor-move items-center gap-2" data-drag-handle title={t("Drag to move · double-click to put it back")}>
        <MessageSquare className="size-4 text-focus" />
        <span className="flex-1 font-bold">{t("Ask AI")}</span>
        <button type="button" className="text-muted-foreground hover:text-foreground" aria-label={t("Minimise")} title={t("Minimise")} onClick={minimise}>
          <Minus className="size-4" />
        </button>
        <button type="button" className="text-muted-foreground hover:text-foreground" aria-label={t("Close")} title={working ? t("Close (the AI keeps working; a small bar shows its progress)") : t("Close")} onClick={close}>
          <X className="size-4" />
        </button>
      </div>
      <Connection agents={agents} local={localAgent} onLocalAgent={onLocalAgent} />
      {open && (
        <>
          <div className="text-muted-foreground">
            {t("About")}：<span className="border border-focus px-1 text-focus">{targets || t("the whole part")}</span>
          </div>
          <textarea
            ref={box}
            value={note}
            rows={3}
            placeholder={t("For example: put a boss around this hole, 20 mm across")}
            className="w-full resize-y border border-input bg-transparent p-1.5 focus:border-focus focus:outline-none"
            onChange={(event) => setNote(event.target.value)}
            onKeyDown={(event) => {
              if (isSendKey({ key: event.key, shiftKey: event.shiftKey, isComposing: event.nativeEvent.isComposing, keyCode: event.keyCode })) {
                event.preventDefault();
                void send();
              }
              if (event.key === "Escape") close();
            }}
          />
          <div className="flex items-center justify-between gap-2">
            <span className="text-[11px] text-muted-foreground">{t("Enter sends · Shift+Enter: new line")}</span>
            <Button size="sm" disabled={!note.trim() || sending} onClick={() => void send()}>
              {sending ? <Loader2 className="animate-spin" /> : <MessageSquare />}
              {t("Send")}
            </Button>
          </div>
          {error && <p className="text-fail">{error}</p>}
        </>
      )}
      {!open && (
        <Button size="sm" variant="outline" className="self-start" onClick={onOpen}>
          <MessageSquare />
          {t("Write another")}
        </Button>
      )}
      {recent.length > 0 && (
        <ul className="-mr-1 flex min-h-0 flex-col gap-1.5 overflow-y-auto border-t border-border pr-1 pt-2" data-testid="ask-ai-list">
          {shownRequests(recent, showOlder).map((item) => (
            <li key={item.id} className="flex flex-col gap-0.5">
              <div className="flex items-start gap-1.5">
                {item.state === "waiting" ? (
                  <Clock className="mt-0.5 size-3.5 shrink-0 text-focus" />
                ) : item.state === "working" ? (
                  <Loader2 className="mt-0.5 size-3.5 shrink-0 animate-spin text-focus" />
                ) : item.state === "done" ? (
                  <Check className="mt-0.5 size-3.5 shrink-0 text-pass" />
                ) : (
                  <XCircle className="mt-0.5 size-3.5 shrink-0 text-fail" />
                )}
                <span className="min-w-0 flex-1 break-words">
                  <span className="text-muted-foreground">[{item.counts ? describeCounts(item.counts) || t("the whole part") : item.targets}]</span> {item.note}
                </span>
              </div>
              {item.state === "waiting" ? (
                <Waiting item={item} agents={agents} elapsed={now - item.created} onCancel={onCancel} />
              ) : item.state === "working" ? (
                <Progress item={item} elapsed={now - (item.claimed ?? item.created)} />
              ) : (
                (() => {
                  // the newest answer opens in full; older ones keep to two lines until clicked
                  const open = expanded[item.id] ?? item.id === recent.find((r) => !isOpen(r))?.id;
                  return (
                    <button
                      type="button"
                      className={cn("pl-5 text-left text-[11px]", item.state === "failed" ? "text-fail" : "text-muted-foreground", !open && "line-clamp-2")}
                      title={open ? t("Click to fold") : t("Click to read it all")}
                      onClick={() => setExpanded((all) => ({ ...all, [item.id]: !open }))}
                    >
                      {item.reason ? say(t, item.reason) : item.summary}
                    </button>
                  );
                })()
              )}
            </li>
          ))}
          {olderCount(recent) > 0 && (
            <li>
              <button
                type="button"
                className="flex items-center gap-0.5 text-[11px] text-muted-foreground hover:text-foreground"
                data-testid="ask-ai-older"
                onClick={() => setShowOlder((shown) => !shown)}
              >
                {showOlder ? <ChevronDown className="size-3" /> : <ChevronRight className="size-3" />}
                {showOlder ? t("Hide earlier requests") : t("Earlier requests ({{count}})", { count: olderCount(recent) })}
              </button>
            </li>
          )}
        </ul>
      )}
    </div>
  );
}

/** The requests the list shows (newest first): those still waiting or worked on and the newest finished one; the older
 * finished ones only when the person unfolds them. */
function shownRequests(recent: readonly AgentRequest[], showOlder: boolean): readonly AgentRequest[] {
  if (showOlder) return recent;
  const newest = recent.find((item) => !isOpen(item));
  return recent.filter((item) => isOpen(item) || item === newest);
}

function olderCount(recent: readonly AgentRequest[]): number {
  return recent.length - shownRequests(recent, false).length;
}

/** Whether any AI is connected to the editor to take requests; when none is, the agents found on this computer, each
 * connected with one click (the editor starts it for the person: no terminal). */
function Connection({ agents, local, onLocalAgent }: { agents: number | null; local: LocalAgentStatus | null; onLocalAgent: (action: "connect" | "disconnect", id?: string) => Promise<void> }) {
  const { t } = useI18n();
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  if (agents === null) return null;
  const run = (action: "connect" | "disconnect", id?: string) => {
    setBusy(id ?? action);
    setError(null);
    onLocalAgent(action, id)
      .catch((failure) => setError(failure instanceof Error ? failure.message : String(failure)))
      .finally(() => setBusy(null));
  };
  const running = local?.available.find((option) => option.id === local.running) ?? null;
  if (running)
    return (
      <div className="flex items-center gap-1 text-[11px]" data-testid="ask-ai-agents">
        {agents > 0 ? <Plug className="size-3 text-pass" /> : <Loader2 className="size-3 animate-spin text-focus" />}
        <span className={cn("flex-1", agents > 0 ? "text-pass" : "text-muted-foreground")}>
          {agents > 0 ? t("{{agent}} is connected and ready", { agent: running.label }) : t("Connecting {{agent}}…", { agent: running.label })}
        </span>
        <button
          type="button"
          className="flex items-center gap-0.5 text-muted-foreground hover:text-foreground disabled:opacity-50"
          disabled={busy !== null}
          title={t("Stop this AI taking requests")}
          onClick={() => run("disconnect")}
        >
          <Unplug className="size-3" />
          {t("Disconnect")}
        </button>
      </div>
    );
  if (agents > 0)
    return (
      <div className="flex items-center gap-1 text-[11px] text-pass" data-testid="ask-ai-agents">
        <Plug className="size-3" />
        {t("{{count}} AI connected and ready", { count: agents })}
      </div>
    );
  const options = local?.available ?? [];
  return (
    <div className="flex flex-col gap-1 border border-border bg-muted/40 p-1.5 text-[11px]" data-testid="ask-ai-agents">
      <span className="flex items-center gap-1 font-bold">
        <Plug className="size-3" />
        {t("No AI is connected to the editor yet")}
      </span>
      {options.length > 0 ? (
        <>
          <span className="text-muted-foreground">{t("Pick an AI on this computer to connect:")}</span>
          {options.map((option) => (
            <div key={option.id} className="flex items-center gap-2">
              <span className="min-w-0 flex-1">
                {option.label}
                {option.auto_approve && <span className="block text-[10px] text-muted-foreground">{t("acts on its own, without asking you first")}</span>}
              </span>
              <Button size="sm" variant="outline" className="h-6 px-2 text-[11px]" disabled={busy !== null} onClick={() => run("connect", option.id)}>
                {busy === option.id ? <Loader2 className="animate-spin" /> : <Plug />}
                {t("Connect")}
              </Button>
            </div>
          ))}
        </>
      ) : (
        <span className="text-muted-foreground">{t("No AI assistant was found on this computer. Install one (Claude Code, opencode or agy), then open this panel again.")}</span>
      )}
      {(error || local?.error) && <span className="text-fail">{t("Could not connect: {{reason}}", { reason: error || local?.error })}</span>}
      <span className="text-muted-foreground">{t("You can write now: the request waits until an AI connects.")}</span>
    </div>
  );
}

/** A request no AI has taken yet: how long it has waited, and a button to take it back. */
function Waiting({ item, agents, elapsed, onCancel }: { item: AgentRequest; agents: number | null; elapsed: number; onCancel: (id: number) => Promise<void> }) {
  const { t } = useI18n();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  return (
    <div className="flex flex-col gap-0.5 pl-5 text-[11px]" data-testid="ask-ai-waiting">
      <div className="flex items-center justify-between gap-2 text-muted-foreground">
        <span>
          {agents === 0 ? t("Waiting: no AI is connected") : t("Waiting for an AI to take it")} · <span className="tabular-nums">{clock(elapsed)}</span>
        </span>
        <button
          type="button"
          className="flex items-center gap-0.5 hover:text-foreground disabled:opacity-50"
          disabled={busy}
          title={t("Take this request back")}
          onClick={() => {
            setBusy(true);
            setError(null);
            onCancel(item.id)
              .catch((failure) => setError(t(failure instanceof Error ? failure.message : String(failure))))
              .finally(() => setBusy(false));
          }}
        >
          <Undo2 className="size-3" />
          {t("Take back")}
        </button>
      </div>
      {error && <span className="text-fail">{error}</span>}
    </div>
  );
}

/** A working request's progress: its stages as a bar (the current one moving), the time so far, and what the agent did. */
function Progress({ item, elapsed }: { item: AgentRequest; elapsed: number }) {
  const { t } = useI18n();
  const phases = item.phases?.length ? item.phases : [];
  const phase = Math.min(item.phase ?? 0, Math.max(phases.length - 1, 0));
  const steps = item.steps ?? [];
  return (
    <div className="flex flex-col gap-1 pl-5" data-testid="ask-ai-progress">
      {item.agent && <span className="text-[10px] text-muted-foreground">{t("Taken by {{agent}}", { agent: item.agent })}</span>}
      {phases.length > 0 && (
        <>
          <div className="flex gap-0.5" role="progressbar" aria-valuemin={0} aria-valuemax={phases.length - 1} aria-valuenow={phase} aria-valuetext={t(phases[phase])}>
            {phases.slice(0, -1).map((name, index) => (
              <div key={name} className="h-1.5 flex-1 overflow-hidden bg-muted">
                <div
                  className={cn("h-full bg-focus", index === phase && "animate-pulse")}
                  style={{ width: index < phase ? "100%" : index === phase ? "60%" : "0%" }}
                />
              </div>
            ))}
          </div>
          <div className="flex justify-between text-[10px] text-muted-foreground">
            <span>
              {t("Now")}：<span className="text-focus">{t(phases[phase])}</span>
            </span>
            <span className="tabular-nums">
              {t("Elapsed")} {clock(elapsed)}
            </span>
          </div>
        </>
      )}
      <ul className="flex flex-col gap-0.5 text-[11px]">
        {steps.length === 0 && <li className="text-muted-foreground">{t("AI is reading your request…")}</li>}
        {steps.slice(-5).map((step, index, shown) => {
          const current = index === shown.length - 1;
          return (
            <li key={`${index}-${typeof step === "string" ? step : step.text}`} className={cn("flex items-center gap-1", current ? "text-foreground" : "text-muted-foreground")}>
              {current ? <Loader2 className="size-3 shrink-0 animate-spin text-focus" /> : <Check className="size-3 shrink-0 text-pass" />}
              {say(t, step)}
            </li>
          );
        })}
      </ul>
    </div>
  );
}
