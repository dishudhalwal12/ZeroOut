import React from 'react';
import { useNavigate } from 'react-router-dom';
import { Badge, Button, Card, riskVariant } from '../UI';
import type { RecentAlert, RecentAuditLog } from './DashboardCharts';

/** Recent unresolved alerts feed for the dashboard. */
export const RecentAlertsCard: React.FC<{ alerts: RecentAlert[] }> = ({ alerts }) => {
  const navigate = useNavigate();
  return (
            <Card className="p-5 lg:col-span-6">
              <div className="flex items-center justify-between mb-3">
                <h2 className="text-sm font-semibold text-[#F8F8FA]">Recent Supply Alerts</h2>
                <Button size="sm" variant="outline" onClick={() => navigate('/alerts')}>
                  View All
                </Button>
              </div>
              <div className="space-y-2.5">
                {alerts.slice(0, 5).map((a) => (
                  <div
                    key={a.id}
                    className="p-3 rounded-xl border border-white/10 bg-[#23232A] flex items-start justify-between gap-3"
                  >
                    <div>
                      <p className="text-xs font-semibold text-[#F8F8FA]">{a.title}</p>
                      <p className="text-xs text-[#B4B4BE] mt-0.5">{a.message}</p>
                    </div>
                    <Badge variant={riskVariant(a.severity)}>{a.severity}</Badge>
                  </div>
                ))}
              </div>
            </Card>
  );
};

/** Recent audit-log activity feed for the dashboard. */
export const RecentAuditCard: React.FC<{ auditLogs: RecentAuditLog[] }> = ({ auditLogs }) => (
            <Card className="p-5 lg:col-span-5">
              <h2 className="text-sm font-semibold text-[#F8F8FA] mb-3">Recent Audit Activity</h2>
              <div className="space-y-2">
                {auditLogs.slice(0, 6).map((log) => (
                  <div
                    key={log.id}
                    className="py-2 border-b border-white/10 last:border-0 flex items-start justify-between gap-2"
                  >
                    <div className="min-w-0">
                      <span className="inline-block rounded border border-white/10 bg-[#242429] px-1.5 py-0.5 font-mono text-[10px] font-semibold text-[#E4E4EA]">
                        {log.action}
                      </span>
                      <p className="mt-1 truncate text-xs text-[#B4B4BE]" title={log.description}>{log.description}</p>
                    </div>
                    <span className="text-[10px] text-[#B4B4BE] shrink-0">
                      {new Date(log.timestamp).toLocaleTimeString()}
                    </span>
                  </div>
                ))}
              </div>
            </Card>
);
