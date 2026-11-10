import { useEffect, useState } from "react";
import { getEngineConnection } from "./bridge";

export type EngineStatus = "connecting" | "connected" | "not_responding";

// Temporary hand-written call; unit 0.4 replaces it with the generated API client.
async function checkHealth(): Promise<boolean> {
  const connection = await getEngineConnection();
  if (!connection) return false;
  const response = await fetch(`http://127.0.0.1:${connection.port}/api/v1/health`, {
    headers: { "X-Engine-Token": connection.token },
  });
  return response.ok;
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
