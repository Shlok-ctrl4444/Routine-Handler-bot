import { lazy, type ComponentType, type LazyExoticComponent } from 'react';

export type SkillPage = ComponentType<{ onClose: () => void }>;

/** The page of each skill, by its id in backend/skills/registry.py. Each is loaded when it is first opened. */
export const PAGES: Record<string, LazyExoticComponent<SkillPage>> = {
  quant: lazy(() => import('../quant/Quant')),
};
