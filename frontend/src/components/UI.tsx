import React, { useId, useRef, useState } from 'react';
import { AlertCircle, AlertOctagon, AlertTriangle, CheckCircle2, Clock, Loader2, X } from 'lucide-react';
import { useAccessibleDialog } from '../hooks/useAccessibleDialog';

/** Bespoke brand monogram: geometric slashed-zero (Ø) precision mark on a dark rounded tile with a teal corner notch. Decorative — adjacent wordmark text carries the name. */
/** ZeroOut brand mark (inline SVG logo). */
export const ZeroOutMark: React.FC<{ className?: string }> = ({ className = 'h-8 w-8' }) => (
  <svg
    viewBox="0 0 32 32"
    className={className}
    fill="none"
    aria-hidden="true"
    focusable="false"
  >
    <rect x="1" y="1" width="30" height="30" rx="7" fill="#09090b" stroke="rgba(255,255,255,0.16)" />
    <circle cx="16" cy="16" r="8" stroke="#ffffff" strokeWidth="3.4" />
    <line x1="10.8" y1="21.2" x2="21.2" y2="10.8" stroke="#ffffff" strokeWidth="3.4" strokeLinecap="round" />
    <path d="M22.5 3.2h3.3a3 3 0 0 1 3 3v3.3" stroke="#14b8a6" strokeWidth="2.4" strokeLinecap="round" />
  </svg>
);

/** Surface card container used by every page panel. */
export const Card: React.FC<{
  children: React.ReactNode;
  className?: string;
}> = ({ children, className = '' }) => (
  <div className={`bg-white/80 backdrop-blur-md rounded-2xl border border-slate-200/90 shadow-[0_1px_2px_rgba(9,9,11,0.04),0_8px_24px_-12px_rgba(9,9,11,0.08)] ${className}`}>
    {children}
  </div>
);

/** Status/risk badge with semantic colour variants. */
export const Badge: React.FC<{
  variant?: 'critical' | 'high' | 'medium' | 'low' | 'neutral' | 'navy';
  children: React.ReactNode;
}> = ({ variant = 'neutral', children }) => {
  const styles: Record<string, string> = {
    critical: 'bg-red-50 text-red-700 border-red-200',
    high: 'bg-amber-50 text-amber-800 border-amber-200',
    medium: 'bg-accent-50 text-accent-700 border-accent-200',
    low: 'bg-emerald-50 text-emerald-700 border-emerald-200',
    neutral: 'bg-slate-100 text-slate-700 border-slate-200',
    navy: 'bg-brand-800 text-white border-brand-900',
  };
  // Status is never color-only: risk/expiry badges pair a distinct semantic
  // icon (aria-hidden, text label alongside) with their color.
  const icons: Record<string, React.ReactNode> = {
    critical: <AlertOctagon className="mr-1 h-3.5 w-3.5 shrink-0" aria-hidden="true" />,
    high: <AlertTriangle className="mr-1 h-3.5 w-3.5 shrink-0" aria-hidden="true" />,
    medium: <Clock className="mr-1 h-3.5 w-3.5 shrink-0" aria-hidden="true" />,
    low: <CheckCircle2 className="mr-1 h-3.5 w-3.5 shrink-0" aria-hidden="true" />,
  };
  return (
    <span
      className={`inline-flex items-center capitalize px-2.5 py-0.5 rounded-full text-xs font-medium border ${
        styles[variant] || styles.neutral
      }`}
    >
      {icons[variant] ?? <span aria-hidden="true" className="mr-1.5 h-1.5 w-1.5 rounded-full bg-current" />}
      {children}
    </span>
  );
};

/** Map a risk/status label to a Badge variant. */
export function riskVariant(risk: string): 'critical' | 'high' | 'medium' | 'low' | 'neutral' {
  const r = risk.toLowerCase();
  if (r === 'critical' || r === 'expired') return 'critical';
  if (r === 'high' || r === 'approaching expiry') return 'high';
  if (r === 'medium') return 'medium';
  if (r === 'low' || r === 'safe' || r === 'completed' || r === 'approved') return 'low';
  return 'neutral';
}

/** Primary/outline/danger button with shared focus rings. */
export const Button: React.FC<
  React.ButtonHTMLAttributes<HTMLButtonElement> & {
    variant?: 'primary' | 'secondary' | 'danger' | 'outline';
    size?: 'sm' | 'md';
  }
> = ({ variant = 'primary', size = 'md', className = '', children, ...props }) => {
  const base =
    'inline-flex items-center justify-center gap-2 font-medium rounded-xl transition-all focus:outline-none focus:ring-2 focus:ring-brand-700 focus:ring-offset-1 disabled:opacity-50 disabled:cursor-not-allowed';
  const variants: Record<string, string> = {
    primary: 'bg-brand-800 text-white hover:bg-brand-700 shadow-sm',
    secondary: 'bg-slate-100 text-slate-800 hover:bg-slate-200',
    danger: 'bg-red-600 text-white hover:bg-red-700 shadow-sm',
    outline: 'border border-slate-500 bg-white/90 text-slate-900 hover:bg-slate-100',
  };
  const sizes: Record<string, string> = {
    sm: 'px-3 py-1.5 text-xs min-h-[32px] min-w-[32px]',
    md: 'px-4 py-2 text-sm',
  };
  return (
    <button
      className={`${base} ${variants[variant]} ${sizes[size]} ${className}`}
      {...props}
    >
      {children}
    </button>
  );
};

/** Dashboard KPI stat card with icon and accent tone. */
export const StatCard: React.FC<{
  title: string;
  value: string | number;
  subtitle?: string;
  icon: React.ReactNode;
  accent?: 'navy' | 'red' | 'amber' | 'green';
}> = ({ title, value, subtitle, icon, accent = 'navy' }) => {
  const dots: Record<string, string> = {
    navy: '',
    red: 'bg-red-600',
    amber: 'bg-amber-600',
    green: 'bg-emerald-600',
  };
  return (
    <Card className="p-5 transition-colors hover:border-slate-300">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-[0.08em] text-slate-600">
            {accent !== 'navy' && (
              <span aria-hidden="true" className={`h-1.5 w-1.5 shrink-0 rounded-full ${dots[accent]}`} />
            )}
            {title}
          </p>
          <p className="mt-2 text-3xl font-semibold tracking-tight tabular-nums text-slate-900">{value}</p>
          {subtitle && <p className="mt-1 text-xs text-slate-600">{subtitle}</p>}
        </div>
        <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg border border-slate-200/80 bg-slate-100/90 text-slate-700">{icon}</div>
      </div>
    </Card>
  );
};

/** Polite loading announcement (role=status). */
export const LoadingSpinner: React.FC<{ label?: string }> = ({ label = 'Loading data...' }) => (
  <div
    role="status"
    aria-live="polite"
    className="flex items-center justify-center py-12 text-slate-600 gap-2"
  >
    <Loader2 className="w-5 h-5 animate-spin text-brand-700" aria-hidden="true" />
    <span className="text-sm">{label}</span>
  </div>
);

/** Dismissible error alert banner (role=alert). */
export const ErrorBanner: React.FC<{ message: string; onDismiss?: () => void; id?: string }> = ({
  message,
  onDismiss,
  id,
}) => (
  <div
    id={id}
    role="alert"
    className="flex items-center justify-between gap-3 p-3.5 rounded-xl bg-red-50 border border-red-200 text-red-800 text-sm shadow-sm"
  >
    <div className="flex items-center gap-2">
      <AlertCircle className="w-4 h-4 shrink-0" />
      <span>{message}</span>
    </div>
    {onDismiss && (
      <button onClick={onDismiss} aria-label="Dismiss error" className="inline-flex min-h-[32px] min-w-[32px] items-center justify-center rounded hover:opacity-70 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-700 focus-visible:ring-offset-2">
        <X className="w-4 h-4" />
      </button>
    )}
  </div>
);

/** Dismissible success announcement (role=status). */
export const SuccessBanner: React.FC<{ message: string; onDismiss?: () => void }> = ({
  message,
  onDismiss,
}) => (
  <div
    role="status"
    aria-live="polite"
    className="flex items-center justify-between gap-3 p-3.5 rounded-xl bg-emerald-50 border border-emerald-200 text-emerald-800 text-sm shadow-sm"
  >
    <div className="flex items-center gap-2">
      <CheckCircle2 className="w-4 h-4 shrink-0" />
      <span>{message}</span>
    </div>
    {onDismiss && (
      <button onClick={onDismiss} aria-label="Dismiss notification" className="inline-flex min-h-[32px] min-w-[32px] items-center justify-center rounded hover:opacity-70 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-700 focus-visible:ring-offset-2">
        <X className="w-4 h-4" />
      </button>
    )}
  </div>
);

/** Empty-results placeholder with icon, title, and hint. */
export const EmptyState: React.FC<{ title: string; description: string }> = ({
  title,
  description,
}) => (
  <div className="text-center py-12 px-4 border border-dashed border-slate-500 rounded-2xl bg-slate-50/80">
    <p className="text-sm font-semibold text-slate-700">{title}</p>
    <p className="mt-1 text-xs text-slate-600 max-w-md mx-auto">{description}</p>
  </div>
);

/** Accessible confirm dialog: focus trap, Escape, busy guard. */
export const ConfirmDialog: React.FC<{
  open: boolean;
  title: string;
  message: string;
  confirmLabel?: string;
  danger?: boolean;
  busy?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}> = ({
  open,
  title,
  message,
  confirmLabel = 'Confirm',
  danger = false,
  busy = false,
  onConfirm,
  onCancel,
}) => {
  const dialogRef = useRef<HTMLDivElement | null>(null);
  const titleId = useId();
  const descriptionId = useId();
  // Initial focus lands on the first control (Cancel): pressing Enter can
  // never accidentally confirm a destructive action.
  useAccessibleDialog(dialogRef, open, onCancel, { dismissible: !busy });

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-brand-900/60 backdrop-blur-sm p-4"
      onMouseDown={(event) => {
        if (!busy && event.target === event.currentTarget) onCancel();
      }}
    >
      <div
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        aria-describedby={descriptionId}
        tabIndex={-1}
        className="w-full max-w-md rounded-2xl border border-slate-200 bg-white p-6 shadow-2xl"
      >
        <h3 id={titleId} className="text-lg font-semibold text-slate-900">
          {title}
        </h3>
        <p id={descriptionId} className="mt-2 text-sm text-slate-600">
          {message}
        </p>
        <div className="mt-6 flex justify-end gap-3">
          <Button variant="outline" onClick={onCancel} disabled={busy}>
            Cancel
          </Button>
          <Button variant={danger ? 'danger' : 'primary'} onClick={onConfirm} disabled={busy}>
            {busy ? 'Working…' : confirmLabel}
          </Button>
        </div>
      </div>
    </div>
  );
};

/**
 * Accessible chart wrapper.
 *
 * Renders the chart as a single `role="img"` with a descriptive `aria-label`,
 * and pairs it with an `.sr-only` data table so screen-reader users receive the
 * same key figures as sighted users (WCAG 2.2 AA, 1.1.1 + 1.3.1).
 */
/** Chart wrapper pairing the visual with a screen-reader data table. */
export const AccessibleChart: React.FC<{
  label: string;
  summary: { label: string; value: string | number }[];
  heightClass?: string;
  children: React.ReactNode;
}> = ({ label, summary, heightClass = 'h-64', children }) => {
  const [tableOpen, setTableOpen] = useState(false);
  const panelId = useId();
  return (
    <div>
      <div role="img" aria-label={label} className={`${heightClass} w-full`}>
        <div
          aria-hidden="true"
          className="h-full w-full"
          ref={(el) => {
            // Visual-only chart: make its subtree inert so no Recharts element
            // inside aria-hidden can receive focus (axe aria-hidden-focus).
            el?.setAttribute('inert', '');
          }}
        >
          {children}
        </div>
      </div>
      <button
        type="button"
        aria-expanded={tableOpen}
        aria-controls={panelId}
        onClick={() => setTableOpen((open) => !open)}
        className="mt-2 inline-flex min-h-[32px] items-center rounded-lg border border-brand-700 px-2.5 py-1 text-xs font-semibold text-brand-800 bg-white hover:bg-brand-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-700 focus-visible:ring-offset-2"
      >
        {tableOpen ? 'Hide data table' : 'View data table'}
      </button>
      {tableOpen && (
        <div id={panelId} className="mt-2 overflow-x-auto rounded-xl border border-slate-200">
          <table className="w-full text-left text-xs">
            <caption className="px-3 py-2 text-left font-semibold text-slate-700">{label} — data table</caption>
            <thead>
              <tr className="border-y border-slate-200 bg-slate-50">
                <th scope="col" className="px-3 py-1.5 font-semibold text-slate-700">Series</th>
                <th scope="col" className="px-3 py-1.5 font-semibold text-slate-700">Value</th>
              </tr>
            </thead>
            <tbody>
              {summary.map((row) => (
                <tr key={`${row.label}-${row.value}`} className="border-b border-slate-100 last:border-0">
                  <th scope="row" className="px-3 py-1.5 font-medium text-slate-800">{row.label}</th>
                  <td className="px-3 py-1.5 tabular-nums text-slate-800">{row.value}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <table className="sr-only">
        <caption>{label}</caption>
        <thead>
          <tr>
            <th scope="col">Series</th>
            <th scope="col">Value</th>
          </tr>
        </thead>
        <tbody>
          {summary.map((row) => (
            <tr key={`${row.label}-${row.value}`}>
              <th scope="row">{row.label}</th>
              <td>{row.value}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
};
