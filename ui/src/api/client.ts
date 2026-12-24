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

/** Engine paths that have a POST operation with a JSON body. */
export type PostPath = {
  [P in keyof paths]: paths[P] extends { post: object } ? P : never;
}[keyof paths];

type PostOperation<P extends PostPath> = paths[P] extends { post: infer Op } ? Op : never;

/** The JSON request body of a POST path. */
export type PostBody<P extends PostPath> =
  PostOperation<P> extends { requestBody: { content: { "application/json": infer Body } } }
    ? Body
    : never;

/** The JSON body of a POST path's 200 response. */
export type PostResponse<P extends PostPath> =
  PostOperation<P> extends { responses: { 200: { content: { "application/json": infer Body } } } }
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

/** GET an engine path (with optional query parameters) and return its typed JSON body.
 * Throws EngineRequestError on failure. */
export async function engineGet<P extends GetPath>(
  path: P,
  query?: Record<string, string>,
): Promise<GetResponse<P>> {
  const connection = await getEngineConnection();
  if (!connection) throw new EngineRequestError("Engine is not connected");
  const search = query ? `?${new URLSearchParams(query).toString()}` : "";
  const response = await fetch(`http://127.0.0.1:${connection.port}${path}${search}`, {
    method: "GET",
    headers: { [TOKEN_HEADER]: connection.token },
  });
  if (!response.ok) {
    throw new EngineRequestError(`GET ${path} failed with ${response.status}`, response.status);
  }
  return (await response.json()) as GetResponse<P>;
}

/** The body argument of a POST path: none when the operation takes no body. */
type BodyArgs<P extends PostPath> = [PostBody<P>] extends [never] ? [] : [body: PostBody<P>];

/** POST a JSON body to an engine path and return its typed JSON body. Throws
 * EngineRequestError on failure, with the engine's message when it gives one (422). */
export async function enginePost<P extends PostPath>(
  path: P,
  ...[body]: BodyArgs<P>
): Promise<PostResponse<P>> {
  const response = await post(path, body);
  return (await response.json()) as PostResponse<P>;
}

/** POST a JSON body to an engine path that answers with a PDF, and return the file's
 * bytes. Throws EngineRequestError on failure, with the engine's message (422). */
export async function enginePostPdf<P extends PostPath>(
  path: P,
  body: PostBody<P>,
): Promise<Uint8Array> {
  const response = await post(path, body);
  return new Uint8Array(await response.arrayBuffer());
}

/** POST to a path with path parameters that answers with a PDF (a stored beam's calc sheet,
 * spec 18); the file's bytes. */
export async function enginePostPdfAt<P extends PostPath>(
  path: P,
  params: Record<string, string>,
  body: PostBody<P>,
): Promise<Uint8Array> {
  const response = await send("POST", withParams(path, params), body);
  return new Uint8Array(await response.arrayBuffer());
}

/** Engine paths that have a PUT operation with a JSON body. */
export type PutPath = {
  [P in keyof paths]: paths[P] extends { put: object } ? P : never;
}[keyof paths];

type PutOperation<P extends PutPath> = paths[P] extends { put: infer Op } ? Op : never;

export type PutBody<P extends PutPath> =
  PutOperation<P> extends { requestBody: { content: { "application/json": infer Body } } }
    ? Body
    : never;

export type PutResponse<P extends PutPath> =
  PutOperation<P> extends { responses: { 200: { content: { "application/json": infer Body } } } }
    ? Body
    : never;

/** Engine paths that have a DELETE operation. */
export type DeletePath = {
  [P in keyof paths]: paths[P] extends { delete: object } ? P : never;
}[keyof paths];

type DeleteOperation<P extends DeletePath> = paths[P] extends { delete: infer Op } ? Op : never;

export type DeleteResponse<P extends DeletePath> =
  DeleteOperation<P> extends {
    responses: { 200: { content: { "application/json": infer Body } } };
  }
    ? Body
    : never;

/** Fill `{name}` path parameters ("/grids/{grid_id}" with { grid_id: "G1" }). */
function withParams(path: string, params: Record<string, string>): string {
  return path.replace(/\{(\w+)\}/g, (_, name: string) => encodeURIComponent(params[name] ?? ""));
}

/** PUT a JSON body to an engine path with path parameters; typed like enginePost. */
export async function enginePut<P extends PutPath>(
  path: P,
  params: Record<string, string>,
  body: PutBody<P>,
): Promise<PutResponse<P>> {
  const response = await send("PUT", withParams(path, params), body);
  return (await response.json()) as PutResponse<P>;
}

/** POST to an engine path with path parameters ("/grids/{grid_id}/lines"). */
export async function enginePostAt<P extends PostPath>(
  path: P,
  params: Record<string, string>,
  body: PostBody<P>,
): Promise<PostResponse<P>> {
  const response = await send("POST", withParams(path, params), body);
  return (await response.json()) as PostResponse<P>;
}

/** POST to an engine path with path parameters and no body ("/jobs/{job_id}/cancel"). */
export async function enginePostActionAt<P extends PostPath>(
  path: P,
  params: Record<string, string>,
): Promise<PostResponse<P>> {
  const response = await send("POST", withParams(path, params), undefined);
  return (await response.json()) as PostResponse<P>;
}

/** GET an engine path with path parameters ("/underlays/drawings/{drawing_id}/geometry");
 * the engine's error message on failure, as the other calls. */
export async function engineGetAt<P extends GetPath>(
  path: P,
  params: Record<string, string>,
  query?: Record<string, string>,
): Promise<GetResponse<P>> {
  const search = query ? `?${new URLSearchParams(query).toString()}` : "";
  const response = await send("GET", withParams(path, params) + search, undefined);
  return (await response.json()) as GetResponse<P>;
}

/** GET an engine file (CSV) as bytes, with optional query parameters (repeatable).
 * Throws EngineRequestError on failure, with the engine's message (422). */
/** GET a generated file at a path with parameters (a drawing's DXF, 6.6). */
export async function engineGetBytesAt(
  path: GetPath,
  params: Record<string, string>,
): Promise<Uint8Array> {
  const response = await send("GET", withParams(path, params), undefined);
  return new Uint8Array(await response.arrayBuffer());
}

export async function engineGetBytes(path: GetPath, query?: URLSearchParams): Promise<Uint8Array> {
  const search = query && query.size > 0 ? `?${query.toString()}` : "";
  const response = await send("GET", `${path}${search}`, undefined);
  return new Uint8Array(await response.arrayBuffer());
}

/** GET an engine path with repeatable query parameters (?storey=a&storey=b); typed JSON.
 * Throws EngineRequestError on failure, with the engine's message (422). */
export async function engineGetQuery<P extends GetPath>(
  path: P,
  query: URLSearchParams,
): Promise<GetResponse<P>> {
  const search = query.size > 0 ? `?${query.toString()}` : "";
  const response = await send("GET", `${path}${search}`, undefined);
  return (await response.json()) as GetResponse<P>;
}

/** DELETE an engine path with path parameters; typed like enginePost. */
export async function engineDelete<P extends DeletePath>(
  path: P,
  params: Record<string, string>,
): Promise<DeleteResponse<P>> {
  const response = await send("DELETE", withParams(path, params), undefined);
  return (await response.json()) as DeleteResponse<P>;
}

function post(path: PostPath, body: unknown): Promise<Response> {
  return send("POST", path, body);
}

async function send(method: string, path: string, body: unknown): Promise<Response> {
  const connection = await getEngineConnection();
  if (!connection) throw new EngineRequestError("Engine is not connected");
  const response = await fetch(`http://127.0.0.1:${connection.port}${path}`, {
    method,
    headers:
      body === undefined
        ? { [TOKEN_HEADER]: connection.token }
        : { [TOKEN_HEADER]: connection.token, "Content-Type": "application/json" },
    ...(body === undefined ? {} : { body: JSON.stringify(body) }),
  });
  if (!response.ok) {
    const detail = errorDetail(await response.json().catch(() => null));
    const message = detail ?? `${method} ${path} failed with ${response.status}`;
    throw new EngineRequestError(message, response.status);
  }
  return response;
}

/** The engine's error text: a string `detail`, or FastAPI's validation list
 * ("field: message; …"). Null when the body has neither. */
export function errorDetail(body: unknown): string | null {
  if (typeof body !== "object" || body === null || !("detail" in body)) return null;
  const detail = body.detail;
  if (typeof detail === "string") return detail;
  if (!Array.isArray(detail)) return null;
  const parts = detail.flatMap((item: unknown) => {
    if (typeof item !== "object" || item === null || !("msg" in item)) return [];
    const msg = String(item.msg);
    const loc = "loc" in item && Array.isArray(item.loc) ? item.loc.slice(1).join(".") : "";
    return [loc ? `${loc}: ${msg}` : msg];
  });
  return parts.length > 0 ? parts.join("; ") : null;
}
