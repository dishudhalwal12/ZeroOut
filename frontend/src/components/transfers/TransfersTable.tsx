import React from 'react';
import { Check, PackageCheck, Send, XCircle } from 'lucide-react';
import { Badge, Button, Card, riskVariant } from '../UI';

export interface Transfer {
  id: number;
  source_facility_name: string;
  destination_facility_name: string;
  medicine_name: string;
  batch_number: string;
  quantity: number;
  transportation_time_days: number;
  status: string;
  created_at: string;
}

export type TransferActionKind = 'approve' | 'reject' | 'dispatch' | 'receive';

export interface TransferActionRequest {
  id: number;
  action: TransferActionKind;
  label: string;
}

interface TransfersTableProps {
  transfers: Transfer[];
  canApprove: boolean;
  onActionRequest: (request: TransferActionRequest) => void;
}

/** Transfers table with role/status-gated lifecycle action buttons. */
export const TransfersTable: React.FC<TransfersTableProps> = ({ transfers, canApprove, onActionRequest }) => (
  <Card className="overflow-hidden">
    <div className="overflow-x-auto">
      <table className="w-full text-left border-collapse">
        <caption className="sr-only">Inter-facility transfers with lifecycle status and actions</caption>
        <thead className="bg-slate-50 border-b border-slate-200 text-xs font-semibold text-slate-600 uppercase">
          <tr>
            <th scope="col" className="py-3 px-4">ID</th>
            <th scope="col" className="py-3 px-4">Medicine &amp; Batch</th>
            <th scope="col" className="py-3 px-4">Route</th>
            <th scope="col" className="py-3 px-4">Quantity</th>
            <th scope="col" className="py-3 px-4">Transit</th>
            <th scope="col" className="py-3 px-4">Status</th>
            <th scope="col" className="py-3 px-4 text-right">Actions</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-100 text-sm">
          {transfers.map((t) => (
            <tr key={t.id} className="hover:bg-slate-50/70">
              <td className="py-3 px-4 font-mono text-xs">#{t.id}</td>
              <td className="py-3 px-4">
                <p className="font-semibold text-slate-900">{t.medicine_name}</p>
                <p className="text-xs text-slate-600">Batch: {t.batch_number}</p>
              </td>
              <td className="py-3 px-4 text-xs">
                <p className="text-slate-700">From: {t.source_facility_name}</p>
                <p className="text-brand-800 font-medium">To: {t.destination_facility_name}</p>
              </td>
              <td className="py-3 px-4 font-semibold">{t.quantity}</td>
              <td className="py-3 px-4 text-xs text-slate-600">
                {t.transportation_time_days}d
              </td>
              <td className="py-3 px-4">
                <Badge variant={riskVariant(t.status)}>{t.status}</Badge>
              </td>
              <td className="py-3 px-4 text-right space-x-2 whitespace-nowrap">
                {t.status === 'proposed' && canApprove && (
                  <>
                    <Button
                      size="sm"
                      onClick={() =>
                        onActionRequest({
                          id: t.id,
                          action: 'approve',
                          label: `Approve transfer #${t.id} (${t.quantity} units)?`,
                        })
                      }
                    >
                      <Check className="w-3.5 h-3.5" />
                      Approve
                    </Button>
                    <Button
                      size="sm"
                      variant="danger"
                      onClick={() =>
                        onActionRequest({
                          id: t.id,
                          action: 'reject',
                          label: `Reject transfer #${t.id}?`,
                        })
                      }
                    >
                      <XCircle className="w-3.5 h-3.5" />
                      Reject
                    </Button>
                  </>
                )}
                {t.status === 'approved' && (
                  <Button
                    size="sm"
                    onClick={() =>
                      onActionRequest({
                        id: t.id,
                        action: 'dispatch',
                        label: `Dispatch transfer #${t.id} and deduct source stock?`,
                      })
                    }
                  >
                    <Send className="w-3.5 h-3.5" />
                    Dispatch
                  </Button>
                )}
                {t.status === 'in_transit' && (
                  <Button
                    size="sm"
                    onClick={() =>
                      onActionRequest({
                        id: t.id,
                        action: 'receive',
                        label: `Confirm receipt of transfer #${t.id} at destination?`,
                      })
                    }
                  >
                    <PackageCheck className="w-3.5 h-3.5" />
                    Confirm Receipt
                  </Button>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  </Card>
);
