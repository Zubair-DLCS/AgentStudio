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

test('systematic review guides consent, displays partial search and exports report', async ({page}) => {
 const doi='10.48550/arxiv.1706.03762';
 const evidence={name:'Fixture paper',doi,locator:'PDF page 8',page:8,source_url:'https://arxiv.org/pdf/1706.03762',sha256:'a'.repeat(64),passage_sha256:'b'.repeat(64),passage:'Fixture exact evidence.',candidate_quarantine:[]};
 const protocol={protocol:'agentstudio-slr-protocol-v1',research_question:'Evaluate transformer evidence.',queries:[{query:'Transformer',rows:15}],seed_dois:[],year_range:[2015,2026],eligible_types:['journal-article','proceedings-article','posted-content','preprint'],include_title_any:[],exclude_title_any:[],max_retrieval:8,max_passages_per_paper:5,max_evidence_passages:24};
 const report={protocol,protocol_sha256:'c'.repeat(64),execution_complete:true,draft_status:'model_audited_draft',notice:'Preliminary fixture; not independently verified.',searches:[{params:{'query.bibliographic':'Transformer'},status:'completed',returned:15,reported_total:1000,truncated:true}],records:[{doi,metadata:{title:'Fixture paper',year:2017},status:'fulltext_review_required',reason:'independent_eligibility_and_quality_pending',retrieval:{format:'arXiv PDF',candidate_passages:1,source_url:evidence.source_url,source_sha256:evidence.sha256}}],prisma:{unique_records:1,records_excluded_by_declared_metadata_title_rules:0,reports_retrieved:1,independently_included_studies:0,by_terminal_state:{fulltext_review_required:1}},draft_review:{claims:[{claim:'Fixture numerical finding.',citations:['E1'],theme:'Findings'}],rejected:[{claim:'Fabrication fixture',reason:'unsupported'}],sources:{E1:evidence}}};
 const bundle={workspace:'agentstudio-review-workspace-v1',report,report_sha256:'d'.repeat(64),mode:'live_model',provider:'ollama',citation_audit:{execution_complete:true,claims:[{claim_index:0,recommended_citations:['E1'],status:'all_standalone_sufficient'}]}};
 await page.route('**/api/research/protocol/config',r=>r.fulfill({json:{provider:'ollama',live_draft_available:true}}));
 await page.route('**/api/research/protocol/run',r=>{
   const data=r.request().postDataJSON();expect(data.allow_external).toBe(true);expect(data.metadata_only).toBe(false);
   expect(data.protocol.research_question).toBe(protocol.research_question);expect(data.protocol.queries[0].query).toBe('Transformer');
   return r.fulfill({contentType:'application/x-ndjson',body:[{stage:'discovery',message:'Discovery fixture'},{stage:'result',bundle}].map(x=>JSON.stringify(x)).join('\n')+'\n'});});
 await page.route('**/api/research/protocol/export',r=>{expect(r.request().postDataJSON().bundle.report_sha256).toBe(bundle.report_sha256);return r.fulfill({contentType:'application/vnd.openxmlformats-officedocument.wordprocessingml.document',body:'download fixture'});});
 await page.goto('http://127.0.0.1:8000');
 await page.getByRole('button',{name:'Systematic review',exact:true}).click();
 await page.getByLabel('Research question').fill(protocol.research_question);
 await page.getByLabel('Database queries (one per line)').fill('Transformer');
 await expect(page.getByLabel('Review mode')).toHaveValue('live');
 const run=page.getByRole('button',{name:'Run systematic review'});
 await expect(run).toBeDisabled();
 await page.getByRole('checkbox',{name:/I authorize sending this protocol/}).check();
 await expect(run).toBeEnabled();await run.click();
 await expect(page.getByText('Fixture numerical finding.',{exact:true})).toBeVisible();
 await expect(page.getByText('Search capped; not exhaustive.',{exact:true})).toBeVisible();
 await expect(page.getByText('Independent full-text decisions: 0.',{exact:false})).toBeVisible();
 await page.getByText('E1 · Fixture paper · PDF page 8',{exact:true}).click();
 await expect(page.getByText('Fixture exact evidence.',{exact:true})).toBeVisible();
 await page.getByText('Rejected claims (1)',{exact:true}).click();
 await expect(page.getByText('Fabrication fixture — unsupported')).toBeVisible();
 const download=page.waitForEvent('download');
 await page.getByRole('button',{name:'Export Word report'}).click();
 expect((await download).suggestedFilename()).toBe('Systematic_Review_Draft.docx');
});

test('paired discovery sends equal split and displays exact search fields', async ({page}) => {
 const version='agentstudio-slr-protocol-v2';
 await page.route('**/api/research/protocol/config',r=>r.fulfill({json:{
   provider:'demo',live_draft_available:false,supported_protocol_versions:['agentstudio-slr-protocol-v1',version]}}));
 await page.route('**/api/research/protocol/run',r=>{
   const {protocol,metadata_only}=r.request().postDataJSON();
   expect(metadata_only).toBe(true);
   expect(protocol.protocol).toBe(version);
   expect(protocol.queries).toEqual([{query:'Transformer',rows:8,field:'bibliographic'},{query:'Transformer',rows:7,field:'title'}]);
   const report={protocol,protocol_sha256:'a'.repeat(64),execution_complete:true,draft_status:'not_requested',
     notice:'Fixture only',searches:protocol.queries.map(q=>({params:{['query.'+q.field]:q.query},status:'completed',returned:0,reported_total:0,truncated:false})),
     records:[],prisma:{unique_records:0,records_excluded_by_declared_metadata_title_rules:0,reports_retrieved:0,independently_included_studies:0,by_terminal_state:{}},draft_review:null};
   return r.fulfill({contentType:'application/x-ndjson',body:JSON.stringify({stage:'result',bundle:{report,mode:'metadata_only',report_sha256:'b'.repeat(64)}})+'\n'});
 });
 await page.goto('http://127.0.0.1:8000');
 await page.getByRole('button',{name:'Systematic review',exact:true}).click();
 await page.getByLabel('Research question').fill('How are transformers evaluated?');
 await page.getByLabel('Database queries (one per line)').fill('Transformer');
 await page.getByLabel('Discovery strategy').selectOption('paired');
 await expect(page.getByText(/2 requests · at most 15 database rows/)).toBeVisible();
 await page.getByRole('checkbox',{name:/I authorize sending this protocol/}).check();
 await page.getByRole('button',{name:'Run systematic review'}).click();
 await expect(page.getByText('Title: Transformer',{exact:true})).toBeVisible();
 await expect(page.getByText('Bibliographic: Transformer',{exact:true})).toBeVisible();
});
