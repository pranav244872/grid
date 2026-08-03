import { useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { api, fmtINR, getToken, getUser } from "../../api";
import { useSession } from "../SessionState";
import InterventionPanel from "../InterventionPanel";
import ChatPanel from "../ChatPanel";
import DeliveryModal from "../DeliveryModal";
import RemoveModal from "../modals/RemoveModal";
import RemoveLoading from "../modals/RemoveLoading";

/* ── Global Chrome: intervention toasts + chat drawer + delivery/payment modals ── */
export default function GlobalChrome() {
  const u = getUser();
  const loc = useLocation();
  const nav = useNavigate();
  const { priceAlert, clearPriceAlert, delivery, openDelivery, closeDelivery,
    removeModal, closeRemoveModal, removeLoading } = useSession();
  const [chat, setChat] = useState(null);

  const canAssist = u && u.role !== "admin" && loc.pathname !== "/login"
    && loc.pathname !== "/register" && !loc.pathname.startsWith("/admin")
    && loc.pathname !== "/cart"; // Cart embeds its own InterventionPanel inline

  const openChat = (mode, skuId, title) => setChat({ mode, skuId, title });
  const retryPayment = () => nav("/cart");

  return (
    <>
      {/* ── Soft Ambient Atmospheric Orbs ── */}
      <div className="ambient-orb-layer" aria-hidden="true">
        <div className="ambient-orb orb-1" />
        <div className="ambient-orb orb-2" />
        <div className="ambient-orb orb-3" />
      </div>

      {canAssist && (
        <InterventionPanel onOpenChat={openChat} onRetryPayment={retryPayment}
          onOpenDelivery={openDelivery} />
      )}
      {canAssist && priceAlert && (
        <div className="price-alert-toast">
          <div className="widget-head">
            <span className="widget-badge"><span className="icon">notifications</span><span>Price alert</span></span>
            <button className="widget-close" onClick={clearPriceAlert} aria-label="Dismiss">×</button>
          </div>
          <div className="widget-headline">{priceAlert.title} just dropped!</div>
          <div className="widget-body">
            Now <strong>{fmtINR(priceAlert.new_price_inr)}</strong>
            {priceAlert.target_price_inr
              ? <> — your target was {fmtINR(priceAlert.target_price_inr)}</> : null}.
          </div>
          <div className="widget-cta-row">
            <button className="widget-btn widget-btn-primary"
              onClick={() => { clearPriceAlert(); nav(`/product/${priceAlert.sku_id}`); }}>
              View product
            </button>
          </div>
        </div>
      )}
      {chat && (
        <ChatPanel mode={chat.mode} skuId={chat.skuId} title={chat.title}
          onClose={() => setChat(null)} />
      )}
      {delivery && (
        <DeliveryModal sku={delivery.sku} title={delivery.title} onClose={closeDelivery} />
      )}
      {removeModal && (
        <RemoveModal modal={removeModal.payload} onClose={closeRemoveModal}
          onResolved={removeModal.onResolved} />
      )}
      {removeLoading && <RemoveLoading show={removeLoading} />}
    </>
  );
}
