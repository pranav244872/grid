import { createContext, useContext, useEffect, useRef, useState } from "react";
import { api, getToken, respondToIntervention } from "../api";

const SessionCtx = createContext({
  state: null,
  toasts: [],
  loading: false,
  refresh: () => {},
  dismissToast: () => {},
  interact: () => {},
  dismiss: () => {},
  priceAlert: null,
  clearPriceAlert: () => {},
  paymentOpen: false,
  openPayment: () => {},
  closePayment: () => {},
  delivery: null,
  openDelivery: () => {},
  closeDelivery: () => {},
  removeModal: null,
  openRemoveModal: () => {},
  closeRemoveModal: () => {},
  removeLoading: false,
  setRemoveLoading: () => {},
});

const MAX_TOASTS = 3;

export function SessionProvider({ children }) {
  const [state, setState] = useState({ state: "none" });
  const [toasts, setToasts] = useState([]);
  const [loading, setLoading] = useState(false);
  const [authed, setAuthed] = useState(() => !!getToken());
  const [priceAlert, setPriceAlert] = useState(null);
  const [paymentOpen, setPaymentOpen] = useState(false);
  const [delivery, setDelivery] = useState(null); // { sku, title }
  const [removeModal, setRemoveModal] = useState(null); // { payload, onResolved }
  const [removeLoading, setRemoveLoading] = useState(false); // blocking removal-preview overlay
  const wsRef = useRef(null);
  const lastLoggedState = useRef(null);
  const dismissedRef = useRef(new Set()); // ids that must never resurrect on poll echo

  const dismissToast = (interventionId) => {
    if (interventionId != null) {
      dismissedRef.current.add(interventionId);
      if (dismissedRef.current.size > 50) {
        // prune oldest half
        dismissedRef.current = new Set([...dismissedRef.current].slice(-25));
      }
    }
    setToasts((prev) => prev.filter((t) => t.intervention_id !== interventionId));
  };

  // Recorded interaction (3-state): any click inside an intervention UI logs a
  // traceable action. 'interact' flips the row to 'interacted' server-side.
  const interact = async (iv, action, payload) => {
    try {
      await respondToIntervention(iv, "interact", action, payload);
    } catch (e) {
      console.warn("[SessionState] interact failed:", e.message || e);
    }
    dismissToast(iv);
  };

  const dismiss = async (iv) => {
    try {
      await respondToIntervention(iv, "dismiss", "dismissed");
    } catch (e) {
      console.warn("[SessionState] dismiss failed:", e.message || e);
    }
    dismissToast(iv);
  };

  const handleStateUpdate = (s) => {
    if (!s) return;
    setState(s);
    // Reset/epoch-roll signals: any transition back to "none" clears the toast
    // stack (dismiss, cart reset, checkout). Single-intervention epochs mean
    // at most one toast is on screen, so a full clear is always correct.
    if (s.state === "none") {
      setToasts([]);
      dismissedRef.current = new Set();
    }
    // Stack logic: a decisive WS push carries a fresh intervention — append it to
    // the on-screen toast stack (capped). Poll results carrying an id we already
    // have are deduped and never re-add.
    if (
      (s.state === "specific" || s.state === "guardrail_default") &&
      s.intervention_id != null &&
      !dismissedRef.current.has(s.intervention_id)
    ) {
      setToasts((prev) => {
        if (prev.some((t) => t.intervention_id === s.intervention_id)) return prev;
        const next = [...prev, s];
        return next.length > MAX_TOASTS ? next.slice(next.length - MAX_TOASTS) : next;
      });
    }
    const stateKey = `${s.state}:${s.root_cause_id}:${s.intervention_id}:${s.risk_score}`;
    if (lastLoggedState.current !== stateKey) {
      lastLoggedState.current = stateKey;
      if (s.state === "evaluating") {
        console.log(
          "%c[CartFlip ML ⚡]%c ⏳ Evaluating session (HistGBM risk + RF root-cause ML models)…",
          "background: #8b5cf6; color: #fff; font-weight: bold; padding: 3px 8px; border-radius: 4px; font-size: 12px;",
          "color: #8b5cf6; font-weight: 600;"
        );
      } else if (s.state === "specific" || s.state === "guardrail_default") {
        console.log(
          `%c[CartFlip ML ⚡]%c 🎯 Intervention Pushed via Real-Time WebSocket!\n` +
          `• State: ${s.state}\n` +
          `• Root Cause: ${s.root_cause_id || "RC_LOW_INTENT"}\n` +
          `• Risk Probability: ${s.risk_score ? (s.risk_score * 100).toFixed(1) + "%" : "0%"}\n` +
          `• Classifier Confidence: ${s.confidence ? (s.confidence * 100).toFixed(1) + "%" : "guardrail"}\n` +
          `• Headline: "${s.headline}"\n` +
          `• Explanation: ${s.explanation || "N/A"}\n` +
          `• SHAP Key Drivers: ${s.shap_drivers || "N/A"}`,
          "background: #5433eb; color: #fff; font-weight: bold; padding: 4px 8px; border-radius: 4px; font-size: 12px;",
          "color: #1e1b4b; font-size: 12px; font-weight: 500;"
        );
      } else if (s.state === "all_clear") {
        console.log(
          "%c[CartFlip ML ⚡]%c ✅ Session Evaluated: Customer is organic / low abandonment risk.",
          "background: #10b981; color: #fff; font-weight: bold; padding: 3px 8px; border-radius: 4px;",
          "color: #059669; font-weight: 500;"
        );
      } else if (s.state === "none") {
        console.log(
          "%c[CartFlip ML ⚡]%c 💤 Session Active (listening for cart actions & dwell heartbeats)",
          "background: #6b7280; color: #fff; font-weight: bold; padding: 2px 6px; border-radius: 4px;",
          "color: #4b5563;"
        );
      }
    }
  };

  const fetchInitial = async () => {
    if (!getToken()) {
      console.warn("[SessionState] fetchInitial skipped — no token");
      return;
    }
    try {
      const s = await api("/session/current");
      console.log(
        `%c[SessionState]%c /session/current → state=${s?.state}, cause=${s?.root_cause_id}, iv=${s?.intervention_id}`,
        "background: #8b5cf6; color: #fff; font-weight: bold; padding: 2px 6px; border-radius: 4px;",
        "color: #6d28d9;"
      );
      handleStateUpdate(s);
    } catch (e) {
      console.error("[SessionState] /session/current failed:", e.message || e);
    }
  };

  useEffect(() => {
    // Wait for auth: the provider mounts before login, so poll until a token
    // exists (login does SPA navigation without a page reload).
    if (!authed) {
      console.log("[SessionState] no token — polling for auth every 500ms");
      const retry = setInterval(() => {
        if (getToken()) {
          clearInterval(retry);
          console.log("%c[SessionState]%c ✅ token detected — starting session stream", "background:#10b981;color:#fff;font-weight:bold;padding:2px 6px;border-radius:4px;", "color:#059669;");
          setAuthed(true);
        }
      }, 500);
      return () => clearInterval(retry);
    }

    console.log("[SessionState] authed — connecting decision stream");
    fetchInitial();

    const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
    const host = window.location.host;
    const wsUrl = `${protocol}//${host}/ws/session?token=${getToken()}`;

    console.log(
      "%c[CartFlip WebSocket Stream ⚡]%c Connecting to real-time decision stream at " + wsUrl,
      "background: #10b981; color: #fff; font-weight: bold; padding: 3px 8px; border-radius: 4px;",
      "color: #059669; font-weight: 600;"
    );

    const ws = new WebSocket(wsUrl);
    wsRef.current = ws;

    ws.onopen = () => {
      console.log("%c[WS]%c ✅ socket open — awaiting decision pushes", "background:#10b981;color:#fff;font-weight:bold;padding:2px 6px;border-radius:4px;", "color:#059669;");
    };

    ws.onmessage = (event) => {
      try {
        const data = JSON.parse(event.data);
        // Non-decision payloads: price alerts fired by the background sweep or
        // the admin demo trigger.
        if (data.kind === "price_alert") {
          console.log(
            "%c[WS price_alert]%c " + data.title + " now ₹" + data.new_price_inr,
            "background: #f59e0b; color: #fff; font-weight: bold; padding: 2px 6px; border-radius: 4px;",
            "color: #b45309;"
          );
          setPriceAlert(data);
          return;
        }
        console.log(
          `%c[WS]%c message: state=${data?.state}, cause=${data?.root_cause_id}, iv=${data?.intervention_id}`,
          "background: #5433eb; color: #fff; font-weight: bold; padding: 2px 6px; border-radius: 4px;",
          "color: #1e1b4b;"
        );
        handleStateUpdate(data);
      } catch (e) {
        console.error("[WS] bad message:", event.data, e);
      }
    };

    ws.onerror = () => {
      console.warn("[WS] WebSocket stream error — falling back to HTTP sync.");
    };

    // Low-overhead sync timer (every 3s) as safety net so toast is guaranteed to pop up
    console.log("[SessionState] fallback poll every 3s armed");
    const fallbackTimer = setInterval(fetchInitial, 3000);

    return () => {
      if (wsRef.current) wsRef.current.close();
      clearInterval(fallbackTimer);
    };
  }, [authed]);

  return (
    <SessionCtx.Provider
      value={{
        state,
        toasts,
        loading,
        refresh: fetchInitial,
        dismissToast,
        interact,
        dismiss,
        priceAlert,
        clearPriceAlert: () => setPriceAlert(null),
        paymentOpen,
        openPayment: () => setPaymentOpen(true),
        closePayment: () => setPaymentOpen(false),
        delivery,
        openDelivery: (sku, title) => setDelivery({ sku, title }),
        closeDelivery: () => setDelivery(null),
        removeModal,
        openRemoveModal: (payload, onResolved) => setRemoveModal({ payload, onResolved }),
        closeRemoveModal: () => setRemoveModal(null),
        removeLoading,
        setRemoveLoading,
      }}
    >
      {children}
    </SessionCtx.Provider>
  );
}

export function useSession() {
  return useContext(SessionCtx);
}
