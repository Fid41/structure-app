// Thin typed fetch wrapper over the generated engine schema (./generated, from `npm run api:generate`).
// It adds the base URL and X-Engine-Token from the Electron preload bridge.
import { getEngineConnection } from "../features/engine/bridge";
import type { paths } from "./generated/schema";

export const TOKEN_HEADER = "X-Engine-Token";

/** Engine paths that have a GET operation. */
export type GetPath = {
  [P in keyof paths]: paths[P] extends { get: object } ? P : never;
}[keyof paths];

type GetOperation<P extends GetPath> = paths[P] extends { get: infer Op } ? Op : never;

/** The JSON body of a GET path's 200 response, as declared by the engine. */
export type GetResponse<P extends GetPath> =
  GetOperation<P> extends { responses: { 200: { content: { "application/json": infer Body } } } }
    ? Body
    : never;

/** A request to the engine that could not be made or did not succeed. */
export class EngineRequestError extends Error {
  readonly status: number | null;

  constructor(message: string, status: number | null = null) {
    super(message);
    this.name = "EngineRequestError";
    this.status = status;
  }
}

/** GET an engine path and return its typed JSON body. Throws EngineRequestError on failure. */
export async function engineGet<P extends GetPath>(path: P): Promise<GetResponse<P>> {
  const connection = await getEngineConnection();
  if (!connection) throw new EngineRequestError("Engine is not connected");
  const response = await fetch(`http://127.0.0.1:${connection.port}${path}`, {
    method: "GET",
    headers: { [TOKEN_HEADER]: connection.token },
  });
  if (!response.ok) {
    throw new EngineRequestError(`GET ${path} failed with ${response.status}`, response.status);
  }
  return (await response.json()) as GetResponse<P>;
}
