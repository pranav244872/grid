const BASE = import.meta.env.VITE_API_URL || "";
const TOKEN_KEY = "cartflip_token";
const SESSION_KEY = "cartflip_session";
const USER_KEY = "cartflip_user";

export function setAuth(token, sessionId, user) {
  localStorage.setItem(TOKEN_KEY, token);
  if (sessionId) localStorage.setItem(SESSION_KEY, sessionId);
  if (user) localStorage.setItem(USER_KEY, JSON.stringify(user));
  console.log(
    "%c[CartFlip Auth]%c User logged in: %c" + (user?.username || "") + "%c (Session ID: " + (sessionId || "") + ")",
    "background: #5433eb; color: #fff; font-weight: bold; padding: 2px 6px; border-radius: 4px;",
    "color: #10b981; font-weight: bold;",
    "color: #3b82f6; font-weight: bold;",
    "color: #6b7280;"
  );
}

export function getToken() { return localStorage.getItem(TOKEN_KEY); }
export function getUser() {
  try { return JSON.parse(localStorage.getItem(USER_KEY) || "null"); } catch { return null; }
}
export function clearAuth() {
  localStorage.removeItem(TOKEN_KEY);
  localStorage.removeItem(SESSION_KEY);
  localStorage.removeItem(USER_KEY);
}

// Log every single call unconditionally with color-coded badges
export async function api(path, { method = "GET", body } = {}) {
  const headers = {};
  const t = getToken();
  if (t) headers.Authorization = `Bearer ${t}`;
  if (body) headers["Content-Type"] = "application/json";
  const url = path.startsWith("/api") ? path : `/api${path}`;
  const t0 = performance.now();

  // Category styling based on call type
  let categoryStyle = "background: #3b82f6; color: #fff;"; // default blue
  let tag = "API";

  if (path.includes("heartbeat")) {
    categoryStyle = "background: #ec4899; color: #fff;";
    tag = "Heartbeat 💓";
  } else if (path.includes("session")) {
    categoryStyle = "background: #8b5cf6; color: #fff;";
    tag = "ML Session 🧠";
  } else if (path.includes("cart")) {
    categoryStyle = "background: #f59e0b; color: #fff;";
    tag = "Cart Event 🛒";
  } else if (path.includes("search")) {
    categoryStyle = "background: #06b6d4; color: #fff;";
    tag = "Search Event 🔍";
  } else if (path.includes("auth")) {
    categoryStyle = "background: #10b981; color: #fff;";
    tag = "Auth 🔑";
  }

  console.log(
    `%c[${tag}]%c ${method} ${path}`,
    categoryStyle + " font-weight: bold; padding: 2px 6px; border-radius: 4px;",
    "color: #1f2937; font-weight: 600;",
    ...(body ? [{ payload: body }] : [])
  );

  let res;
  try {
    res = await fetch(BASE + url, {
      method,
      headers,
      body: body ? JSON.stringify(body) : undefined,
    });
  } catch (err) {
    const durationMs = Math.round(performance.now() - t0);
    console.error(
      `%c[${tag} NETWORK ERROR]%c ${method} ${path} failed after ${durationMs}ms`,
      "background: #ef4444; color: #fff; font-weight: bold; padding: 2px 6px; border-radius: 4px;",
      "color: #ef4444;",
      err
    );
    throw err;
  }

  const durationMs = Math.round(performance.now() - t0);

  if (res.status === 401) {
    console.warn(
      `%c[${tag} 401]%c Session expired or unauthorized for ${path}`,
      "background: #f59e0b; color: #fff; font-weight: bold; padding: 2px 6px; border-radius: 4px;",
      "color: #d97706;"
    );
    clearAuth();
    if (!window.location.pathname.startsWith("/login")) window.location.href = "/login";
    throw new Error("unauthorized");
  }

  if (!res.ok) {
    const d = await res.json().catch(() => ({}));
    console.error(
      `%c[${tag} ERROR ${res.status}]%c ${method} ${path} (${durationMs}ms):`,
      "background: #ef4444; color: #fff; font-weight: bold; padding: 2px 6px; border-radius: 4px;",
      "color: #ef4444;",
      d.detail || res.statusText
    );
    throw new Error(d.detail || res.statusText);
  }

  const data = await res.json();

  console.log(
    `%c[${tag} ${res.status}]%c ${method} ${path} (${durationMs}ms):`,
    "background: #10b981; color: #fff; font-weight: bold; padding: 2px 6px; border-radius: 4px;",
    "color: #059669;",
    data
  );

  return data;
}

export const fmtINR = (n) => "₹" + Number(n || 0).toLocaleString("en-IN");

// Effective cart total derived from the line items, not the server's total.
// EMI lines are priced at 1-of-3 instalments (emi_price_inr); GST (18%) and
// delivery (10%) are charged on the CATALOG subtotal — EMI is financing, not a
// discount, so it must not shrink the tax base. Defensive mirror of the
// backend's _cart_payload (incl. the delivery waiver).
const HALF_UP = 0.5;
export const cartTotal = (cart) => {
  if (!cart?.items?.length) return 0;
  const itemTotal = cart.items.reduce(
    (s, i) => s + (i.emi_price_inr ?? i.price_inr) * i.qty,
    0
  );
  const catalog = cart.items.reduce((s, i) => s + i.price_inr * i.qty, 0);
  const tax = Math.floor(catalog * 0.18 + HALF_UP);
  const fee = cart.delivery_waived ? 0 : Math.floor(catalog * 0.1 + HALF_UP);
  return Math.round((itemTotal + tax + fee) * 100) / 100;
};

export const respondToIntervention = (interventionId, response, action, payload) =>
  api("/session/intervention/respond", { method: "POST", body: { intervention_id: interventionId, response, action, payload } });

export const startChat = (mode, skuId) =>
  api("/chat/start", { method: "POST", body: { mode, sku_id: skuId } });

export const compareProducts = (skuId) =>
  api("/chat/compare", { method: "POST", body: { mode: "compare", sku_id: skuId } });

export const sendChat = (message) =>
  api("/chat/message", { method: "POST", body: { message } });

export const cancelChat = () =>
  api("/chat/cancel", { method: "POST", body: {} });

export const applyEmi = (skuId) =>
  api("/cart/emi", { method: "POST", body: { sku_id: skuId } });

// Resolves to the promise's value but never settles before `ms` has passed —
// keeps blocking loading overlays from flashing when a call is near-instant.
export const minVisible = (promise, ms = 350) =>
  Promise.all([promise, new Promise((r) => setTimeout(r, ms))]).then(([v]) => v);

export const removePreview = (skuId) =>
  api("/cart/remove-preview", { method: "POST", body: { sku_id: skuId } });

export const removeCartItem = (skuId, skipEval) =>
  api("/cart/remove", { method: "POST", body: { sku_id: skuId, skip_eval: !!skipEval } });

export const checkoutCart = (paymentMethod, simulateFailure) =>
  api("/cart/checkout", { method: "POST", body: { payment_method: paymentMethod, simulate_failure: simulateFailure } });

// Claim the "Free delivery — today only" offer: grants the cart-wide waiver,
// flips the intervention row to 'interacted' (action), and returns the new cart.
export const waiveDelivery = (interventionId, action = "checkout_now") =>
  api("/cart/waive_delivery", { method: "POST", body: { intervention_id: interventionId ?? null, action } });
