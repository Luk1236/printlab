import { API_BASE, request } from './core';

export type ModelParamValue = string | number | boolean;

export interface ModelField {
  key: string;
  type: 'number' | 'choice' | 'bool' | 'text';
  default: ModelParamValue;
  min?: number;
  max?: number;
  step?: number;
  options?: string[];
}

export interface GeneratorPlan {
  generator: string;
  params: Record<string, ModelParamValue>;
}

export interface PartsPlan {
  name: string;
  parts: Record<string, unknown>[];
}

export type ModelPlan = GeneratorPlan | PartsPlan;

export interface BuiltModel {
  id: string;
  size: [number, number, number];
  volume_cm3: number;
  pieces: number;
  triangles: number;
}

const post = <T>(path: string, body: unknown) =>
  request<T>(`/model-maker/${path}`, { method: 'POST', body: JSON.stringify(body) });

export const modelMakerApi = {
  generators: () =>
    request<{ generators: Record<string, ModelField[]>; ai: boolean; ai_model: string }>('/model-maker/generators'),
  plan: (text: string, previous?: PartsPlan) =>
    post<ModelPlan & { source: 'rules' | 'ai'; partial: boolean }>('plan', { text, previous }),
  build: (plan: ModelPlan) =>
    post<BuiltModel>('build', 'parts' in plan ? { parts: plan.parts } : { generator: plan.generator, params: plan.params }),
  save: (buildId: string, name: string) => post<{ id: number; filename: string }>(`build/${buildId}/save`, { name }),
  stlUrl: (buildId: string) => `${API_BASE}/model-maker/build/${buildId}`,
};
