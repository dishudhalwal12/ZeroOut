import React from 'react';
import { Trash2 } from 'lucide-react';
import { Badge, Button, Card, riskVariant } from '../UI';

export interface AtRiskBatch {
  batch_id: number;
  batch_number: string;
  facility_id: number;
  facility_name: string;
  medicine_id: number;
  medicine_name: string;
  quantity: number;
  expiry_date: string;
  days_remaining: number;
  expiry_category: string;
  expected_consumed_before_expiry: number;
  quantity_at_risk: number;
  recommended_action: string;
  action_rationale: string;
  demand_source?: string;
  storage_requirements: string;
}

const ACTION_LABELS: Record<string, string> = {
  DISPOSE_EXPIRED: 'Dispose expired',
  URGENT_REDISTRIBUTE: 'Urgent redistribute',
  PRIORITIZE_FEFO_DISPENSE: 'Prioritize FEFO',
  REDUCE_REORDER_AND_MONITOR: 'Reduce reorder',
  SAFE_HOLD: 'Safe hold',
};

function actionVariant(action: string): 'critical' | 'high' | 'medium' | 'low' | 'neutral' {
  if (action === 'DISPOSE_EXPIRED') return 'critical';
  if (action === 'URGENT_REDISTRIBUTE') return 'high';
  if (action === 'PRIORITIZE_FEFO_DISPENSE') return 'medium';
  if (action === 'REDUCE_REORDER_AND_MONITOR') return 'low';
  return 'neutral';
}

interface ExpiryBatchTableProps {
  items: AtRiskBatch[];
  onDeleteRequest: (batch: AtRiskBatch) => void;
}

/** At-risk FEFO batch table with recommended actions and disposal affordance. */
export const ExpiryBatchTable: React.FC<ExpiryBatchTableProps> = ({ items, onDeleteRequest }) => (
  <Card className="overflow-hidden">
    <div className="overflow-x-auto">
      <table className="w-full text-left border-collapse">
        <caption className="sr-only">At-risk batches with FEFO consumption projection and recommended actions</caption>
        <thead className="bg-[#23232A] border-b border-white/10 text-xs font-semibold text-[#B4B4BE] uppercase">
          <tr>
            <th scope="col" className="py-3 px-4">Batch &amp; Storage</th>
            <th scope="col" className="py-3 px-4">Facility &amp; Medicine</th>
            <th scope="col" className="py-3 px-4">Qty</th>
            <th scope="col" className="py-3 px-4">Expiry &amp; Days Left</th>
            <th scope="col" className="py-3 px-4">FEFO Consumed / At Risk</th>
            <th scope="col" className="py-3 px-4">Category</th>
            <th scope="col" className="py-3 px-4">Recommended Action</th>
            <th scope="col" className="py-3 px-4 text-right">Batch</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-white/10 text-sm">
          {items.map((b) => (
            <tr key={b.batch_id} className="hover:bg-[#23232A]">
              <td className="py-3 px-4">
                <code className="text-xs font-semibold text-[#C7B8EA] bg-[#242429] px-1.5 py-0.5 rounded">
                  {b.batch_number}
                </code>
                <p className="text-[11px] text-[#B4B4BE] mt-1">{b.storage_requirements}</p>
              </td>
              <td className="py-3 px-4">
                <p className="font-semibold text-[#F8F8FA]">{b.medicine_name}</p>
                <p className="text-xs text-[#B4B4BE]">{b.facility_name}</p>
              </td>
              <td className="py-3 px-4 font-semibold">{b.quantity}</td>
              <td className="py-3 px-4 text-xs">
                <p className="font-medium">{b.expiry_date}</p>
                <p className={b.days_remaining <= 0 ? 'text-[#FF8A80] font-semibold' : 'text-[#B4B4BE]'}>
                  {b.days_remaining <= 0 ? `Expired ${Math.abs(b.days_remaining)}d ago` : `${b.days_remaining} days left`}
                </p>
              </td>
              <td className="py-3 px-4 text-xs">
                <span className="text-[#C8E2B1]">{b.expected_consumed_before_expiry} consumed</span>
                {' / '}
                <span className="text-[#FF8A80] font-semibold">{b.quantity_at_risk} at risk</span>
              </td>
              <td className="py-3 px-4">
                <Badge variant={riskVariant(b.expiry_category)}>{b.expiry_category}</Badge>
              </td>
              <td className="py-3 px-4 max-w-xs">
                {b.recommended_action === 'DISPOSE_EXPIRED' ? (
                  <span className="inline-flex items-center capitalize px-2.5 py-0.5 rounded-full text-xs font-medium border bg-[#F04438]/15 text-[#FF8A80] border-[#F04438]/30">
                    {ACTION_LABELS[b.recommended_action] || b.recommended_action}
                  </span>
                ) : (
                  <Badge variant={actionVariant(b.recommended_action)}>
                    {ACTION_LABELS[b.recommended_action] || b.recommended_action}
                  </Badge>
                )}
                <p className="mt-1 text-[11px] leading-snug text-[#B4B4BE]">{b.action_rationale}</p>
                {b.demand_source === 'no_history' && (
                  <p className="mt-1 text-[11px] text-[#F2E5C2]">Demand estimate: no consumption history</p>
                )}
                {b.demand_source === 'consumption_history' && (
                  <p className="mt-1 text-[11px] text-[#B4B4BE]">Demand estimate: consumption history mean</p>
                )}
              </td>
              <td className="py-3 px-4 text-right">
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => onDeleteRequest(b)}
                  title="Dispose / remove batch"
                  aria-label={`Dispose / remove batch ${b.batch_number}`}
                  className="focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#C7B8EA] focus-visible:ring-offset-2 ring-offset-[#0B0B0D]"
                >
                  <Trash2 className="w-3.5 h-3.5 text-[#FF8A80]" />
                </Button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  </Card>
);
