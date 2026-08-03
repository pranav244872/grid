import { useState } from "react";
import { useLocation } from "react-router-dom";
import { getToken, getUser } from "../../api";

/* ── Offer Strip (below nav) ── */
export default function OfferStrip() {
  const u = getUser();
  const loc = useLocation();
  const isAuth = !!getToken();
  const isLoginPage = loc.pathname === "/login" || loc.pathname === "/register";
  const isAdminPage = loc.pathname.startsWith("/admin") || (u && u.role === "admin");
  const [closed, setClosed] = useState(false);

  if (!isAuth || isLoginPage || isAdminPage || closed) return null;

  return (
    <div className="offer-strip">
      <div className="offer-content">
        <span className="offer-item"><span className="icon offer-icon">local_shipping</span> <strong>Express delivery</strong> on all orders</span>
        <span className="offer-divider">|</span>
        <span className="offer-item"><span className="icon offer-icon">credit_card</span> <strong>No-cost EMI</strong> on eligible items</span>
        <span className="offer-divider">|</span>
        <span className="offer-item"><span className="icon offer-icon">published_with_changes</span> <strong>30-day returns</strong> — no questions asked</span>
      </div>
      <button className="offer-close-btn" title="Dismiss announcement" onClick={() => setClosed(true)}>
        <span className="icon">close</span>
      </button>
    </div>
  );
}
