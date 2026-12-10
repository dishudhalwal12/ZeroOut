import React from 'react';
import { Check, ShoppingCart, XCircle } from 'lucide-react';
import { Badge, Button, Card, EmptyState, riskVariant } from '../UI';

export interface ProcRec {
  id: number;
  facility_id: number;
  facility_name: string;
  medicine_id: number;
  medicine_name: string;
  medicine_code: string;
  recommended_quantity: number;
  required_by_date: string | null;
  lead_time_days: number;
  urgency: string;
  estimated_cost: number | null;
  explanation: string;
  status: string;
  purchase_order_id?: number | null;
  supplier_id?: number | null;
}

interface ProcurementRecommendationsTableProps {
  recs: ProcRec[];
  onRecAction: (id: number, action: 'approve' | 'reject') => void;
  onCreatePO: (rec: ProcRec) => void;
}

/** Procurement recommendations table with approve/reject/create-PO actions. */
export const ProcurementRecommendationsTable: React.FC<ProcurementRecommendationsTableProps> = ({
  recs,
  onRecAction,
  onCreatePO,
}) => (
  <Card className="overflow-hidden">
    <div className="px-5 py-3.5 border-b border-slate-200 bg-slate-50 flex items-center gap-2">
      <ShoppingCart className="w-4 h-4 text-brand-700" />
      <h2 className="text-sm font-semibold text-slate-800">
        Procurement Recommendations ({recs.length})
      </h2>
    </div>
    {recs.length === 0 ? (
      <div className="p-6">
        <EmptyState
          title="No pending procurement recommendations"
          description="Click 'Analyze Procurement' to compute order quantities based on forecasted demand."
        />
      </div>
    ) : (
      <div className="overflow-x-auto">
        <table className="w-full text-left border-collapse">
          <caption className="sr-only">Procurement recommendations by medicine and facility</caption>
          <thead className="bg-slate-50 border-b border-slate-200 text-xs font-semibold text-slate-600 uppercase">
            <tr>
              <th scope="col" className="py-3 px-4">Medicine &amp; Facility</th>
              <th scope="col" className="py-3 px-4">Recommended Qty</th>
              <th scope="col" className="py-3 px-4">Est. Cost</th>
              <th scope="col" className="py-3 px-4">Required By / Lead Time</th>
              <th scope="col" className="py-3 px-4">Urgency</th>
              <th scope="col" className="py-3 px-4">Status</th>
              <th scope="col" className="py-3 px-4 text-right">Review</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 text-sm">
            {recs.map((r) => (
              <tr key={r.id} className="hover:bg-slate-50/70">
                <td className="py-3 px-4">
                  <p className="font-semibold text-slate-900">{r.medicine_name}</p>
                  <p className="text-xs text-slate-600">{r.facility_name}</p>
                  <p className="text-[11px] text-slate-600 mt-1 max-w-md">{r.explanation}</p>
                </td>
                <td className="py-3 px-4 font-bold text-brand-800">
                  {r.recommended_quantity}
                </td>
                <td className="py-3 px-4 font-mono text-xs">
                  {r.estimated_cost ? `₹${r.estimated_cost.toLocaleString()}` : 'N/A'}
                </td>
                <td className="py-3 px-4 text-xs">
                  <p className="font-medium">{r.required_by_date || 'Immediate'}</p>
                  <p className="text-slate-600">{r.lead_time_days}d avg lead time</p>
                </td>
                <td className="py-3 px-4">
                  <Badge variant={riskVariant(r.urgency)}>{r.urgency}</Badge>
                </td>
                <td className="py-3 px-4">
                  <Badge variant={riskVariant(r.status)}>{r.status}</Badge>
                </td>
                <td className="py-3 px-4 text-right space-x-2 whitespace-nowrap">
                  {r.status === 'pending' && (
                    <>
                      <Button
                        size="sm"
                        onClick={() => onRecAction(r.id, 'approve')}
                      >
                        <Check className="w-3.5 h-3.5" />
                        Approve
                      </Button>
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() => onRecAction(r.id, 'reject')}
                      >
                        <XCircle className="w-3.5 h-3.5" />
                        Reject
                      </Button>
                    </>
                  )}
                  {r.status === 'approved' && r.purchase_order_id != null && (
                    <Badge variant="low">{`PO #${r.purchase_order_id} linked`}</Badge>
                  )}
                  {r.status === 'approved' && r.purchase_order_id == null && (
                    <Button size="sm" onClick={() => onCreatePO(r)}>
                      Create PO
                    </Button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    )}
  </Card>
);
