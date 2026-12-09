import { test, expect, type Page } from '@playwright/test';

/**
 * End-to-end operator workflow against the demo-seeded network:
 * login -> predictions -> redistribution proposal -> transfer
 * approve/dispatch/receive -> procurement approve -> stock reconciliation.
 */

async function confirmAction(page: Page, label: RegExp) {
  await page.getByRole('button', { name: label }).first().click();
  await page.getByRole('dialog').getByRole('button', { name: /^confirm$/i }).click();
}

test('full supply-chain operator workflow', async ({ page }) => {
  // 1. Login via the demo quick-fill (Network Administrator).
  await page.goto('/login');
  await page.getByRole('button', { name: /network admin/i }).click();
  await page.getByRole('button', { name: /^sign in$/i }).click();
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

  // 4. Transfer lifecycle: approve -> dispatch -> confirm receipt.
  await page.goto('/transfers');
  await expect(page.getByRole('heading', { name: 'Transfer Management' })).toBeVisible();
  await confirmAction(page, /^approve$/i);
  await expect(page.getByText(/status updated to 'approved'/i)).toBeVisible({ timeout: 60_000 });
  await confirmAction(page, /^dispatch$/i);
  await expect(page.getByText(/status updated to 'in_transit'/i)).toBeVisible({ timeout: 60_000 });
  await confirmAction(page, /confirm receipt/i);
  await expect(page.getByText(/status updated to 'completed'/i)).toBeVisible({ timeout: 60_000 });

  // 5. Procurement: analyze and approve the first recommendation.
  await page.goto('/procurement');
  await page.getByRole('button', { name: /analyze procurement/i }).click();
  await expect(page.getByText(/procurement recommendations for .* planning horizon/i)).toBeVisible({
    timeout: 240_000,
  });
  await page.getByRole('button', { name: /^approve$/i }).first().click();
  await expect(page.getByText(/procurement recommendation #\d+ approved/i)).toBeVisible({
    timeout: 60_000,
  });

  // 6. Stock reconciliation: network inventory reflects the operated stock.
  await page.goto('/inventory');
  await expect(page.getByText('Network Inventory')).toBeVisible({ timeout: 60_000 });
  await expect(page.getByText('Medicine X').first()).toBeVisible();
});
