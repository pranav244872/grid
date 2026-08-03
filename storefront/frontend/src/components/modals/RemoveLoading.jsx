import { useEffect, useRef, useState } from "react";

const MIN_VISIBLE_MS = 350;

/**
 * Blocking loading shown while the RC_PRICE removal preview evaluates.
 * Full-screen blur + bare spinner (blocks pointer input), self-minimizing
 * display time so a fast verdict (~150-700ms) doesn't flash a sub-second flash.
 */
export default function RemoveLoading({ show }) {
  const [visible, setVisible] = useState(false);
  const showTsRef = useRef(0);

  useEffect(() => {
    if (show) {
      showTsRef.current = Date.now();
      setVisible(true);
      return;
    }
    if (!visible) return;
    const elapsed = Date.now() - showTsRef.current;
    if (elapsed >= MIN_VISIBLE_MS) {
      setVisible(false);
      return;
    }
    const t = setTimeout(() => setVisible(false), MIN_VISIBLE_MS - elapsed);
    return () => clearTimeout(t);
  }, [show, visible]);

  if (!visible) return null;

  return (
    <div className="rm-loading" role="status" aria-label="Loading">
      <div className="rm-loading-spinner" />
    </div>
  );
}
