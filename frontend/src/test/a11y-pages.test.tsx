import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { describe, it, expect, vi } from 'vitest';
import { MemoryRouter } from 'react-router-dom';


import { AssistantPage } from '../pages/AssistantPage';
import { DashboardPage } from '../pages/DashboardPage';
import { ExpiryPage } from '../pages/ExpiryPage';
import { api } from '../services/api';

const OVERVIEW = {
  counts: { Expired: 1, Critical: 1, 'Approaching Expiry': 1, Safe: 5 },
  units: { Expired: 10, Critical: 20, 'Approaching Expiry': 30, Safe: 400 },
  total_batches: 8,
  at_risk_batches: [
    {
      batch_id: 1,
      batch_number: 'B-CRIT-01',
      facility_id: 1,
      facility_name: 'Facility A',
      medicine_id: 1,
      medicine_name: 'Medicine X',
      quantity: 40,
      expiry_date: '2026-12-19',
      days_remaining: 10,
      expiry_category: 'Critical',
      expected_consumed_before_expiry: 15,
      quantity_at_risk: 25,
      recommended_action: 'URGENT_REDISTRIBUTE',
      action_rationale: '25 of 40 units will expire within 10 days.',
      storage_requirements: 'Room Temperature (15-25C)',
    },
    {
      batch_id: 2,
      batch_number: 'B-EXP-01',
      facility_id: 2,
      facility_name: 'Facility B',
      medicine_id: 2,
      medicine_name: 'Medicine Y',
      quantity: 9,
      expiry_date: '2026-12-01',
      days_remaining: -8,
      expiry_category: 'Expired',
      expected_consumed_before_expiry: 0,
      quantity_at_risk: 9,
      recommended_action: 'DISPOSE_EXPIRED',
      action_rationale: 'Batch expired 8 day(s) ago. Quarantine and dispose of 9 unit(s).',
      storage_requirements: 'Cold Chain (2-8C)',
    },
  ],
};

describe('Accessibility contracts', () => {
  it('DashboardPage renders all four charts with role=img and sr-only twins', async () => {
    vi.spyOn(api, 'get').mockImplementation(async (url: string) => {
      if (url.includes('/api/dashboard/summary')) {
        return {
          data: {
            total_facilities: 12,
            total_medicines: 32,
            total_inventory_units: 39945,
            critical_stockout_risks: 15,
            approaching_expiry_batches: 10,
            facilities_with_surplus: 6,
            pending_redistribution_proposals: 8,
            pending_procurement_recommendations: 3,
            estimated_shortages_preventable: 8,
            expiry_breakdown: { Expired: 2, Critical: 1 },
          },
        };
      }
      if (url.includes('/api/dashboard/risk-distribution')) {
        return { data: [{ risk_level: 'Critical', count: 15 }, { risk_level: 'Low', count: 40 }] };
      }
      if (url.includes('/api/dashboard/consumption-trends')) {
        return { data: [{ date: '2026-12-01', quantity_consumed: 120 }] };
      }
      if (url.includes('/api/dashboard/facility-comparison')) {
        return { data: [{ facility_code: 'FAC-A', total_units: 1200 }] };
      }
      if (url.includes('/api/dashboard/activity')) {
        return { data: { recent_alerts: [], recent_audit_logs: [] } };
      }
      return { data: [] };
    });

    render(
      <MemoryRouter>
        <DashboardPage />
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByRole('img', { name: /consumption trend/i })).toBeInTheDocument();
    });
    expect(screen.getByRole('img', { name: /stockout risk distribution/i })).toBeInTheDocument();
    expect(screen.getByRole('img', { name: /facility-wise inventory comparison/i })).toBeInTheDocument();
    expect(screen.getByRole('img', { name: /batch expiry monitoring/i })).toBeInTheDocument();
    expect(screen.getAllByRole('table').length).toBeGreaterThanOrEqual(4);
  });

  it('ExpiryPage renders Recommended Action badges, rationale and scope=col headers', async () => {
    vi.spyOn(api, 'get').mockImplementation(async (url: string) => {
      if (url.includes('/api/expiry/overview')) return { data: OVERVIEW };
      if (url.includes('/api/inventory')) {
        return {
          data: [
            { id: 1, facility_name: 'Facility A', medicine_name: 'Medicine X' },
          ],
        };
      }
      return { data: [] };
    });

    render(
      <MemoryRouter>
        <ExpiryPage />
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByText('B-CRIT-01')).toBeInTheDocument();
    });

    expect(screen.getByRole('columnheader', { name: /recommended action/i })).toHaveAttribute(
      'scope',
      'col'
    );
    expect(screen.getByText('Urgent redistribute')).toBeInTheDocument();
    expect(screen.getByText('Dispose expired')).toBeInTheDocument();
    expect(screen.getByText(/25 of 40 units will expire/)).toBeInTheDocument();
    expect(
      screen.getByRole('columnheader', { name: /recommended action/i })
    ).toHaveAttribute('scope', 'col');
  });

  it('AssistantPage renders the grounded Decision Evidence panel', async () => {
    vi.spyOn(api, 'post').mockResolvedValueOnce({
      data: {
        answer: 'Medicine X at Facility A is Critical.',
        provider: 'Deterministic Supply-Chain Engine',
        disclaimer: 'Decision-support only.',
        supporting_data: {
          critical_shortages: [
            {
              facility_name: 'Facility A',
              medicine_name: 'Medicine X',
              risk_level: 'Critical',
              days_of_stock: 1.2,
              contributing_factors: 'Usable stock (5) is at or below safety stock (10)',
              recommended_action: 'Trigger emergency redistribution from the nearest surplus facility.',
            },
          ],
          affected_facilities: ['Facility A', 'Facility B'],
          expiring_batches: [
            {
              medicine_name: 'Medicine Y',
              facility_name: 'Facility B',
              days_remaining: 10,
              quantity_at_risk: 25,
              recommended_action: 'URGENT_REDISTRIBUTE',
            },
          ],
        },
      },
    });

    render(
      <MemoryRouter>
        <AssistantPage />
      </MemoryRouter>
    );

    fireEvent.click(screen.getByText(/Which medicines may run out/i));

    await waitFor(() => {
      expect(screen.getByText('Decision Evidence (Why • Affected Facilities • Recommended Action)')).toBeInTheDocument();
    });
    expect(screen.getByText(/Usable stock \(5\) is at or below safety stock/)).toBeInTheDocument();
    expect(screen.getByText(/Emergency|Trigger emergency redistribution/i)).toBeInTheDocument();
    expect(screen.getByText(/Facility A, Facility B/)).toBeInTheDocument();
  });
});
