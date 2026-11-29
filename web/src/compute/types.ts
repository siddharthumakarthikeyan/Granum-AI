export type ParameterValue = string | number | boolean;

export interface ComputeParameter {
  label: string;
  kind: "integer" | "number" | "boolean" | "string" | "choice";
  default: ParameterValue;
  minimum: number | null;
  maximum: number | null;
  choices: string[];
}

export interface ComputeManifest {
  protocol: 1;
  id: string;
  version: string;
  title: string;
  description: string;
  entrypoint: string;
  inputs: Record<string, string[]>;
  parameters: Record<string, ComputeParameter>;
  outputs: Record<string, "integer" | "number" | "boolean" | "string">;
  wheels: { url: string; sha256: string }[];
}

export interface ComputeListing extends ComputeManifest { source: string; revision: string }
export interface InstalledCompute {
  id: string;
  manifest?: ComputeManifest;
  revision?: string;
  source?: string;
  installed_at?: number;
  health: string;
  health_error?: string | null;
}
export interface ComputeCatalogue {
  plugins: ComputeListing[];
  installed: InstalledCompute[];
  errors: { source: string; error: string }[];
  can_manage: boolean;
  can_run: boolean;
}
export interface ComputeRequest {
  plugin: string;
  revision: string;
  table: string;
  inputs: Record<string, string>;
  parameters: Record<string, ParameterValue>;
  prefix: string;
}
export interface ComputeResult {
  plugin?: string;
  version?: string;
  health?: string;
  uninstalled?: boolean;
  url?: string;
  project?: string;
  name?: string;
  columns?: string[];
  summary?: Record<string, unknown>;
}
