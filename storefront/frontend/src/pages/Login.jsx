import { useState } from "react";
import { useNavigate, Link } from "react-router-dom";
import { api, setAuth } from "../api";

const FEATURED_FLOATS = [
  {
    sku: "SKU-AUD-003",
    title: "Apple AirPods Pro (2nd Gen)",
    price: "₹24,900",
    rating: "4.8 ★",
    img: "https://images.unsplash.com/photo-1505740420928-5e560c06d30e?w=500&auto=format&fit=crop",
    class: "auth-float-1"
  },
  {
    sku: "SKU-CAM-003",
    title: "Sony PlayStation 5 Slim",
    price: "₹54,990",
    rating: "4.9 ★",
    img: "https://images.unsplash.com/photo-1606813907291-d86efa9b94db?w=500&auto=format&fit=crop",
    class: "auth-float-2"
  },
  {
    sku: "SKU-FAS-001",
    title: "Nike Air Force 1 '07",
    price: "₹9,695",
    rating: "4.7 ★",
    img: "https://images.unsplash.com/photo-1542291026-7eec264c27ff?w=500&auto=format&fit=crop",
    class: "auth-float-3"
  },
  {
    sku: "SKU-LAP-001",
    title: "MacBook Air M3 15-inch",
    price: "₹1,34,900",
    rating: "4.9 ★",
    img: "https://images.unsplash.com/photo-1517336714731-489689fd1ca8?w=500&auto=format&fit=crop",
    class: "auth-float-4"
  },
  {
    sku: "SKU-MOB-001",
    title: "Samsung Galaxy S24 Ultra",
    price: "₹1,29,999",
    rating: "4.8 ★",
    img: "https://images.unsplash.com/photo-1511707171634-5f897ff02aa9?w=500&auto=format&fit=crop",
    class: "auth-float-5"
  },
  {
    sku: "SKU-WAT-002",
    title: "Apple Watch Series 9",
    price: "₹41,900",
    rating: "4.8 ★",
    img: "https://images.unsplash.com/photo-1523275335684-37898b6baf30?w=500&auto=format&fit=crop",
    class: "auth-float-6"
  }
];

export default function Login() {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const nav = useNavigate();

  const submit = async (e) => {
    e.preventDefault();
    setError("");
    try {
      const r = await api("/auth/login", { method: "POST", body: { username, password } });
      setAuth(r.token, r.session_id, { username: r.username, role: r.role });
      nav(r.role === "admin" ? "/admin" : "/");
    } catch (err) {
      setError(err.message);
    }
  };

  return (
    <div className="auth-wrap">
      {/* ── Dynamic Mesh Backdrop + 4 Ambient Orbs ── */}
      <div className="auth-backdrop">
        <div className="auth-glow-1" />
        <div className="auth-glow-2" />
        <div className="auth-glow-3" />
        <div className="auth-glow-4" />
        {FEATURED_FLOATS.map((f) => (
          <div key={f.sku} className={`auth-float-card ${f.class}`}>
            <div className="auth-float-media">
              <img src={f.img} alt={f.title} />
            </div>
            <div className="auth-float-info">
              <div className="auth-float-title">{f.title}</div>
              <div className="auth-float-meta">
                <span className="auth-float-price">{f.price}</span>
                <span className="auth-float-rating">{f.rating}</span>
              </div>
            </div>
          </div>
        ))}
      </div>

      {/* ── Main Auth Card ── */}
      <form className="auth-card" onSubmit={submit}>
        <div className="auth-brand">
          <h1 className="auth-wordmark">CartFlip<span className="brand-dot">.</span></h1>
          <p className="auth-sub">Welcome back! Sign in to continue shopping</p>
        </div>

        {error && <div className="auth-error">{error}</div>}

        <div className="auth-field">
          <span className="icon">person</span>
          <input
            value={username}
            onChange={(e) => setUsername(e.target.value)}
            placeholder="Username"
            required
          />
        </div>

        <div className="auth-field">
          <span className="icon">lock</span>
          <input
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            placeholder="Password"
            required
          />
        </div>

        <button className="btn auth-submit" type="submit">
          <span>Sign In to CartFlip</span>
          <span className="icon">arrow_forward</span>
        </button>

        <div className="auth-footer-link">
          New to CartFlip? <Link to="/register" className="link">Create an account</Link>
        </div>
      </form>
    </div>
  );
}
