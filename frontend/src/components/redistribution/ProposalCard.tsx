import React from 'react';
import { ArrowRight, CheckCircle, Truck } from 'lucide-react';
import { Badge, Button, Card, riskVariant } from '../UI';

export interface Proposal {
  id: number | null;
  source_facility_id: number;
  source_facility_name: string;
  destination_facility_id: number;
  destination_facility_name: string;
  medicine_id: number;
  medicine_name: string;
  batch_id: number;
  batch_number: string;
  batch_expiry_date: string;
  recommended_quantity: number;
  distance_km: number;
  estimated_transport_days: number;
  donor_stock_before: number;
  donor_stock_after: number;
  donor_safety_stock: number;
  receiver_stock_before: number;
  receiver_stock_after: number;
  expiry_validation: string;
  expected_benefit: string;
  validation_status: string;
  reason: string;
  priority: string;
  status: string;
}

interface ProposalCardProps {
  proposal: Proposal;
  onCreateTransfer: (proposal: Proposal) => void;
}

/** One validated redistribution proposal with donor/receiver stock impact. */
export const ProposalCard: React.FC<ProposalCardProps> = ({ proposal: p, onCreateTransfer }) => (
  <Card className="p-5">
    <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4">
      <div className="space-y-2 flex-1">
        <div className="flex flex-wrap items-center gap-2">
          <Badge variant={riskVariant(p.priority)}>{p.priority.toUpperCase()}</Badge>
          <span className="font-bold text-[#F8F8FA]">{p.medicine_name}</span>
          <span className="text-xs text-[#B4B4BE]">
            Batch: <code className="bg-[#242429] px-1.5 py-0.5 rounded tabular-nums">{p.batch_number}</code> (Exp: {p.batch_expiry_date})
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-sm font-medium text-[#C7B8EA]">
          <span>{p.source_facility_name}</span>
          <span aria-hidden="true" className="flex h-6 w-6 items-center justify-center rounded-full border border-white/10 bg-[#1B1B1F] shadow-sm">
            <ArrowRight className="w-3.5 h-3.5 text-[#E4E4EA]" />
          </span>
          <span>{p.destination_facility_name}</span>
          <Badge variant="navy">{p.recommended_quantity} units</Badge>
          <span className="text-xs text-[#B4B4BE]">
            ({p.distance_km} km · ~{p.estimated_transport_days} days transit)
          </span>
        </div>

        <p className="text-xs text-[#B4B4BE]">{p.reason}</p>

        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 pt-2 text-xs">
          <div className="p-2.5 rounded-xl bg-[#1B1B1F] border border-white/10">
            <span className="text-[#B4B4BE] block">Donor Stock Impact</span>
            <span className="font-semibold text-[#F8F8FA]">
              {p.donor_stock_before} → {p.donor_stock_after} units
            </span>
            <span className="text-[11px] text-[#C8E2B1] block">
              Safe (&ge; {p.donor_safety_stock} safety stock)
            </span>
          </div>
          <div className="p-2.5 rounded-xl bg-[#1B1B1F] border border-white/10">
            <span className="text-[#B4B4BE] block">Receiver Stock Impact</span>
            <span className="font-semibold text-[#F8F8FA]">
              {p.receiver_stock_before} → {p.receiver_stock_after} units
            </span>
            <span className="text-[11px] text-[#C8E2B1] block">{p.expected_benefit}</span>
          </div>
          <div className="p-2.5 rounded-xl bg-[#1B1B1F] border border-white/10">
            <span className="text-[#B4B4BE] block">Expiry &amp; Validation</span>
            <span className="font-semibold text-[#C8E2B1] flex items-center gap-1">
              <CheckCircle className="w-3.5 h-3.5" />
              {p.validation_status}
            </span>
            <span className="text-[11px] text-[#B4B4BE] block">{p.expiry_validation}</span>
          </div>
        </div>
      </div>

      <div className="shrink-0">
        <Button onClick={() => onCreateTransfer(p)}>
          <Truck className="w-4 h-4" />
          Create Transfer Proposal
        </Button>
      </div>
    </div>
  </Card>
);
