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
  // wsKey forces a WS reconnect when the backend rotates the session id
  // (Shift+R reset starts a new session - sockets register per session id).
  const [wsKey, setWsKey] = useState(0);
  const sessionIdRef = useRef(null);
  const [paymentOpen, setPaymentOpen] = useState(false);
  const [delivery, setDelivery] = useState(null); // { sku, title }
  const [removeModal, setRemoveModal] = useState(null); // { payload, onResolved }
  const [removeLoading, setRemoveLoading] = useState(false); // blocking removal-preview overlay
  const wsRef = useRef(null);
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
    // Stack logic: a decisive WS push carries a fresh intervention - append it to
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
  };

  const fetchInitial = async () => {
    if (!getToken()) {
      console.warn("[SessionState] fetchInitial skipped (no token)");
      return;
    }
    try {
      const s = await api("/session/current");
      // Session rotation (Shift+R): the backend issues a new session id - the
      // socket is registered under the old id and must reconnect to keep
      // receiving verdict pushes.
      if (s?.session_id && s.session_id !== sessionIdRef.current) {
        sessionIdRef.current = s.session_id;
        setWsKey((k) => k + 1);
      }
      handleStateUpdate(s);
    } catch (e) {
      console.error("[SessionState] /session/current failed:", e.message || e);
    }
  };

  useEffect(() => {
    // Wait for auth: the provider mounts before login, so poll until a token
    // exists (login does SPA navigation without a page reload).
    if (!authed) {
      const retry = setInterval(() => {
        if (getToken()) {
          clearInterval(retry);
          setAuthed(true);
        }
      }, 500);
      return () => clearInterval(retry);
    }

    fetchInitial();

    const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
    const host = window.location.host;
    const wsUrl = `${protocol}//${host}/ws/session?token=${getToken()}`;

    const ws = new WebSocket(wsUrl);
    wsRef.current = ws;

    ws.onmessage = (event) => {
      try {
        const data = JSON.parse(event.data);
        handleStateUpdate(data);
      } catch (e) {
        console.error("[WS] bad message:", event.data, e);
      }
    };

    ws.onerror = () => {
      console.warn("[WS] WebSocket stream error. Falling back to HTTP sync.");
    };

    // Low-overhead sync timer (every 3s) as safety net so toast is guaranteed to pop up
    const fallbackTimer = setInterval(fetchInitial, 3000);

    return () => {
      if (wsRef.current) wsRef.current.close();
      clearInterval(fallbackTimer);
    };
  }, [authed, wsKey]);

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
