"use client";

import clsx from "clsx";
import { useEffect, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { FIELD, FIELD_LABEL } from "@/components/ui/field";
import { SegmentedControl } from "@/components/ui/SegmentedControl";
import { StatusWord } from "@/components/ui/StatusWord";
import { ApiError } from "@/lib/api";
import { confirmCommand, submitCommand, useCommandStatus, type CommandStatus } from "@/lib/commands";
import { UNKNOWN, formatDateTime } from "@/lib/format";
import {
  MIN_REASON,
  budgetSentence,
  failureWords,
  limitWords,
  pctPair,
  pointsPair,
  ratioPair,
  reasonWords,
  useBudget,
  useIntent,
  type Intent,
  type IntentNumbers,
} from "./manual";

type Side = "BUY" | "SELL";

const SIDES = [
  { value: "BUY" as const, label: "Buy" },
  { value: "SELL" as const, label: "Sell" },
];

function Hatched() {
  return <span className="hatch text-unknown">{UNKNOWN}</span>;
}

function Line({ label, value, note }: { label: string; value: string; note?: string }) {
  return (
    <div className="flex min-h-6 items-baseline justify-between gap-2.5">
      <span>{label}</span>
      <span className="text-right">
        {value === UNKNOWN ? <Hatched /> : value}
        {note && <span className="ml-2 font-sans text-xs font-normal text-muted">{note}</span>}
      </span>
    </div>
  );
}

/** The envelope before and after one buy, as a stub: S10, S20, U_ew and T20 against L(t). */
function BeforeAfter({ n }: { n: IntentNumbers }) {
  return (
    <div
      role="group"
      aria-label="The envelope before and after this buy"
      className="tabular mt-3 grid border-t-2 border-dashed border-perforation pt-2 font-mono text-[0.84375rem] font-medium"
    >
      <Line label="S10" value={pctPair(n.s10_before, n.s10_after)} note={`L(t) ${n.s10_limit == null ? UNKNOWN : `${n.s10_limit.toFixed(1)}%`}`} />
      <Line label="S20" value={pctPair(n.s20_before, n.s20_after)} note={limitWords(n.s20_limit)} />
      <Line label="U_ew" value={ratioPair(n.uew_before, n.uew_after)} note={limitWords(n.uew_limit, "ratio")} />
      <Line label="T20" value={pctPair(n.t20_before, n.t20_after)} note={limitWords(n.t20_limit)} />
      <div className="mt-1 border-t border-border pt-1.5 font-semibold">
        <Line label="Budget left (pts)" value={pointsPair(n.budget_left_before, n.budget_left_after)} />
      </div>
    </div>
  );
}

function describeError(e: unknown): string {
  if (e instanceof ApiError) return "The request was refused. Check the symbol and the share count.";
  return "The request could not be sent. Try again.";
}

function expiresIn(intent: Intent, now: number): string {
  const left = Math.max(0, Math.round((new Date(intent.expires_at).getTime() - now) / 1000));
  return `${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")}`;
}

/**
 * The manual order form (Run 2 foundations Task 23; Mastermind §6A P4 b-c, rulings R-E1 to R-E3).
 *
 * Two commands, one intent. "Check the order" posts `discretionary_order`: the trading process measures
 * it on a fresh quote and live IV and the form shows the envelope before and after and what is left of
 * the 5-point discretionary budget. Send posts `discretionary_confirm`; over the budget it needs a
 * typed reason of at least 10 characters. The envelope stays hard, so a refusal here is final. Every
 * number is Python's (the form computes nothing); the API only reads. In live a send also needs the
 * second confirmation like Approve.
 */
export function ManualOrder() {
  const qc = useQueryClient();
  const budget = useBudget();
  const [side, setSide] = useState<Side>("BUY");
  const [symbol, setSymbol] = useState("");
  const [shares, setShares] = useState("");
  const [reason, setReason] = useState("");
  const [orderCmd, setOrderCmd] = useState<CommandStatus | null>(null);
  const [confirmCmd, setConfirmCmd] = useState<CommandStatus | null>(null);
  const [liveStep, setLiveStep] = useState<CommandStatus | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [now, setNow] = useState(() => Date.now());

  const orderStatus = useCommandStatus(orderCmd?.id ?? null);
  const placed = orderStatus.data ?? orderCmd;
  const intentId =
    placed?.status === "applied" && typeof placed.result?.intent_id === "number" ? (placed.result.intent_id as number) : null;
  const intentQ = useIntent(intentId);
  const intent = intentQ.data ?? null;
  const confirmStatus = useCommandStatus(confirmCmd?.id ?? null);
  const confirmed = confirmStatus.data ?? confirmCmd;

  useEffect(() => {
    if (intent?.status !== "pending") return;
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, [intent?.status]);

  // The budget reads the newest stored measurement: refresh it once an intent has been measured or decided.
  const decided = intent?.status;
  useEffect(() => {
    if (decided) void qc.invalidateQueries({ queryKey: ["discretionary", "budget"] });
  }, [decided, qc]);

  const qty = Number(shares);
  const symbolOk = /^[A-Za-z][A-Za-z0-9.-]{0,9}$/.test(symbol.trim());
  const qtyOk = Number.isInteger(qty) && qty >= 1;
  const checking = submitting || (placed?.status === "pending" && intentId === null);
  const n = intent?.numbers ?? null;
  const over = n?.over_budget === true && intent?.status === "pending";
  const reasonOk = reason.trim().length >= MIN_REASON;
  const canSend = intent?.status === "pending" && confirmCmd === null && liveStep === null && !submitting && (!over || reasonOk);

  function reset() {
    setOrderCmd(null);
    setConfirmCmd(null);
    setLiveStep(null);
    setReason("");
    setError(null);
  }

  async function check() {
    setError(null);
    setSubmitting(true);
    try {
      const resp = await submitCommand("discretionary_order", { side, symbol: symbol.trim().toUpperCase(), qty });
      setOrderCmd(resp);
    } catch (e) {
      setError(describeError(e));
    } finally {
      setSubmitting(false);
    }
  }

  async function send() {
    if (intentId === null) return;
    setError(null);
    setSubmitting(true);
    try {
      const body: { intent_id: number; reason?: string } = { intent_id: intentId };
      if (over) body.reason = reason.trim();
      const resp = await submitCommand("discretionary_confirm", body);
      if (resp.needs_confirmation && resp.confirm_token) setLiveStep(resp);
      else setConfirmCmd(resp);
    } catch (e) {
      setError(describeError(e));
    } finally {
      setSubmitting(false);
    }
  }

  async function liveConfirm() {
    const cmd = liveStep;
    if (cmd === null) return;
    setLiveStep(null);
    setSubmitting(true);
    try {
      await confirmCommand(cmd.id, cmd.confirm_token ?? "");
      setConfirmCmd({ ...cmd, needs_confirmation: false, confirm_token: null });
    } catch (e) {
      setError(describeError(e));
    } finally {
      setSubmitting(false);
    }
  }

  const b = budget.data;
  const ordering = placed !== null;
  const orderFailed = placed?.status === "failed" || placed?.status === "expired";
  const sendFailed = confirmed?.status === "failed" || confirmed?.status === "expired";

  return (
    <div className="mt-4 grid gap-4 md:grid-cols-[minmax(0,26rem)_minmax(0,1fr)]">
      <Card aria-labelledby="manual-form-title">
        <h2 id="manual-form-title" className="text-[1.0625rem] font-bold">
          Your own order
        </h2>
        <p className="mt-1 text-sm text-muted">
          Shares only. A buy is measured against the risk envelope first, and the envelope is a hard limit. A sale takes the wheel&apos;s own shares only.
        </p>
        <form
          className="mt-4 grid gap-3"
          onSubmit={(e) => {
            e.preventDefault();
            if (symbolOk && qtyOk && !ordering) void check();
          }}
        >
          <SegmentedControl label="Side" options={SIDES} value={side} onChange={setSide} className="justify-self-start" />
          <label className="grid gap-1">
            <span className={FIELD_LABEL}>Symbol</span>
            <input
              className={clsx(FIELD, "uppercase")}
              value={symbol}
              onChange={(e) => setSymbol(e.target.value)}
              disabled={ordering}
              autoCapitalize="characters"
              autoComplete="off"
              spellCheck={false}
              maxLength={10}
              aria-invalid={symbol !== "" && !symbolOk}
            />
          </label>
          <div className="grid gap-1">
            <label htmlFor="manual-shares" className={FIELD_LABEL}>
              Shares
            </label>
            <input
              id="manual-shares"
              className={clsx(FIELD, "tabular")}
              value={shares}
              onChange={(e) => setShares(e.target.value)}
              disabled={ordering}
              inputMode="numeric"
              autoComplete="off"
              aria-invalid={shares !== "" && !qtyOk}
              aria-describedby="manual-shares-help"
            />
            <p id="manual-shares-help" className="text-xs text-muted">
              A whole number of shares, at least 1.
            </p>
          </div>
          {!ordering ? (
            <Button type="submit" variant="secondary" disabled={!symbolOk || !qtyOk || checking}>
              {checking ? "Checking" : "Check the order"}
            </Button>
          ) : (
            <Button variant="quiet" onClick={reset}>
              Start over
            </Button>
          )}
          {error && (
            <p role="alert" className="text-sm text-muted">
              {error}
            </p>
          )}
        </form>
        <div className="mt-4 border-t border-border pt-3 text-sm" aria-label="The discretionary budget">
          <div className="flex items-baseline justify-between gap-3">
            <span className="text-muted">Manual buys used</span>
            <span className="tabular font-semibold">
              {budget.isError ? (
                <Hatched />
              ) : !b ? (
                <span role="status" aria-busy="true">
                  Loading
                </span>
              ) : b.used_points == null ? (
                <Hatched />
              ) : (
                `${b.used_points.toFixed(1)} of ${b.budget_points.toFixed(0)} pts`
              )}
            </span>
          </div>
          <p className="mt-1 text-xs text-muted">
            {budget.isError
              ? "The budget could not be loaded."
              : b?.measured_at
                ? `As measured on the last order check, ${formatDateTime(b.measured_at)}.`
                : "Not measured yet: it is measured when you check an order."}
          </p>
          {b && <p className="mt-1 text-xs text-muted">{budgetSentence(b.budget_points, b.s10_target2_pct)}</p>}
        </div>
      </Card>

      <div aria-live="polite">
        {!ordering && (
          <Card as="div">
            <p className="text-sm text-muted">Nothing is checked yet. Check an order to see what it would do to the envelope before anything is sent.</p>
          </Card>
        )}
        {ordering && orderFailed && (
          <Card as="div">
            <p className="text-sm">The order could not be checked. Nothing was sent. Start over to try again.</p>
          </Card>
        )}
        {ordering && !orderFailed && intent === null && (
          <div role="status" aria-busy="true" aria-label="Checking the order" className="h-56 rounded-[18px] bg-surface" />
        )}
        {intent && (
          <Card aria-labelledby="manual-card-title">
            <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1">
              <h2 id="manual-card-title" className="text-[1.0625rem] font-bold">
                {intent.side === "BUY" ? "Buy" : "Sell"} {intent.qty} {intent.symbol}
              </h2>
              <StatusWord tone={intent.status === "refused" ? "flag" : "neutral"}>{statusWord(intent, over)}</StatusWord>
            </div>
            {n?.mid != null && (
              <p className="mt-1 text-sm text-muted">
                Limit at the mid, ${n.mid.toFixed(2)} on a fresh quote. It is checked again on a new quote when sent.
              </p>
            )}
            {intent.status === "refused" ? (
              <div className="mt-3 text-sm">
                <p className="font-semibold">Refused. Nothing was sent.</p>
                {(intent.reasons ?? []).length > 0 ? (
                  <ul className="mt-1 list-disc pl-5">
                    {(intent.reasons ?? []).map((r) => (
                      <li key={r}>{reasonWords(r)}</li>
                    ))}
                  </ul>
                ) : (
                  <p className="mt-1 text-muted">{intent.result ?? "No reason was recorded."}</p>
                )}
              </div>
            ) : intent.side === "SELL" ? (
              <p className="mt-3 text-sm">A sale lowers risk, so there is no budget test and no reason is needed.</p>
            ) : (
              n && <BeforeAfter n={n} />
            )}
            {over && (
              <div className="mt-3 grid gap-1">
                <label htmlFor="manual-reason" className={FIELD_LABEL}>
                  Reason for going over the budget
                </label>
                <textarea
                  id="manual-reason"
                  className={clsx(FIELD, "min-h-20 py-2")}
                  value={reason}
                  onChange={(e) => setReason(e.target.value)}
                  disabled={confirmCmd !== null}
                  aria-describedby="manual-reason-help"
                />
                <p id="manual-reason-help" className="text-xs text-muted">
                  This buy is over the discretionary budget, so it needs a reason of at least {MIN_REASON} characters. It is logged with the order.
                  {reason.trim().length > 0 && !reasonOk ? ` ${MIN_REASON - reason.trim().length} more to go.` : ""}
                </p>
              </div>
            )}
            {intent.status === "pending" && (
              <div className="mt-4 flex flex-wrap items-center gap-3">
                {liveStep ? (
                  <Button variant="primary" onClick={() => void liveConfirm()} disabled={submitting}>
                    Confirm in live
                  </Button>
                ) : (
                  <Button variant="primary" onClick={() => void send()} disabled={!canSend}>
                    {submitting && confirmCmd === null ? "Sending" : "Send"}
                  </Button>
                )}
                <span className="tabular text-xs text-muted">Expires in {expiresIn(intent, now)}</span>
              </div>
            )}
            {liveStep && <p className="mt-2 text-sm text-muted">The account is live. Confirm once more to place this order.</p>}
            {intent.status === "sent" && (
              <p className="mt-3 text-sm">
                {intent.result ?? "Sent. Waiting for the broker."}
                {intent.order_ref && <span className="tabular ml-2 text-xs text-muted">{intent.order_ref}</span>}
              </p>
            )}
            {intent.status === "expired" && (
              <p className="mt-3 text-sm">This order expired after ten minutes and nothing was sent. Start over to check it again.</p>
            )}
            {sendFailed && <p role="alert" className="mt-3 text-sm">{failureWords((confirmed?.result as { reason?: unknown } | null)?.reason)}</p>}
          </Card>
        )}
      </div>
    </div>
  );
}

function statusWord(intent: Intent, over: boolean): string {
  switch (intent.status) {
    case "pending":
      return over ? "Over the budget" : "Ready to send";
    case "sent":
      return "Sent";
    case "refused":
      return "Refused";
    case "expired":
      return "Expired";
    default:
      return "Cancelled";
  }
}
