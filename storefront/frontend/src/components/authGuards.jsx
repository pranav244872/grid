import { Navigate } from "react-router-dom";
import { getToken, getUser } from "../api";

export function RequireAuth({ children }) {
  const u = getUser();
  if (!getToken()) return <Navigate to="/login" replace />;
  if (u && u.role === "admin") return <Navigate to="/admin" replace />;
  return children;
}

export function RequireAdmin({ children }) {
  const u = getUser();
  if (!getToken()) return <Navigate to="/login" replace />;
  if (!u || u.role !== "admin") return <Navigate to="/" replace />;
  return children;
}
