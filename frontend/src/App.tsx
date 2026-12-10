import React, { Suspense, lazy } from 'react';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { AuthProvider, useAuth } from './contexts/AuthContext';
import { ErrorBoundary } from './components/ErrorBoundary';
import { DashboardLayout } from './layouts/DashboardLayout';
import { LoadingSpinner } from './components/UI';
import { LoginPage } from './pages/LoginPage';
import { ChangePasswordGate } from './components/ChangePasswordGate';

const DashboardPage = lazy(() => import('./pages/DashboardPage').then((m) => ({ default: m.DashboardPage })));
const PredictionsPage = lazy(() => import('./pages/PredictionsPage').then((m) => ({ default: m.PredictionsPage })));
const RedistributionPage = lazy(() => import('./pages/RedistributionPage').then((m) => ({ default: m.RedistributionPage })));
const TransfersPage = lazy(() => import('./pages/TransfersPage').then((m) => ({ default: m.TransfersPage })));
const ProcurementPage = lazy(() => import('./pages/ProcurementPage').then((m) => ({ default: m.ProcurementPage })));
const ExpiryPage = lazy(() => import('./pages/ExpiryPage').then((m) => ({ default: m.ExpiryPage })));
const SimulationPage = lazy(() => import('./pages/SimulationPage').then((m) => ({ default: m.SimulationPage })));
const AssistantPage = lazy(() => import('./pages/AssistantPage').then((m) => ({ default: m.AssistantPage })));
const FacilitiesPage = lazy(() => import('./pages/FacilitiesPage').then((m) => ({ default: m.FacilitiesPage })));
const MedicinesPage = lazy(() => import('./pages/MedicinesPage').then((m) => ({ default: m.MedicinesPage })));
const InventoryPage = lazy(() => import('./pages/InventoryPage').then((m) => ({ default: m.InventoryPage })));
const ReportsPage = lazy(() => import('./pages/ReportsPage').then((m) => ({ default: m.ReportsPage })));
const AlertsPage = lazy(() => import('./pages/AlertsPage').then((m) => ({ default: m.AlertsPage })));
const UsersPage = lazy(() => import('./pages/UsersPage').then((m) => ({ default: m.UsersPage })));
const SettingsPage = lazy(() => import('./pages/SettingsPage').then((m) => ({ default: m.SettingsPage })));

const ProtectedRoute: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const { user, loading } = useAuth();
  if (loading) return <LoadingSpinner label="Verifying session..." />;
  if (!user) return <Navigate to="/login" replace />;
  if (user.must_change_password) return <ChangePasswordGate />;
  return <>{children}</>;
};

/** Root app: auth provider, protected routes, lazy page chunks. */
export const App: React.FC = () => {
  return (
    <AuthProvider>
      <BrowserRouter>
        <ErrorBoundary>
        <Suspense fallback={<LoadingSpinner label="Loading module..." />}>
          <Routes>
            <Route path="/login" element={<LoginPage />} />
            <Route
              path="/"
              element={
                <ProtectedRoute>
                  <DashboardLayout />
                </ProtectedRoute>
              }
            >
              <Route index element={<DashboardPage />} />
              <Route path="predictions" element={<PredictionsPage />} />
              <Route path="redistribution" element={<RedistributionPage />} />
              <Route path="transfers" element={<TransfersPage />} />
              <Route path="procurement" element={<ProcurementPage />} />
              <Route path="expiry" element={<ExpiryPage />} />
              <Route path="simulation" element={<SimulationPage />} />
              <Route path="assistant" element={<AssistantPage />} />
              <Route path="facilities" element={<FacilitiesPage />} />
              <Route path="medicines" element={<MedicinesPage />} />
              <Route path="inventory" element={<InventoryPage />} />
              <Route path="reports" element={<ReportsPage />} />
              <Route path="alerts" element={<AlertsPage />} />
              <Route path="users" element={<UsersPage />} />
              <Route path="settings" element={<SettingsPage />} />
            </Route>
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </Suspense>
        </ErrorBoundary>
      </BrowserRouter>
    </AuthProvider>
  );
};

export default App;
