import { expect, test } from '@playwright/test';

test('denied location keeps the mobile complaint form usable', async ({page}) => {
  await page.setViewportSize({width: 390, height: 840});
  await page.addInitScript(() => {
    let requests = 0;
    Object.defineProperty(navigator.geolocation, 'getCurrentPosition', {value:
      (_success: PositionCallback, failure: PositionErrorCallback) => {
        requests += 1;
        if (requests !== 1) throw new Error('Location requested more than once');
        failure({code: 1, message: 'Permission denied'} as GeolocationPositionError);
      },
    });
  });
  await page.goto('/report');
  await page.getByRole('button',{name:'Use approximate device location once'}).click();
  await expect(page.getByText('Location unavailable or declined.')).toBeVisible();
  await expect(page.getByRole('button',{name:'Use approximate device location once'})).toBeDisabled();
  const exposure = page.getByRole('group',{name:'Food exposure 1'});
  await exposure.getByLabel('4. Where did you get or consume it?').selectOption('street_vendor');
  await exposure.getByLabel('Actual exposure locality (optional)').fill('Model Borough');
  await page.getByRole('button',{name:'Add another food exposure'}).click();
  await expect(page.getByRole('group',{name:'Food exposure 2'})).toBeVisible();
  await expect(page.getByRole('button',{name:'Submit complaint'})).toBeEnabled();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(390);
});

test('a search for another exposure preserves earlier confirmed locations', async ({page}) => {
  await page.route('**/api/v1/complaint-intake-sessions', route => route.fulfill({json:{csrf_token:'synthetic-token'}}));
  await page.route('**/api/v1/complaint-suggestions', route => {
    const name = route.request().postDataJSON().q;
    return route.fulfill({json:{branches:[{id:name,name,address:'Fictional Lane'}],foods:[]}});
  });
  await page.goto('/report');
  const first = page.getByRole('group',{name:'Food exposure 1'});
  await first.getByLabel('4. Where did you get or consume it?').selectOption('registered_restaurant');
  await first.getByLabel('Search establishments').fill('First Shop');
  await first.getByRole('button',{name:'Search',exact:true}).click();
  await first.getByLabel('Confirm an establishment').selectOption('First Shop');
  await page.getByRole('button',{name:'Add another food exposure'}).click();
  const second = page.getByRole('group',{name:'Food exposure 2'});
  await second.getByLabel('4. Where did you get or consume it?').selectOption('registered_restaurant');
  await second.getByLabel('Search establishments').fill('Second Shop');
  await second.getByRole('button',{name:'Search',exact:true}).click();
  await second.getByLabel('Confirm an establishment').selectOption('Second Shop');
  await expect(first.getByLabel('Confirm an establishment')).toHaveValue('First Shop');
  await expect(second.getByLabel('Confirm an establishment')).toHaveValue('Second Shop');
});
