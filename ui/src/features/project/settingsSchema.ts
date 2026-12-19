// Project settings as the engine defines them: the new-project defaults, numeric limits and
// choices are read from the engine's OpenAPI schema (generated/openapi.json), so the setup
// screen never holds its own copy. The engine stays the authority (422 on bad settings).
import openapi from "../../api/generated/openapi.json";
import type { components } from "../../api/generated/schema";

type Schemas = components["schemas"];
export type ProjectSettings = Schemas["ProjectSettings"];
export type BS8110Settings = Schemas["BS8110Settings"];
export type EC2Settings = Schemas["EC2Settings"];
export type Covers = Schemas["Covers"];
export type ProjectResponse = Schemas["ProjectResponse"];
export type DesignCode = ProjectSettings["code"];

interface PropertySchema {
  minimum?: number;
  maximum?: number;
  exclusiveMinimum?: number;
  enum?: (string | number)[];
  maxLength?: number;
  $ref?: string;
}

const schemas = openapi.components.schemas as unknown as Record<
  string,
  { properties?: Record<string, PropertySchema>; enum?: (string | number)[]; default?: unknown }
>;

function property(model: string, field: string): PropertySchema {
  const found = schemas[model]?.properties?.[field];
  if (!found) throw new Error(`engine schema has no ${model}.${field}`);
  return found;
}

export interface NumberLimits {
  min: number;
  max: number;
}

/** The engine's minimum and maximum for a numeric setting. */
export function numberLimits(
  model:
    | "BS8110Settings"
    | "EC2Settings"
    | "Covers"
    | "BeamDetailing"
    | "BarChoice"
    | "ColumnDetailing"
    | "FoundationDetailing"
    | "ProjectSettings",
  field: string,
) {
  const { minimum, maximum } = property(model, field);
  if (minimum === undefined || maximum === undefined) {
    throw new Error(`engine schema gives no range for ${model}.${field}`);
  }
  return { min: minimum, max: maximum } satisfies NumberLimits;
}

/** Limits of a default size: more than the engine's exclusive minimum (0), no upper
 * limit. The engine also refuses sizes that are not whole millimetres (422). */
export function sizeLimits(field: string): NumberLimits {
  const { exclusiveMinimum, maximum } = property("DefaultSizes", field);
  if (exclusiveMinimum === undefined) {
    throw new Error(`engine schema gives no minimum for DefaultSizes.${field}`);
  }
  return { min: exclusiveMinimum, max: maximum ?? Number.POSITIVE_INFINITY };
}

/** The engine's allowed values for a setting (an inline enum or a referenced enum type). */
export function choices(model: string, field: string): (string | number)[] {
  const prop = property(model, field);
  const values = prop.enum ?? (prop.$ref ? schemas[prop.$ref.split("/").at(-1) ?? ""]?.enum : []);
  if (!values || values.length === 0)
    throw new Error(`engine schema gives no choices for ${field}`);
  return values;
}

/** Longest name, client or engineer text the engine accepts. */
export function textMaxLength(field: "name" | "client" | "engineer"): number | undefined {
  return property("ProjectSettings", field).maxLength;
}

/** New-project settings: the engine's practice defaults (CreateProjectRequest.settings). */
export function defaultSettings(): ProjectSettings {
  const create = schemas["CreateProjectRequest"]?.properties?.["settings"] as
    { default?: ProjectSettings } | undefined;
  if (!create?.default) throw new Error("engine schema gives no default project settings");
  return structuredClone(create.default);
}
