# Restaurant and supplier workflows

Open **Organisation registration** to request access. An authorised investigator reviews the request in **Registry review** and can grant an existing staff account the corresponding organisation membership. Accounts with multiple memberships choose one by organisation code at sign-in. Investigators can also create provisional identities without automatically granting any organisation access.

Restaurant representatives progress through branches, practices and inspections, menus, recipes, suppliers, purchases and delivery receipts. Add an initial active supplier association, append an ended association when it stops, then append an active association for the replacement. Reuse a branch purchase reference to append a purchase revision. Invoice and supporting document uploads are staged privately and linked to the specified record. Record weekly, monthly or annual reminders with an assessment. The workspace shows due reminders for its own branches. Contributors see self-reported assessments as unverified. Independent inspection verification requires platform staff.

Supplier representatives create products, register lots with optional production and expiry dates, and record distribution. Reuse a waybill reference with the same supplier to append a corrected delivery revision. The API accepts multiple recipients and reconciles optional purchase references. Restaurant representatives can record separately attributed delivery receipts.

Forward trace begins at a batch. Backward trace begins at a branch. Select an effective date to inspect the reconstructed history. Candidate dishes reflect recipe ingredients at that date, and every path has an unverified batch-use status. A delivery or purchase alone cannot establish ingredient use in a particular meal.

## CSV templates

```csv
code,name,address,latitude,longitude
ANNEX-X,Synthetic Annex,Fictional Loop,0.23,0.25
```

```csv
product_id,label,origin,origin_state,produced_on,expires_on
<owned-product-uuid>,SYN-NEW-001,Fictional Depot,known,2025-06-05,2025-06-12
```

Preview checks field types, ownership and duplicate identities without persisting the rows. Apply reruns validation and commits the whole valid batch. Errors include source line numbers. Keep registry records synthetic when using demo accounts.
