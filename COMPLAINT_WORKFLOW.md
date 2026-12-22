# Individual complaint workflow

Use **Report illness** to send seven core answers. Set approximate dates or times only where known. Add exposures separately and confirm a registered establishment or enter its details manually. The optional device-location request is one-time and coarse. Device position assists lookup, and exposure geography stays independent. The questionnaire asks for no person name or complete medical history.

Save the complaint ID and private receipt key from acknowledgement. Use **Track complaint** to exchange them for a short-lived, scoped session and see the submitted information, status and follow-up questions. An optional receipt or order document is privately attached after submission. If the attachment fails, the complaint acknowledgement remains valid.

The server stores a verification digest instead of the receipt key. A repeated request using the same intake session and idempotency key returns the original acknowledgement. Related reports can generate duplicate candidates using overlap in branch, time and symptoms. Reviewers must evaluate those candidates before merging cases.

The complaint view excludes internal evidence, restaurant or supplier speculation, and unreviewed advisories. Scoped investigators can ask questions through the follow-up API. A platform reviewer can publish a link to a verified public health reference. Synthetic advisories are excluded from the public projection.

For the mobile denial-permission test, start the Vite frontend and run `npx playwright test` from `frontend`. Use `$env:TRACE_BITE_BROWSER_CHANNEL = "chrome"` to run against installed Chrome on Windows, or install Playwright's Chromium with `npx playwright install chromium`. Consent, duplicate candidate, receipt isolation, multi-exposure, and incomplete-answer storage are covered separately against PostgreSQL. The five-person timing study remains pending.
