import { useEffect, useState } from "react";
import { engineGet } from "../../api/client";

export type EngineStatus = "connecting" | "connected" | "not_responding";

async function checkHealth(): Promise<boolean> {
  const health = await engineGet("/api/v1/health");
  return health.status === "ok";
}

export function useEngineStatus(): EngineStatus {
  const [status, setStatus] = useState<EngineStatus>("connecting");

  useEffect(() => {
    let cancelled = false;
    checkHealth()
      .catch(() => false)
      .then((ok) => {
        if (!cancelled) setStatus(ok ? "connected" : "not_responding");
      });
    return () => {
      cancelled = true;
    };
  }, []);

  return status;
}
