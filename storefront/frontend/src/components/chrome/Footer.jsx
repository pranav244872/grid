import { Link, useLocation } from "react-router-dom";
import { getUser } from "../../api";

/* ── Footer ── */
export default function Footer() {
  const u = getUser();
  const loc = useLocation();
  const isLoginPage = loc.pathname === "/login" || loc.pathname === "/register";
  if (isLoginPage) return null;
  const isAdminPage = loc.pathname.startsWith("/admin") || (u && u.role === "admin");
  return (
    <footer className="site-footer">
      <div className="footer-inner">
        <div className="footer-col footer-brand-col">
          <div className="footer-brand">
            <span>CartFlip</span><span className="brand-dot">.</span>
          </div>
          <p className="footer-tagline">
            Intelligent shopping powered by personalized customer discovery.
            Every interaction is processed to deliver the most relevant experience.
          </p>
        </div>
        {!isAdminPage && (
          <>
            <div className="footer-col">
              <h4>Shop</h4>
              <Link to="/">All Products</Link>
              <Link to="/?category=Electronics">Electronics</Link>
              <Link to="/?category=Fashion">Fashion</Link>
              <Link to="/?category=Home+%26+Kitchen">Home & Kitchen</Link>
              <Link to="/?category=Beauty">Beauty</Link>
            </div>
            <div className="footer-col">
              <h4>Help</h4>
              <span>Track Order</span>
              <span>Return Policy</span>
              <span>Cancellations</span>
              <span>Payments</span>
              <span>FAQ</span>
            </div>
            <div className="footer-col">
              <h4>About</h4>
              <span>About CartFlip</span>
              <span>Flipkart GRiD 8.0</span>
              <span>SIGIR Dataset</span>
              <span>Customer Transparency</span>
              <span>Contact Us</span>
            </div>
          </>
        )}
      </div>
      <div className="footer-bottom">
        <span>© 2025 CartFlip · Flipkart GRiD 8.0 Hackathon</span>
        <span className="footer-bottom-links">
          <span>Privacy</span>
          <span>Terms</span>
          <span>Cookies</span>
        </span>
      </div>
    </footer>
  );
}
