import { test, expect, type Page } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';

/**
 * End-to-end operator workflow against the demo-seeded network:
 * login -> predictions -> redistribution proposal -> transfer
 * approve/dispatch/receive (+ stock increase asserted via API)
 * -> procurement approve (linked PO asserted) -> PO receive (+ stock
 * increase asserted) -> inventory reconciliation.
 * A second test runs a real-browser axe audit (color-contrast enabled).
 */

interface InventoryRow {
  facility_id: number;
  facility_name: string;
  medicine_code: string;
  medicine_id: number;
  medicine_name: string;
  total_quantity: number;
}

interface TransferRow {
  id: number;
  destination_facility_name: string;
  medicine_name: string;
  quantity: number;
}

interface PurchaseOrderRow {
  facility_id: number;
  id: number;
  medicine_id: number;
  quantity: number;
  recommendation_id: number | null;
  status: string;
}

interface NamedIdRow {
  id: number;
}

async function confirmAction(page: Page, label: RegExp) {
  await page.getByRole('button', { name: label }).first().click();
  await page.getByRole('dialog').getByRole('button', { name: /^confirm$/i }).click();
}

async function apiJson<T>(page: Page, path: string): Promise<T> {
  const res = await page.request.get(path);
  expect(res.status(), `${path} -> ${res.status()}`).toBe(200);
  return (await res.json()) as T;
}

async function inventoryTotalByName(page: Page, facilityFragment: string, medicineName: string): Promise<number> {
  const rows = await apiJson<InventoryRow[]>(page, '/api/inventory?limit=1000');
  const row = rows.find(
    (r) => r.facility_name.includes(facilityFragment) && r.medicine_name === medicineName,
  );
  expect(row, `inventory row ${facilityFragment}/${medicineName}`).toBeTruthy();
  return row?.total_quantity ?? 0;
}

async function inventoryTotal(page: Page, facilityFragment: string, medicineCode: string): Promise<number> {
  const rows = await apiJson<InventoryRow[]>(page, '/api/inventory?limit=1000');
  const row = rows.find(
    (r) => r.facility_name.includes(facilityFragment) && r.medicine_code === medicineCode,
  );
  expect(row, `inventory row ${facilityFragment}/${medicineCode}`).toBeTruthy();
  return row?.total_quantity ?? 0;
}


async function inventoryTotalOrZero(page: Page, facilityFragment: string, medicineCode: string): Promise<number> {
  const rows = await apiJson<InventoryRow[]>(page, '/api/inventory?limit=1000');
  const row = rows.find(
    (r) => r.facility_name.includes(facilityFragment) && r.medicine_code === medicineCode,
  );
  return row ? row.total_quantity : 0;
}


async function inventoryTotalByIds(page: Page, facilityId: number, medicineId: number): Promise<number> {
  const rows = await apiJson<InventoryRow[]>(page, '/api/inventory?limit=1000');
  const row = rows.find((r) => r.facility_id === facilityId && r.medicine_id === medicineId);
  return row ? row.total_quantity : 0;
}

async function signInDemo(page: Page, roleName: RegExp) {
  await page.goto('/login');
  await page.getByRole('button', { name: roleName }).click();
}

test('full supply-chain operator workflow', async ({ page }) => {
  // 1. Login via the server-gated demo sandbox (Network Administrator).
  await signInDemo(page, /network admin/i);
  await expect(page.getByText('Central Command Dashboard')).toBeVisible({ timeout: 60_000 });

  // 2. Run stockout predictions (async job, polled by the UI).
  await page.goto('/predictions');
  await page.getByRole('button', { name: /run stockout analysis/i }).click();
  await expect(page.getByText(/forecasting completed/i)).toBeVisible({ timeout: 240_000 });
  await expect(page.getByText('Medicine X').first()).toBeVisible();

  // 3. Redistribution optimization -> create a transfer proposal.
  await page.goto('/redistribution');
  await page.getByRole('button', { name: /run redistribution optimization/i }).click();
  await expect(page.getByText(/validated redistribution proposals/i)).toBeVisible({
    timeout: 240_000,
  });
  await page.getByRole('button', { name: /create transfer proposal/i }).first().click();
  await expect(page.getByText(/Transfer proposal created/i)).toBeVisible({ timeout: 60_000 });

  // 4. Transfer lifecycle: approve -> dispatch -> confirm receipt, with the
  // destination stock increase verified against the created transfer qty.
  const createdTransfers = await apiJson<TransferRow[]>(page, '/api/transfers?status=proposed&limit=1000');
  const createdTransfer = [...createdTransfers].sort((a, b) => b.id - a.id)[0];
  expect(createdTransfer, 'created transfer proposal exists').toBeTruthy();
  const destBefore = await inventoryTotalByName(
    page,
    createdTransfer.destination_facility_name,
    createdTransfer.medicine_name,
  );
  await page.goto('/transfers');
  await expect(page.getByRole('heading', { name: 'Transfer Management' })).toBeVisible();
  await confirmAction(page, /^approve$/i);
  await expect(page.getByText(/status updated to 'approved'/i)).toBeVisible({ timeout: 60_000 });
  await confirmAction(page, /^dispatch$/i);
  await expect(page.getByText(/status updated to 'in_transit'/i)).toBeVisible({ timeout: 60_000 });
  await confirmAction(page, /confirm receipt/i);
  await expect(page.getByText(/status updated to 'completed'/i)).toBeVisible({ timeout: 60_000 });

  const completed = await apiJson<TransferRow[]>(page, '/api/transfers?status=completed&limit=1000');
  const latestCompleted = [...completed].sort((a, b) => b.id - a.id)[0];
  expect(latestCompleted, 'a completed transfer exists').toBeTruthy();
  const destAfter = await inventoryTotalByName(
    page,
    createdTransfer.destination_facility_name,
    createdTransfer.medicine_name,
  );
  expect(destAfter - destBefore).toBe(latestCompleted.quantity);

  // 5. Procurement: analyze, approve (creates the linked PO), then receive
  // that PO from the UI and verify inventory increased by its quantity.
  await page.goto('/procurement');
  await page.getByRole('button', { name: /analyze procurement/i }).click();
  await expect(page.getByText(/procurement recommendations for .* planning horizon/i)).toBeVisible({
    timeout: 240_000,
  });
  await page.getByRole('button', { name: /^approve$/i }).first().click();
  const approvedText = page.getByText(/procurement recommendation #\d+ approved/i);
  await expect(approvedText).toBeVisible({ timeout: 60_000 });
  const recId = Number(/recommendation #(\d+)/i.exec((await approvedText.textContent()) ?? '')?.[1]);

  const pos = await apiJson<PurchaseOrderRow[]>(page, '/api/purchase-orders?limit=1000');
  const linkedPo = pos.find((po) => po.recommendation_id === recId);
  expect(linkedPo, 'approve created a linked purchase order').toBeTruthy();
  if (!linkedPo) throw new Error('approve created a linked purchase order');
  expect(linkedPo.status).toBe('confirmed');

  const poFac = (await apiJson<NamedIdRow[]>(page, '/api/facilities?limit=1000')).find(
    (f) => f.id === linkedPo.facility_id,
  );
  const poMed = (await apiJson<NamedIdRow[]>(page, '/api/medicines?limit=1000')).find(
    (m) => m.id === linkedPo.medicine_id,
  );
  const poBefore = await inventoryTotalByIds(page, linkedPo.facility_id, linkedPo.medicine_id);
  await page
    .locator('tr', { hasText: `PO-${linkedPo.id}` })
    .getByRole('button', { name: /mark received/i })
    .click();
  await expect(page.getByText(/received and added to facility inventory/i)).toBeVisible({
    timeout: 60_000,
  });
  const poAfter = await inventoryTotalByIds(page, linkedPo.facility_id, linkedPo.medicine_id);
  expect(poAfter - poBefore).toBe(linkedPo.quantity);

  // 6. Stock reconciliation: network inventory reflects the operated stock.
  await page.goto('/inventory');
  await expect(page.getByRole('heading', { name: 'Network Inventory' })).toBeVisible({ timeout: 60_000 });
  await expect(page.getByText('Medicine X').first()).toBeVisible();
});

test('axe audit in real Chromium (color-contrast enabled)', async ({ page }) => {
  // CSP regression guard: the tightened style-src policy must never reject
  // legitimate inline style attributes (Recharts/dynamic bars).
  const cspErrors: string[] = [];
  page.on('console', (msg) => {
    const text = msg.text();
    if (text.includes('Content Security Policy') || text.includes('Refused to')) cspErrors.push(text);
  });
  const seriousFor = async (label: string) => {
    const results = await new AxeBuilder({ page }).analyze();
    const serious = results.violations.filter(
      (v) => v.impact === 'serious' || v.impact === 'critical',
    );
    expect(
      serious.map((v) => `${v.id}: ${v.help}`),
      `no serious/critical axe violations on ${label} (incl. color-contrast)`,
    ).toEqual([]);
  };

  // Unauthenticated login route first.
  await page.goto('/login');
  await expect(page.getByRole('heading', { name: 'ZeroOut' })).toBeVisible({ timeout: 60_000 });
  await seriousFor('/login');

  await signInDemo(page, /network admin/i);
  await expect(page.getByText('Central Command Dashboard')).toBeVisible({ timeout: 60_000 });
  await seriousFor('/');

  for (const route of ['/predictions', '/expiry', '/redistribution', '/assistant']) {
    await page.goto(route);
    await page.waitForTimeout(1500);
    await seriousFor(route);
  }
  expect(cspErrors, `no CSP violations: ${cspErrors.join(' | ')}`).toEqual([]);
});

test('forced password-change gate blocks then unlocks the app', async ({ page }) => {
  // System Admin (demo sandbox) provisions a gated user via the real API.
  await signInDemo(page, /system admin/i);
  await expect(page.getByText('Central Command Dashboard')).toBeVisible({ timeout: 60_000 });

  // Unique email per run: the dev-server SQLite DB persists across local
  // reruns (reuseExistingServer), and re-registering the same email is 400.
  const gateEmail = `gate.e2e.${Date.now()}@zeroout.ai`;
  const created = await page.request.post('/api/auth/register', {
    data: {
      full_name: 'Gate E2E User',
      email: gateEmail,
      password: 'GateE2EInitial!26',
      role: 'Facility Manager',
      facility_id: 1,
    },
  });
  expect(created.status(), 'register gated user').toBe(201);
  const createdBody = await created.json();
  expect(createdBody.must_change_password).toBe(true);

  // Sign out through the UI, then sign in with the initial password.
  await page.getByRole('button', { name: /sign out/i }).click();
  await expect(page.getByRole('button', { name: /^sign in$/i })).toBeVisible({ timeout: 60_000 });
  await page.getByLabel(/email address/i).fill(gateEmail);
  await page.getByLabel(/^password$/i).fill('GateE2EInitial!26');
  await page.getByRole('button', { name: /^sign in$/i }).click();

  // The gate intercepts: no dashboard, and the API itself returns 403.
  await expect(page.getByText('Change your password')).toBeVisible({ timeout: 60_000 });
  const blocked = await page.request.get('/api/dashboard/summary');
  expect(blocked.status()).toBe(403);

  await page.getByLabel(/current password/i).fill('GateE2EInitial!26');
  await page.getByLabel(/^new password$/i).fill('GateE2EChanged!26');
  await page.getByLabel(/confirm new password/i).fill('GateE2EChanged!26');
  await page.getByRole('button', { name: /update password/i }).click();

  await expect(page.getByText('Central Command Dashboard')).toBeVisible({ timeout: 60_000 });
  const unlocked = await page.request.get('/api/dashboard/summary');
  expect(unlocked.status()).toBe(200);
});

test('expiry FEFO view and copilot grounded evidence', async ({ page }) => {
  await signInDemo(page, /network admin/i);
  await expect(page.getByText('Central Command Dashboard')).toBeVisible({ timeout: 60_000 });

  await page.goto('/expiry');
  await expect(page.getByText(/Batch & Expiry Intelligence \(FEFO\)/)).toBeVisible({ timeout: 60_000 });
  await expect(page.getByText(/FEFO Consumed \/ At Risk/)).toBeVisible();

  await page.goto('/assistant');
  await page.getByText('Which medicines may run out in the next seven days?').click();
  await expect(page.getByText(/Decision Evidence|Medicine X|Critical/i).first()).toBeVisible({
    timeout: 60_000,
  });
});
