import ReactDOM from "react-dom/client";
import { BrowserRouter, Routes, Route, Navigate } from "react-router-dom";
// CSS cascade order: base → chrome → pages → interactive surfaces. Keep the
// order below (later files win ties), it mirrors the original styles.css.
import "./styles/base.css";
import "./components/chrome/chrome.css";
import "./pages/home/home.css";
import "./pages/product/product.css";
import "./pages/cart/cart.css";
import "./pages/auth/auth.css";
import "./pages/admin/admin.css";
import "./components/widgets/widgets.css";
import "./components/chat/chat.css";
import "./components/modals/modals.css";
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
import { Nav, OfferStrip, Footer, GlobalSidebarRail, GlobalChrome, GlobalResetShortcut } from "./components/chrome";
import { RequireAuth, RequireAdmin } from "./components/authGuards";

export default function App() {
  return (
    <BrowserRouter>
      <CartProvider>
        <SessionProvider>
          <Nav />
          <OfferStrip />
          <GlobalChrome />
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
