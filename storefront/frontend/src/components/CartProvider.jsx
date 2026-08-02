import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { api, getToken } from "../api";

const CartCtx = createContext({ count: 0, refresh: () => {} });
export function useCart() {
  return useContext(CartCtx);
}

export function CartProvider({ children }) {
  const [count, setCount] = useState(0);
  const refresh = useCallback(async () => {
    if (!getToken()) return;
    try {
      const c = await api("/cart");
      setCount(c.count || 0);
    } catch { /* fail-open */ }
  }, []);
  useEffect(() => { refresh(); }, [refresh]);
  return <CartCtx.Provider value={{ count, refresh }}>{children}</CartCtx.Provider>;
}
