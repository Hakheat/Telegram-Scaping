import { useEffect, useState } from "react";

export default function TopLoader({ loading, activeJob = false }) {
  const [visible, setVisible] = useState(false);
  const [progress, setProgress] = useState(0);

  useEffect(() => {
    let trickleTimer;
    let hideTimer;

    if (loading) {
      setVisible(true);
      setProgress((prev) => (prev > 0 && prev < 90 ? prev : 24));
      trickleTimer = setInterval(() => {
        setProgress((prev) => {
          if (prev >= 90) return prev;
          const step = prev < 50 ? 12 : prev < 75 ? 6 : 2;
          return Math.min(90, prev + step);
        });
      }, 220);
    } else if (visible) {
      setProgress(100);
      hideTimer = setTimeout(() => {
        setVisible(false);
        setProgress(0);
      }, 280);
    }

    return () => {
      if (trickleTimer) clearInterval(trickleTimer);
      if (hideTimer) clearTimeout(hideTimer);
    };
  }, [loading, visible]);

  if (!visible && !activeJob) return null;

  return (
    <div
      className="top-loader"
      role="progressbar"
      aria-label="Loading"
      aria-busy={loading || activeJob}
    >
      {visible ? (
        <div
          className="top-loader-bar"
          style={{ width: `${progress}%` }}
        />
      ) : (
        <div className="top-loader-bar indeterminate" />
      )}
    </div>
  );
}
