import React from 'react';
import { AlertCircle } from 'lucide-react';

interface ErrorBoundaryProps {
  children: React.ReactNode;
}

interface ErrorBoundaryState {
  hasError: boolean;
}

/**
 * Global render/lazy-loading safety net: a failed chunk load or render error
 * shows an accessible recovery panel instead of a blank screen.
 */
export class ErrorBoundary extends React.Component<ErrorBoundaryProps, ErrorBoundaryState> {
  state: ErrorBoundaryState = { hasError: false };

  static getDerivedStateFromError(): ErrorBoundaryState {
    return { hasError: true };
  }

  componentDidCatch(error: Error) {
    // Details stay in the console/server logs; users see a generic message.
    console.error('ZeroOut render error:', error);
  }

  render() {
    if (this.state.hasError) {
      return (
        <div
          role="alert"
          className="flex min-h-screen flex-col items-center justify-center gap-4 bg-[#f7f7f5] p-6 text-center"
        >
          <AlertCircle className="h-10 w-10 text-red-600" aria-hidden="true" />
          <h1 className="text-lg font-semibold text-slate-900">Something went wrong loading this page</h1>
          <p className="max-w-md text-sm text-slate-600">
            A module may have failed to load, often because a new version was deployed while this tab was open.
            Reloading will fetch the latest version.
          </p>
          <button
            type="button"
            onClick={() => window.location.reload()}
            className="rounded-xl bg-brand-800 px-4 py-2 text-sm font-medium text-white shadow-sm transition-colors hover:bg-brand-700 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-700 focus-visible:ring-offset-2"
          >
            Reload page
          </button>
        </div>
      );
    }
    return this.props.children;
  }
}
