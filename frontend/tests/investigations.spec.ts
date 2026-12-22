import { expect, test } from '@playwright/test';

test('investigators can open a candidate graph and inspect its evidence links', async ({page}) => {
  const investigation = {id:'investigation-1',title:'Synthetic review',status:'candidate',case_definition:'Reported symptoms and exposures'};
  await page.route('**/api/v1/auth/me', route => route.fulfill({json:{
    principal_id:'fixture',roles:['investigator'],active_org_id:null,csrf_token:'fixture-token',is_synthetic:true,
  }}));
  await page.route('**/api/v1/investigations', route => route.fulfill({json:{items:[investigation]}}));
  await page.route('**/api/v1/investigations/investigation-1/integration', route => route.fulfill({json:{
    investigation,case_count:1,original_case_count:1,evidence:[],exposures:[],findings:[],duplicate_candidates:[],relationships:[],
  }}));
  await page.route('**/api/v1/investigations/investigation-1/analysis', route => route.fulfill({json:{
    clusters:[],unclustered_case_ids:[],missing_timing_or_symptoms:0,missing_geography:0,
    timing:{catalog_version:'fixture-release',exposures:[]},
    descriptive:{case_count:1,observed_people:1,symptom_frequencies:{},food_exposure_frequencies:{},
      onset_curve_utc:{},uncertain_onset_day_count:1},
    study:{state:'unavailable',reason:'No comparison study'},baseline:{state:'unavailable'},potential_pathways:[],
    graph:{nodes:[{id:'batch-1',kind:'batch',label:'Synthetic batch'},{id:'food-1',kind:'food',label:'Synthetic food'}],
      edges:[{id:'edge-1',source:'batch-1',target:'food-1',relation:'possible_ingredient_use',state:'candidate'}],
      truncated:false,interpretation:'Candidate stock link.'},
  }}));
  await page.goto('/workspace/investigations');
  await page.getByRole('combobox',{name:'Investigation',exact:true}).selectOption('investigation-1');
  await page.getByRole('button',{name:'Candidate detection and tracing'}).click();
  await page.getByRole('button',{name:'Find candidate clusters'}).click();
  await expect(page.locator('.trace-graph canvas').first()).toBeVisible();
  await page.getByRole('button',{name:'Fit graph'}).click();
  await page.getByText('Graph relationships and evidence paths').click();
  await expect(page.getByText('Synthetic batch → Synthetic food')).toBeVisible();
});
