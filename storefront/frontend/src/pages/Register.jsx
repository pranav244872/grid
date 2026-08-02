import React, { useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, setAuth } from "../api";

export default function Register() {
  const [username, setUsername] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const nav = useNavigate();

  const submit = async (e) => {
    e.preventDefault();
    setError("");
    try {
      const r = await api("/auth/register", { method: "POST", body: { username, password, email } });
      setAuth(r.token, r.session_id, { username: r.username, role: r.role });
      nav("/");
    } catch (err) {
      setError(err.message);
    }
  };

  return (
    <div className="auth-wrap">
      <div className="auth-backdrop">
        <div className="auth-blob auth-blob-1" />
        <div className="auth-blob auth-blob-2" />
        <div className="auth-blob auth-blob-3" />
        <div className="auth-orb auth-orb-1" />
        <div className="auth-orb auth-orb-2" />
        <div className="auth-orb auth-orb-3" />
      </div>
      <form className="auth-card" onSubmit={submit}>
        <div className="auth-brand">
          <h1 className="auth-wordmark">CartFlip<span className="brand-dot">.</span></h1>
          <p className="auth-sub">Create your account</p>
        </div>
        {error && <div className="auth-error">{error}</div>}
        <div className="auth-field">
          <span className="icon">person</span>
          <input value={username} onChange={(e) => setUsername(e.target.value)} placeholder="Username (min 3)" />
        </div>
        <div className="auth-field">
          <span className="icon">mail</span>
          <input value={email} onChange={(e) => setEmail(e.target.value)} placeholder="Email (optional)" />
        </div>
        <div className="auth-field">
          <span className="icon">lock</span>
          <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} placeholder="Password (min 4)" />
        </div>
        <button className="btn auth-submit" type="submit">
          Register <span className="icon" style={{ fontSize: 18 }}>arrow_forward</span>
        </button>
        <a href="/login" className="link">Already have an account? Login</a>
      </form>
    </div>
  );
}
