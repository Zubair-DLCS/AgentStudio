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

test('research workspace displays streamed evidence and review', async ({page}) => {
 await page.route('**/api/research/autonomous', route => route.fulfill({status:200,contentType:'application/x-ndjson',body:[
 {stage:'search',message:'Searching fixture',query:'RF jamming'},
 {stage:'review',message:'Audit completed',review:{claims:[{claim:'Fixture claim',citations:['E1']}],rejected:[],sources:{E1:{name:'Fixture paper',page:2,passage:'Fixture evidence',sha256:'a'.repeat(64)}},notice:'Test fixture'}},
 {stage:'complete',message:'Research execution finished'}
 ].map(e=>JSON.stringify(e)).join('\n')+'\n'}));
 await page.goto('http://127.0.0.1:8000');
 await page.getByRole('button',{name:'Literature Review Expert'}).click();
 await page.getByLabel('Research objective').fill('RF jamming');
 const review = page.getByRole('button',{name:'Run autonomous review'});
 const consent = page.getByRole('checkbox',{name:/I authorize sending search queries/});
 await expect(consent).not.toBeChecked();
 await expect(review).toBeDisabled();
 await consent.check();
 await expect(review).toBeEnabled();
 await consent.uncheck();
 await expect(review).toBeDisabled();
 await consent.check();
 await expect(review).toBeEnabled();
 await review.click();
 await expect(page.getByText('Fixture claim',{exact:true})).toBeVisible();
 await expect(page.getByRole('heading',{name:'Research integrity dashboard'})).toBeVisible();
 await page.getByText('E1 · Fixture paper · page 2',{exact:true}).click();
 await expect(page.getByText('Fixture evidence',{exact:true})).toBeVisible();
});
