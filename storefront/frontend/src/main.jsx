import ReactDOM from "react-dom/client";
import { BrowserRouter, Routes, Route, Navigate } from "react-router-dom";
import "./styles.css";
import Login from "./pages/Login";
import Register from "./pages/Register";
import Home from "./pages/Home";
import Product from "./pages/Product";
import Cart from "./pages/Cart";
import AdminLayout from "./pages/admin/AdminLayout";
import AdminOverview from "./pages/admin/Overview";
import AdminSessions from "./pages/admin/Sessions";
import AdminSessionDetail from "./pages/admin/SessionDetail";
import AdminInterventions from "./pages/admin/Interventions";
import AdminUsers from "./pages/admin/Users";
import AdminUserDetail from "./pages/admin/UserDetail";
import { SessionProvider } from "./components/SessionState";
import { CartProvider } from "./components/CartProvider";
import { Nav, OfferStrip, Footer, GlobalSidebarRail, GlobalInterventionToast, GlobalResetShortcut } from "./components/Layout";
import { RequireAuth, RequireAdmin } from "./components/authGuards";

export default function App() {
  return (
    <BrowserRouter>
      <CartProvider>
        <SessionProvider>
          <Nav />
          <OfferStrip />
          <GlobalInterventionToast />
          <GlobalResetShortcut />
          <GlobalSidebarRail />
          <Routes>
            <Route path="/login" element={<Login />} />
            <Route path="/register" element={<Register />} />
            <Route path="/" element={<RequireAuth><Home /></RequireAuth>} />
            <Route path="/product/:sku" element={<RequireAuth><Product /></RequireAuth>} />
            <Route path="/cart" element={<RequireAuth><Cart /></RequireAuth>} />
            <Route path="/admin" element={<RequireAdmin><AdminLayout /></RequireAdmin>}>
              <Route index element={<AdminOverview />} />
              <Route path="sessions" element={<AdminSessions />} />
              <Route path="session/:sessionId" element={<AdminSessionDetail />} />
              <Route path="interventions" element={<AdminInterventions />} />
              <Route path="users" element={<AdminUsers />} />
              <Route path="users/:userId" element={<AdminUserDetail />} />
            </Route>
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
          <Footer />
        </SessionProvider>
      </CartProvider>
    </BrowserRouter>
  );
}

ReactDOM.createRoot(document.getElementById("root")).render(<App />);
