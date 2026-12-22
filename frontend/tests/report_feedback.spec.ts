import { expect, test } from '@playwright/test';

test('the academic reviewer requests evidence from an approved report', async ({page}) => {
  const report = {id:'report-1',version:1,review:'approved',run_id:'run-1',snapshot:{
    outcome:'insufficient_evidence',model_version:'ordinal-v1',run_number:1,limitations:[],
    recommendations:[],hypotheses:[],
  }};
  const requests:{id:string;kind:string;summary:string;state:string}[] = [];
  let acknowledged:string|null = null;
  await page.route('**/api/v1/auth/me', route=>route.fulfill({json:{
    principal_id:'simulated-reviewer',roles:['simulated_reviewer'],active_org_id:'sandbox',csrf_token:'token',is_synthetic:true,
  }}));
  await page.route('**/api/v1/sandbox/inbox', route=>route.fulfill({json:{simulated:true,items:[
    {delivery_id:'delivery-1',receipt:'SIM-1234',report,requests,acknowledged_at:acknowledged},
  ]}}));
  await page.route('**/api/v1/sandbox/deliveries/delivery-1/acknowledge',route=>{
    acknowledged='2025-06-01T10:00:00Z';
    return route.fulfill({json:{acknowledged_at:acknowledged}});
  });
  await page.route('**/api/v1/sandbox/deliveries/delivery-1/requests', async route=>{
    expect(route.request().headers()['x-csrf-token']).toBe('token');
    const body=route.request().postDataJSON();
    requests.push({id:'request-1',kind:body.kind,summary:body.summary,state:'open'});
    await route.fulfill({status:201,json:requests[0]});
  });
  await page.goto('/workspace/inbox');
  await expect(page.getByRole('heading',{name:'Simulated Government Reviewer (Academic)'})).toBeVisible();
  await expect(page.getByText('Simulated receipt SIM-1234')).toBeVisible();
  await expect(page.getByRole('link',{name:'Download PDF'})).toHaveAttribute('href','/api/v1/sandbox/deliveries/delivery-1/export/pdf');
  await page.getByRole('button',{name:'Acknowledge report'}).click();
  await expect(page.getByRole('button',{name:'Acknowledge report'})).toHaveCount(0);
  await page.getByLabel('Evidence needed').selectOption('laboratory');
  await page.getByLabel('Request rationale').fill('Review relevant synthetic laboratory evidence.');
  await page.getByRole('button',{name:'Request evidence'}).click();
  await expect(page.getByText('Review relevant synthetic laboratory evidence.')).toBeVisible();
  await expect(page.getByText('laboratory · open')).toBeVisible();
});

test('the investigator overview displays API counts and investigation links', async ({page}) => {
  await page.route('**/api/v1/auth/me', route=>route.fulfill({json:{
    principal_id:'investigator',roles:['investigator'],active_org_id:null,csrf_token:'token',is_synthetic:true,
  }}));
  await page.route('**/api/v1/investigator/overview',route=>route.fulfill({json:{
    scope:'assigned evidence',reported_people:37,verified_symptomatic_people:8,complaints:40,hospital:3,laboratory:2,
    candidate:1,active:2,awaiting_evidence:1,limitations:'Verified evidence does not establish a confirmed outbreak.',
    recent:[{id:'example',title:'Synthetic review',status:'candidate',updated_at:'2025-06-01T10:00:00Z'}],
  }}));
  await page.goto('/workspace/overview');
  await expect(page.getByRole('heading',{name:'Investigator overview'})).toBeVisible();
  await expect(page.getByText('37',{exact:true})).toBeVisible();
  await expect(page.getByRole('link',{name:'Synthetic review'})).toHaveAttribute('href','/workspace/investigations?selected=example');
});
