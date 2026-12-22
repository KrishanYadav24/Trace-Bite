import { expect, test } from '@playwright/test';

test('the academic reviewer requests evidence from an approved report', async ({page}) => {
  const report = {id:'report-1',version:1,review:'approved',run_id:'run-1',snapshot:{
    outcome:'insufficient_evidence',model_version:'ordinal-v1',run_number:1,limitations:[],
    recommendations:[],hypotheses:[],
  }};
  const requests:{id:string;kind:string;summary:string;state:string}[] = [];
  await page.route('**/api/v1/auth/me', route=>route.fulfill({json:{
    principal_id:'simulated-reviewer',roles:['simulated_reviewer'],active_org_id:'sandbox',csrf_token:'token',is_synthetic:true,
  }}));
  await page.route('**/api/v1/sandbox/inbox', route=>route.fulfill({json:{simulated:true,items:[
    {delivery_id:'delivery-1',receipt:'SIM-1234',report,requests},
  ]}}));
  await page.route('**/api/v1/sandbox/deliveries/delivery-1/requests', async route=>{
    expect(route.request().headers()['x-csrf-token']).toBe('token');
    const body=route.request().postDataJSON();
    requests.push({id:'request-1',kind:body.kind,summary:body.summary,state:'open'});
    await route.fulfill({status:201,json:requests[0]});
  });
  await page.goto('/workspace/inbox');
  await expect(page.getByRole('heading',{name:'Simulated Government Reviewer (Academic)'})).toBeVisible();
  await expect(page.getByText('Simulated receipt SIM-1234')).toBeVisible();
  await page.getByLabel('Evidence needed').selectOption('laboratory');
  await page.getByLabel('Request rationale').fill('Review relevant synthetic laboratory evidence.');
  await page.getByRole('button',{name:'Request evidence'}).click();
  await expect(page.getByText('Review relevant synthetic laboratory evidence.')).toBeVisible();
  await expect(page.getByText('laboratory · open')).toBeVisible();
});
