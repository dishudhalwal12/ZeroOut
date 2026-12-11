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
          className="flex min-h-screen flex-col items-center justify-center gap-4 bg-[#0B0B0D] p-6 text-center"
        >
          <AlertCircle className="h-10 w-10 text-[#FF8A80]" aria-hidden="true" />
          <h1 className="text-lg font-semibold text-[#F8F8FA]">Something went wrong loading this page</h1>
          <p className="max-w-md text-sm text-[#B4B4BE]">
            A module may have failed to load, often because a new version was deployed while this tab was open.
            Reloading will fetch the latest version.
          </p>
          <button
            type="button"
            onClick={() => window.location.reload()}
            className="rounded-xl bg-[#C7B8EA] px-4 py-2 text-sm font-semibold text-[#0D0D10] shadow-sm transition-colors hover:bg-[#D4C8F2] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#C7B8EA] focus-visible:ring-offset-2 ring-offset-[#0B0B0D]"
          >
            Reload page
          </button>
        </div>
      );
    }
    return this.props.children;
  }
}
