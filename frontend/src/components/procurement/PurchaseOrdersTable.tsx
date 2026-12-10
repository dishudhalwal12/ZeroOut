import React from 'react';
import { Badge, Button, Card, riskVariant } from '../UI';

export interface PurchaseOrder {
  id: number;
  facility_name: string;
  supplier_name: string;
  medicine_name: string;
  quantity: number;
  order_date: string;
  expected_delivery_date: string;
  status: string;
}

interface PurchaseOrdersTableProps {
  pos: PurchaseOrder[];
  onReceivePO: (id: number) => void;
}

/** Active purchase orders table with receive actions. */
export const PurchaseOrdersTable: React.FC<PurchaseOrdersTableProps> = ({ pos, onReceivePO }) => (
  <Card className="overflow-hidden">
    <div className="px-5 py-3.5 border-b border-slate-200 bg-slate-50">
      <h2 className="text-sm font-semibold text-slate-800">
        Active &amp; Confirmed Purchase Orders ({pos.length})
      </h2>
    </div>
    <div className="overflow-x-auto">
      <table className="w-full text-left border-collapse">
        <caption className="sr-only">Purchase orders by facility and medicine</caption>
        <thead className="bg-slate-50 border-b border-slate-200 text-xs font-semibold text-slate-600 uppercase">
          <tr>
            <th scope="col" className="py-3 px-4">PO #</th>
            <th scope="col" className="py-3 px-4">Facility</th>
            <th scope="col" className="py-3 px-4">Medicine</th>
            <th scope="col" className="py-3 px-4">Supplier</th>
            <th scope="col" className="py-3 px-4">Qty</th>
            <th scope="col" className="py-3 px-4">Expected Delivery</th>
            <th scope="col" className="py-3 px-4">Status</th>
            <th scope="col" className="py-3 px-4 text-right">Action</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-100 text-sm">
          {pos.map((po) => (
            <tr key={po.id}>
              <td className="py-3 px-4 font-mono text-xs">PO-{po.id}</td>
              <td className="py-3 px-4 text-xs">{po.facility_name}</td>
              <td className="py-3 px-4 font-medium">{po.medicine_name}</td>
              <td className="py-3 px-4 text-xs text-slate-600">{po.supplier_name}</td>
              <td className="py-3 px-4 font-semibold">{po.quantity}</td>
              <td className="py-3 px-4 text-xs">{po.expected_delivery_date}</td>
              <td className="py-3 px-4">
                <Badge variant={riskVariant(po.status)}>{po.status}</Badge>
              </td>
              <td className="py-3 px-4 text-right">
                {po.status !== 'received' && (
                  <Button size="sm" variant="outline" onClick={() => onReceivePO(po.id)}>
                    Mark Received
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
