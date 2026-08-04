import { useEffect, useState, useMemo } from "react";
import { Link, useNavigate, useSearchParams, useLocation } from "react-router-dom";
import { api, fmtINR, getUser } from "../api";

const CATEGORY_ICONS = {
  "Mobiles & Smartphones": "smartphone",
  "Laptops & Computers": "laptop",
  "Audio & Headphones": "headphones",
  "Smartwatches & Wearables": "watch",
  "Home Electronics & TVs": "tv",
  "Fashion & Sneakers": "apparel",
  "Cameras": "photo_camera",
  "Gaming Consoles": "sports_esports",
  "Home & Kitchen Appliances": "kitchen",
  "Sports & Fitness": "fitness_center",
};

const SORTS = [
  { key: "featured", label: "Featured" },
  { key: "price-asc", label: "Price: Low → High" },
  { key: "price-desc", label: "Price: High → Low" },
  { key: "rating", label: "Top Rated" },
];

const TRUST_ITEMS = [
  { icon: "verified_user", label: "100% Genuine", desc: "Authenticated from verified sellers" },
  { icon: "local_shipping", label: "Express Delivery", desc: "Insured & tracked, right on time" },
  { icon: "autorenew", label: "Easy Returns", desc: "30-day hassle-free exchanges" },
  { icon: "lock", label: "Secure Payments", desc: "UPI, cards & COD protected" },
];

const NAV_ICONS = {
  home: "M3 10.5 12 3l9 7.5V21h-6v-6h-6v6H3z",
  tag: "M20.6 12.3 12 3.7H5a2 2 0 0 0-2 2v7l8.6 8.6a2 2 0 0 0 2.8 0l6.2-6.2a2 2 0 0 0 0-2.8zM8 8h.01",
  bag: "M6 7V6a6 6 0 0 1 12 0v1M4 7h16l-1.2 13.2a1 1 0 0 1-1 .8H6.2a1 1 0 0 1-1-.8L4 7z",
  heart: "M12 21s-8-4.9-8-11a5 5 0 0 1 9-3 5 5 0 0 1 9 3c0 6.1-8 11-8 11z",
  arrow: "M5 12h14M13 6l6 6-6 6",
  search: "M11 19a8 8 0 1 0 0-16 8 8 0 0 0 0 16zM21 21l-4.3-4.3",
};

function SvgIcon({ d, size = 24, className = "", filled = false }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill={filled ? "currentColor" : "none"}
      stroke={filled ? "none" : "currentColor"} strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round"
      className={className} aria-hidden="true">
      <path d={d} />
    </svg>
  );
}

/* ── Persistent icon rail (DESIGN.md · Sidebar Nav Rail) ── */
function SidebarRail({ onNav }) {
  const loc = useLocation();
  const u = getUser();
  const items = [
    { key: "home", label: "Home", to: "/", icon: "home" },
    { key: "deals", label: "Deals", to: null, icon: "tag", anchor: "deals" },
    { key: "top", label: "Top picks", to: null, icon: "heart", anchor: "top-picks" },
    { key: "cart", label: "Cart", to: "/cart", icon: "bag" },
  ];
  const isHome = loc.pathname === "/";
  return (
    <aside className="sh-rail" aria-label="Navigation">
      <div className="sh-rail-logo" aria-hidden="true" />
      {items.map((it) => (
        it.to ? (
          <Link
            key={it.key}
            to={it.to}
            className={`sh-rail-item ${isHome && it.to === "/" ? "active" : ""}`}
            title={it.label}
            onClick={() => it.to !== "/" && onNav && onNav(null)}
          >
            <SvgIcon d={NAV_ICONS[it.icon]} />
          </Link>
        ) : (
          <button
            key={it.key}
            className="sh-rail-item"
            title={it.label}
            onClick={() => onNav && onNav(it.anchor)}
          >
            <SvgIcon d={NAV_ICONS[it.icon]} />
          </button>
        )
      ))}
    </aside>
  );
}

/* ── Floating hero: constellation cards over the wordmark ── */
function HeroSection({ floatItems, totalCount }) {
  const [q2, setQ2] = useState("");
  const navigate = useNavigate();

  const submit = (e) => {
    e.preventDefault();
    const trimmed = q2.trim();
    if (trimmed) navigate(`/?q=${encodeURIComponent(trimmed)}`);
  };

  return (
    <header className="sh-hero" role="banner">
      <div className="sh-hero-glow" aria-hidden="true" />
      {floatItems.map((item, idx) => (
        <Link
          key={item.sku_id}
          to={`/product/${item.sku_id}`}
          className={`sh-float sh-float-${idx + 1}`}
        >
          <div className="sh-float-media">
            <img src={item.image_url} alt={item.title} />
          </div>
          <div className="sh-float-meta">
            <span className="sh-float-brand">{item.brand}</span>
            <span className="sh-float-price">{fmtINR(item.price_inr)}</span>
          </div>
        </Link>
      ))}
      <h1 className="sh-wordmark">CartFlip<span className="sh-dot">.</span></h1>
      <p className="sh-hero-sub">Every cart, decoded in real time. Browse like a showroom. Decide with data.</p>
      <form className="sh-search" onSubmit={submit} role="search">
        <input
          value={q2}
          onChange={(e) => setQ2(e.target.value)}
          placeholder="What are you shopping for today?"
          aria-label="Search products"
        />
        <button type="submit" className="sh-search-submit" title="Search">
          <span className="icon">search</span>
        </button>
      </form>
      <div className="sh-hero-stats">
        <span>{totalCount > 0 ? `${totalCount} products` : "102 products"}</span>
        <span className="sh-stat-dot" aria-hidden="true" />
        <span>No-cost EMI</span>
        <span className="sh-stat-dot" aria-hidden="true" />
        <span>Express delivery</span>
      </div>
    </header>
  );
}

/* ── Centered category pill row ── */
function CategoryPills({ categories, active, onSelect }) {
  if (!categories.length) return null;
  return (
    <div className="category-pills sh-pills">
      <button className={`category-pill ${!active ? "active" : ""}`} onClick={() => onSelect("")}>
        <span className="icon">grid_view</span>
        All Products
      </button>
      {categories.map((c) => (
        <button key={c} className={`category-pill ${active === c ? "active" : ""}`} onClick={() => onSelect(c)}>
          <span className="icon">{CATEGORY_ICONS[c] || "category"}</span>
          {c}
        </button>
      ))}
    </div>
  );
}

/* ── Pill segmented sort control + category filter dropdown ── */
function SortBar({ sort, onChange, count, label, categories, category, onCategoryChange }) {
  return (
    <div className="sh-sort">
      <span className="sh-sort-label">{label}</span>
      <div className="sh-sort-opts" role="group" aria-label="Sort products">
        {SORTS.map((s) => (
          <button
            key={s.key}
            className={`sh-sort-opt ${sort === s.key ? "active" : ""}`}
            onClick={() => onChange(s.key)}
          >
            {s.label}
          </button>
        ))}
      </div>
      {count != null && <span className="sh-sort-count">{count} items</span>}
    </div>
  );
}

const CATEGORY_FALLBACKS = {
  "Mobiles & Smartphones": "https://images.unsplash.com/photo-1511707171634-5f897ff02aa9?w=600&auto=format&fit=crop",
  "Laptops & Computers": "https://images.unsplash.com/photo-1517336714731-489689fd1ca8?w=600&auto=format&fit=crop",
  "Audio & Headphones": "https://images.unsplash.com/photo-1505740420928-5e560c06d30e?w=600&auto=format&fit=crop",
  "Smartwatches & Wearables": "https://images.unsplash.com/photo-1523275335684-37898b6baf30?w=600&auto=format&fit=crop",
  "Home Electronics & TVs": "https://images.unsplash.com/photo-1593784991095-a205069470b6?w=600&auto=format&fit=crop",
  "Fashion & Sneakers": "https://images.unsplash.com/photo-1542291026-7eec264c27ff?w=600&auto=format&fit=crop",
  "Cameras": "https://images.unsplash.com/photo-1516035069371-29a1b244cc32?w=600&auto=format&fit=crop",
  "Gaming Consoles": "https://images.unsplash.com/photo-1606813907291-d86efa9b94db?w=600&auto=format&fit=crop",
  "Home & Kitchen Appliances": "https://images.unsplash.com/photo-1556911220-e15b29be8c8f?w=600&auto=format&fit=crop",
  "Sports & Fitness": "https://images.unsplash.com/photo-1517838277536-f5f99be501cd?w=600&auto=format&fit=crop"
};

function CardImage({ p }) {
  const primaryImg = (p.images && p.images.length > 0) ? p.images[0] : `/static/product_images/${p.sku_id}/1.jpg`;
  const fallback = CATEGORY_FALLBACKS[p.category] || "https://images.unsplash.com/photo-1526170375885-4d8ecf77b99f?w=600&auto=format&fit=crop";
  const [src, setSrc] = useState(primaryImg);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    const nextImg = (p.images && p.images.length > 0) ? p.images[0] : `/static/product_images/${p.sku_id}/1.jpg`;
    setSrc(nextImg);
  }, [p.sku_id, p.images]);

  const handleError = () => {
    if (src !== p.image_url && p.image_url) {
      setSrc(p.image_url);
    } else if (src !== fallback) {
      setSrc(fallback);
    } else {
      setFailed(true);
    }
  };

  if (failed) {
    return <div className="sh-card-fallback">{p.brand ? p.brand[0] : "P"}</div>;
  }

  return (
    <img
      src={src}
      alt={p.title}
      loading="lazy"
      onError={handleError}
    />
  );
}

/* ── Image-first product card ── */
function ShCard({ p, onOpen }) {
  return (
    <Link to={`/product/${p.sku_id}`} className="sh-card" onClick={() => onOpen && onOpen(p.sku_id)}>
      <div className="sh-card-media">
        <CardImage p={p} />
        {p.emi_available === 1 && <span className="sh-chip">EMI</span>}
      </div>
      <div className="sh-card-body">
        <div className="sh-card-brand">{p.brand}</div>
        <h3 className="sh-card-title">{p.title}</h3>
        <div className="sh-card-meta">
          <span className="sh-card-price">{fmtINR(p.price_inr)}</span>
          <span className="sh-rating">
            <SvgIcon d={NAV_ICONS.star} size={13} filled /> {p.rating}
            <span className="sh-rating-count">({p.review_count})</span>
          </span>
        </div>
      </div>
    </Link>
  );
}

/* ── Deal card with discount chip ── */
function ShDealCard({ p, onOpen }) {
  const discount = Math.round(15 + (p.price_inr % 30));
  const original = Math.round(p.price_inr * (1 + discount / 100));
  return (
    <Link to={`/product/${p.sku_id}`} className="sh-card" onClick={() => onOpen && onOpen(p.sku_id)}>
      <div className="sh-card-media">
        <CardImage p={p} />
        <span className="sh-chip sh-chip-deal">−{discount}%</span>
      </div>
      <div className="sh-card-body">
        <div className="sh-card-brand">{p.brand}</div>
        <h3 className="sh-card-title">{p.title}</h3>
        <div className="sh-card-meta">
          <span className="sh-card-price">
            {fmtINR(p.price_inr)}
            <span className="sh-card-original">{fmtINR(original)}</span>
          </span>
          <span className="sh-rating">
            <SvgIcon d={NAV_ICONS.star} size={13} filled /> {p.rating}
          </span>
        </div>
      </div>
    </Link>
  );
}

/* ── Section band with header + chevron ── */
function Band({ id, title, subtitle, onMore, children }) {
  return (
    <section className="sh-band" id={id}>
      <div className="sh-band-head">
        <div>
          <h2 className="sh-band-title">{title}</h2>
          {subtitle && <p className="sh-band-sub">{subtitle}</p>}
        </div>
        {onMore && (
          <button className="sh-band-more" onClick={onMore}>
            View all <SvgIcon d={NAV_ICONS.arrow} size={16} />
          </button>
        )}
      </div>
      {children}
    </section>
  );
}

function TrustRow() {
  return (
    <section className="sh-trust" aria-label="Why shop with us">
      {TRUST_ITEMS.map((t) => (
        <div className="sh-trust-item" key={t.label}>
          <span className="icon sh-trust-icon">{t.icon}</span>
          <div className="sh-trust-label">{t.label}</div>
          <div className="sh-trust-desc">{t.desc}</div>
        </div>
      ))}
    </section>
  );
}

export default function Home() {
  const [products, setProducts] = useState([]);
  const [categories, setCategories] = useState([]);
  const [sort, setSort] = useState("featured");
  const [searchParams, setSearchParams] = useSearchParams();
  const navigate = useNavigate();

  const q = searchParams.get("q") || "";
  const category = searchParams.get("category") || "";
  const isSearching = !!(q || category);

  useEffect(() => {
    api("/products/categories").then((r) => setCategories(r.categories || [])).catch(() => {});
  }, []);

  useEffect(() => {
    const params = new URLSearchParams();
    if (q) params.set("q", q);
    if (category) params.set("category", category);
    api(`/products?${params.toString()}`)
      .then((r) => setProducts(r.products || []))
      .catch(() => {});
  }, [q, category]);

  const sorted = useMemo(() => {
    const arr = [...products];
    if (sort === "price-asc") arr.sort((a, b) => a.price_inr - b.price_inr);
    else if (sort === "price-desc") arr.sort((a, b) => b.price_inr - a.price_inr);
    else if (sort === "rating") arr.sort((a, b) => b.rating - a.rating);
    return arr;
  }, [products, sort]);

  const deals = useMemo(() => sorted.filter((p) => p.emi_available === 1).slice(0, 4), [sorted]);
  const heroFloats = useMemo(
    () => [...products].sort((a, b) => b.rating - a.rating).slice(0, 3),
    [products]
  );
  const topPicks = useMemo(() => [...sorted].sort((a, b) => b.rating - a.rating).slice(0, 8), [sorted]);
  const bands = useMemo(() => {
    if (isSearching) return [];
    return categories
      .map((c) => ({ c, items: sorted.filter((p) => p.category === c) }))
      .filter((b) => b.items.length > 0);
  }, [categories, sorted, isSearching]);

  const clickProduct = (sku) => {
    if (q) api("/search/click", { method: "POST", body: { sku_id: sku, query: q } }).catch(() => {});
  };

  const onCategorySelect = (cat) => {
    const params = new URLSearchParams();
    if (q) params.set("q", q);
    if (cat) params.set("category", cat);
    setSearchParams(params);
  };

  const onSearch = (term) => {
    const params = new URLSearchParams();
    if (term) params.set("q", term);
    if (category) params.set("category", category);
    setSearchParams(params);
  };

  const scrollTo = (anchor) => {
    document.getElementById(anchor)?.scrollIntoView({ behavior: "smooth", block: "start" });
  };

  const grid = (items, deal) => (
    <div className="sh-grid">
      {items.map((p) => (deal ? <ShDealCard key={p.sku_id} p={p} onOpen={clickProduct} />
        : <ShCard key={p.sku_id} p={p} onOpen={clickProduct} />))}
    </div>
  );

  return (
    <div className="sh-home">
      <main className="sh-main">
        {!isSearching && <HeroSection floatItems={heroFloats} totalCount={products.length} />}

        <CategoryPills categories={categories} active={category} onSelect={onCategorySelect} />

        {isSearching ? (
          <>
            <div className="sh-search-info">
              {q && <span>Results for "<strong>{q}</strong>"</span>}
              {category && <span className="filter-tag">{category}</span>}
              {isSearching && (
                <button className="sh-clear" onClick={() => setSearchParams({})}>Clear filters</button>
              )}
            </div>
            <SortBar sort={sort} onChange={setSort} label="Shop results" count={sorted.length}
              categories={categories} category={category} onCategoryChange={onCategorySelect} />
            {sorted.length > 0 ? grid(sorted) : (
              <p className="muted" style={{ padding: "48px 0", textAlign: "center" }}>
                No products found matching your search.
              </p>
            )}
          </>
        ) : sort !== "featured" ? (
          <>
            <SortBar sort={sort} onChange={setSort} label="Sorted catalogue" count={sorted.length}
              categories={categories} category={category} onCategoryChange={onCategorySelect} />
            <div style={{ marginTop: 24, marginBottom: 48 }}>
              {grid(sorted)}
            </div>
            <TrustRow />
          </>
        ) : (
          <>
            <SortBar sort={sort} onChange={setSort} label="Sort catalogue" count={sorted.length}
              categories={categories} category={category} onCategoryChange={onCategorySelect} />

            {deals.length > 0 && (
              <Band id="deals" title="Deals of the Day" subtitle="Handpicked offers with instant no-cost EMI"
                onMore={() => onCategorySelect("")}>
                {grid(deals, true)}
              </Band>
            )}

            <Band id="top-picks" title="Top Picks" subtitle="Highest rated, loved by customers"
              onMore={() => setSort("rating")}>
              {grid(topPicks)}
            </Band>

            {bands.map((b) => (
              <Band key={b.c} title={b.c} subtitle={`${b.items.length} products in ${b.c}`}
                onMore={() => onCategorySelect(b.c)}>
                {grid(b.items.slice(0, 4))}
              </Band>
            ))}

            <Band id="all-products" title="All Products" subtitle={`Showing all ${sorted.length} items`}>
              {grid(sorted)}
            </Band>

            <TrustRow />
          </>
        )}
      </main>
    </div>
  );
}
