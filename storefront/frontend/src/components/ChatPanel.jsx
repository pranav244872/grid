import { useEffect, useRef, useState } from "react";
import { api, cancelChat, compareProducts, fmtINR, sendChat, startChat } from "../api";
import { md, citeNums } from "../lib/md";

const SUBTITLE = {
  compare: (n) => `Comparing ${n} similar products`,
  product: "Delivery, EMI & specs",
  support: "Orders, payments & delivery",
};

export default function ChatPanel({ mode, skuId, title, onClose }) {
  const [phase, setPhase] = useState("thinking"); // ready | thinking
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const [opener, setOpener] = useState("");
  const [citeList, setCiteList] = useState([]);
  const [product, setProduct] = useState(null);   // anchor product (thumbnail + pre-fill)
  const [similar, setSimilar] = useState([]);
  const scrollRef = useRef(null);

  const placeholder = {
    compare: "Ask a follow-up question (e.g. Which has better battery life?)...",
    product: "Ask a product question (e.g. Is it available on EMI?)...",
    support: "Ask for payment or order assistance...",
  }[mode] || "Ask about this product…";

  // Pre-fill: fetch the anchor product immediately so the panel's first paint
  // is real content (thumbnail + compact comparison), not a blank canvas.
  useEffect(() => {
    if (!skuId) return;
    let cancelled = false;
    api(`/products/${skuId}`)
      .then((p) => {
        if (cancelled) return;
        setProduct(p);
        setSimilar((p.similar_products || []).slice(0, 3));
      })
      .catch(() => {});
    return () => { cancelled = true; };
  }, [skuId]);

  useEffect(() => {
    setPhase("thinking");
    if (mode === "compare" && skuId) {
      compareProducts(skuId)
        .then((res) => {
          setOpener(res?.reply || "");
          if (res?.citations) setCiteList(res.citations);
          setPhase("ready");
        })
        .catch(() => setPhase("ready"));
    } else {
      startChat(mode, skuId)
        .then((res) => { setOpener(res.opener); setPhase("ready"); })
        .catch(() => { setOpener("Chat assistant ready — ask any product question below."); setPhase("ready"); });
    }
    return () => { cancelChat().catch(() => {}); };
  }, [mode, skuId]);

  useEffect(() => {
    if (scrollRef.current) scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
  }, [messages, phase, opener]);

  const send = async () => {
    const text = input.trim();
    if (!text || phase !== "ready") return;
    setInput("");
    setMessages((m) => [...m, { role: "user", text }]);
    setPhase("thinking");
    try {
      const res = await sendChat(text);
      if (res.citations) {
        setCiteList((c) => {
          const known = new Set(c.map((x) => x.n));
          return [...c, ...(res.citations || []).filter((x) => !known.has(x.n))];
        });
      }
      setMessages((m) => [...m, { role: "ai", text: res.reply }]);
      setPhase("ready");
    } catch {
      setMessages((m) => [...m, { role: "ai", text: "Something went wrong — please retry." }]);
      setPhase("ready");
    }
  };

  const compareRows = [product, ...similar].filter(Boolean);
  const subtitle = mode === "compare"
    ? SUBTITLE.compare(compareRows.length || 2)
    : SUBTITLE[mode];

  const fmtEmi = (p) => (p.emi_available === 1
    ? <span className="cmp-yes">Available</span>
    : <span className="cmp-no">Not offered</span>);

  return (
    <div className="chat-modal-overlay" onClick={onClose}>
      <div className="chat-modal-box" role="dialog" aria-label="CartFlip Assistant" onClick={(e) => e.stopPropagation()}>
        <div className="chat-modal-header">
          <div className="chat-header-info">
            {product?.image_url && (
              <img className="chat-header-thumb" src={product.image_url} alt="" />
            )}
            <div>
              <h2 className="chat-header-title">{title || "CartFlip Assistant"}</h2>
              <span className="chat-header-sub">{subtitle}</span>
            </div>
          </div>
          <button className="chat-close" onClick={onClose} title="Close chat" aria-label="Close chat">×</button>
        </div>

        <div className="chat-stream" ref={scrollRef}>
          {/* First paint is never blank: compact structured comparison, instant */}
          {mode === "compare" && compareRows.length >= 2 && (
            <div className="chat-prefill">
              <div className="chat-prefill-head">
                <span className="icon">compare_arrows</span>
                <span>Side by side — {compareRows.length} options</span>
              </div>
              <div className="cmp-grid" style={{ gridTemplateColumns: `auto repeat(${compareRows.length}, 1fr)` }}>
                <div className="cmp-attr cmp-corner" />
                {compareRows.map((p) => (
                  <div className="cmp-prod" key={p.sku_id || p.title}>
                    <span className="cmp-title">{p.title}</span>
                  </div>
                ))}
                <div className="cmp-row"><div className="cmp-attr">Price</div>
                  {compareRows.map((p) => (
                    <div className="cmp-cell" key={p.sku_id || p.title}>
                      <div className="cmp-price">{fmtINR(p.price_inr)}</div>
                      {p.emi_available === 1 && <div className="cmp-sub">{fmtINR(p.price_inr / 12)}/mo</div>}
                    </div>
                  ))}
                </div>
                <div className="cmp-row"><div className="cmp-attr">EMI</div>
                  {compareRows.map((p) => <div className="cmp-cell" key={p.sku_id || p.title}>{fmtEmi(p)}</div>)}
                </div>
                <div className="cmp-row"><div className="cmp-attr">Rating</div>
                  {compareRows.map((p) => <div className="cmp-cell" key={p.sku_id || p.title}><span className="cmp-rating">★ {p.rating}</span></div>)}
                </div>
                <div className="cmp-row"><div className="cmp-attr">Reviews</div>
                  {compareRows.map((p) => <div className="cmp-cell" key={p.sku_id || p.title}>{(p.review_count || 0).toLocaleString("en-IN")}</div>)}
                </div>
                <div className="cmp-row"><div className="cmp-attr">Delivery</div>
                  {compareRows.map((p) => <div className="cmp-cell" key={p.sku_id || p.title}><span className="cmp-sub">{p.shipping_timeline || "—"}</span></div>)}
                </div>
              </div>
            </div>
          )}

          {opener && (
            <div className="chat-exchange chat-ai-row">
              <div className="chat-ai-bubble chat-first">{md(opener)}</div>
            </div>
          )}
          {messages.map((m, i) => (
            <div className={`chat-exchange ${m.role === "user" ? "chat-user-row" : "chat-ai-row"}`} key={i}>
              {m.role === "user" ? (
                <div className="chat-user-bubble">{m.text}</div>
              ) : (
                <div className="chat-ai-bubble">
                  {md(m.text)}
                  {citeNums(m.text).length > 0 && (
                    <div className="chat-citations-row">
                      {citeNums(m.text).map((n) => {
                        const c = citeList.find((x) => x.n === n);
                        return (
                          <span key={n} className="chat-cite-pill" title={c?.source || `Source [${n}]`}>
                            Source [{n}]: {c?.source || "Grounded Catalog Fact"}
                          </span>
                        );
                      })}
                    </div>
                  )}
                </div>
              )}
            </div>
          ))}
          {phase === "thinking" && (
            <div className="chat-exchange chat-ai-row">
              <div className="chat-ai-bubble chat-thinking">
                <div className="chat-thinking-head">
                  <span className="chat-typing"><span /><span /><span /></span>
                  <span>{mode === "compare" ? "Comparing specs & reviews…" : "Looking this up…"}</span>
                </div>
                <div className="chat-shimmer chat-shimmer-1" />
                <div className="chat-shimmer chat-shimmer-2" />
                <div className="chat-shimmer chat-shimmer-3" />
              </div>
            </div>
          )}
        </div>

        <div className="chat-input-row">
          <input
            className="chat-input"
            placeholder={placeholder}
            value={input}
            disabled={phase === "thinking"}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && send()}
          />
          <button className="chat-send" aria-label="Send message" disabled={phase !== "ready" || !input.trim()} onClick={send}>
            <span className="icon">send</span>
          </button>
        </div>
      </div>
    </div>
  );
}
