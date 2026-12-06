import { test, expect } from '@playwright/test';

async function sendMessage(page, { email, subject, body }) {
  await page.getByRole('button', { name: 'New message' }).click();
  const dlg = page.locator('#compose');
  await dlg.locator('input[name=email]').fill(email);
  await dlg.locator('input[name=subject]').fill(subject);
  await dlg.locator('textarea[name=body]').fill(body);
  await dlg.getByRole('button', { name: 'Send to agent' }).click();
}

test('where is my order gets an answer with the tracking status', async ({ page }) => {
  await page.goto('/');
  await sendMessage(page, { email: 'maya.chen@example.com', subject: 'Where is my order?', body: 'Hi, where is my order ORD-1001?' });
  await expect(page.getByTestId('status')).toHaveText('replied');
  const reply = page.locator('.msg.agent');
  await expect(reply).toContainText('on its way');
  await expect(reply).toContainText('HP4829103746');
  await expect(reply).toContainText('Columbus');
  await expect(page.getByTestId('trace')).toContainText('check_shipping_status');
});

test('a return request waits for approval and is approved', async ({ page }) => {
  await page.goto('/');
  await sendMessage(page, {
    email: 'maya.chen@example.com', subject: 'Return the pour-over set',
    body: 'Hello, I would like to return the Ceramic Pour-Over Set from ORD-1002, because it is not the size I expected.',
  });
  await expect(page.getByTestId('status')).toHaveText('needs approval');
  await expect(page.locator('.msg.agent')).toHaveCount(0); // nothing sent to the customer yet
  await expect(page.locator('.approval')).toContainText('Pending approval: Return request');
  await page.getByRole('button', { name: 'Approve' }).click();
  await expect(page.getByTestId('status')).toHaveText('resolved');
  await expect(page.locator('.msg.agent')).toContainText('RMA-');
  await expect(page.locator('.approval.done')).toContainText('approved');
});
