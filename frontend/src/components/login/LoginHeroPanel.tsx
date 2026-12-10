import React from 'react';
import { ZeroOutMark } from '../UI';

const HERO_FEATURES = [
  {
    index: '01',
    title: 'Predictive ML Forecasting',
    text: 'Stockout risk projected for every facility-medicine pair.',
  },
  {
    index: '02',
    title: 'FEFO Expiry Intelligence',
    text: 'First-expiry-first-out flags batches at risk before they expire.',
  },
  {
    index: '03',
    title: 'OR-Tools Redistribution',
    text: 'Constrained transfers that protect donor safety stock.',
  },
];

/** Login showcase panel (brand, headline, feature list) shown on large screens. */
export const LoginHeroPanel: React.FC = () => (
  <div className="relative hidden flex-col overflow-hidden bg-brand-900 text-white lg:col-span-7 lg:flex">
    <div aria-hidden="true" className="absolute inset-0">
      <div className="absolute inset-0 login-hero-grid" />
      <div className="absolute inset-0 login-hero-glow" />
    </div>
    <div className="relative z-10 mx-auto flex w-full max-w-xl flex-1 flex-col justify-between px-6 py-12 lg:px-10">
      <div className="flex items-center gap-3">
        <ZeroOutMark className="h-10 w-10 text-white" />
        <div>
          <p className="text-base font-bold leading-tight tracking-[0.22em]">ZEROOUT</p>
          <p className="text-[11px] uppercase tracking-[0.18em] text-slate-300">Supply Intelligence</p>
        </div>
      </div>
      <div className="w-full space-y-8 py-12">
        <div className="space-y-4">
          <p className="text-4xl font-bold leading-tight tracking-tight">
            Prevent Essential Medicine Stockouts Before They Happen.
          </p>
          <p className="max-w-lg text-base leading-relaxed text-slate-300">
            Predictive demand forecasting, FEFO expiry intelligence, and constrained
            redistribution — one calm operating picture for the whole facility network.
          </p>
        </div>
        <div className="divide-y divide-white/10 border-y border-white/10">
          {HERO_FEATURES.map((feature) => (
            <div key={feature.index} className="flex gap-4 py-4">
              <span className="text-xs font-semibold tabular-nums text-accent-300">{feature.index}</span>
              <div>
                <p className="text-sm font-semibold text-white">{feature.title}</p>
                <p className="mt-0.5 text-xs leading-relaxed text-slate-300">{feature.text}</p>
              </div>
            </div>
          ))}
        </div>
      </div>
      <p className="text-xs tabular-nums text-slate-300">
        Deterministic Seed Network • 12 Facilities • 32 Essential Medicines
      </p>
    </div>
  </div>
);
