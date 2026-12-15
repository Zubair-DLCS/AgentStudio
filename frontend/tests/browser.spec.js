import {test, expect} from '@playwright/test';

test('execute, save and reload a demo workflow', async ({page}) => {
  await page.goto('http://127.0.0.1:8000');
  await expect(page.getByRole('heading', {name:'AgentStudio'})).toBeVisible();
  await page.getByPlaceholder('Enter a task').fill('Browser smoke test');
  await page.getByRole('button', {name:'Run workflow'}).click();
  await expect(page.getByText('2 / 2 agents completed')).toBeVisible();
  await expect(page.getByText('[Demo: Reviewer] [Demo: Planner] Browser smoke test', {exact:true})).toBeVisible();
  await page.getByLabel('Workflow name').fill('browser-smoke');
  await page.getByRole('button', {name:'Save workflow'}).click();
  await expect(page.getByText('Workflow saved', {exact:true})).toBeVisible();
  await page.getByPlaceholder('Enter a task').fill('Changed');
  await page.getByRole('button', {name:'Load workflow'}).click();
  await expect(page.getByPlaceholder('Enter a task')).toHaveValue('Browser smoke test');
  await page.getByRole('button', {name:'+ Add agent',exact:true}).click();
  await expect(page.getByLabel('Agent name')).toHaveValue('New agent');
});
