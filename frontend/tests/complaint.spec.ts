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
