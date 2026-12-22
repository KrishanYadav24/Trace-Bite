"""Time-aware registry projection scoped to observed branches and traced deliveries."""

from collections import defaultdict
from datetime import timedelta
from uuid import UUID

from sqlalchemy import select

from trace_bite.normalization import coordinates, label, quantity, resolve_name
from trace_bite.persistence.models import registry as r


def valid_at(row, start, end):
    return row.effective_from <= end and (row.effective_to is None or row.effective_to > start)


def applicable(rows, start, end):
    """Keep every revision that can be authoritative somewhere in an uncertain interval."""
    overlapping = [row for row in rows if valid_at(row, start, end)]
    boundaries = {start, end}
    for row in overlapping:
        boundaries.add(max(start, row.effective_from))
        if row.effective_to and start < row.effective_to <= end:
            boundaries.add(row.effective_to)
    chosen = {}
    for instant in boundaries:
        options = [row for row in overlapping if valid_at(row, instant, instant)]
        if options:
            row = max(options, key=lambda option: (option.effective_from, option.recorded_at, option.revision))
            chosen[row.id] = row
    return sorted(chosen.values(), key=lambda row: (row.effective_from, row.revision, row.id))


class RegistryProjection:
    def __init__(self, db, synthetic, cutoff):
        self.db, self.synthetic, self.cutoff = db, synthetic, cutoff
        branches = db.execute(
            select(r.Branch, r.Organisation)
            .join(r.Restaurant, r.Restaurant.id == r.Branch.restaurant_id)
            .join(r.Organisation, r.Organisation.id == r.Restaurant.organisation_id)
            .where(r.Branch.is_synthetic == synthetic, r.Organisation.is_synthetic == synthetic)
        )
        self.branches = {str(branch.id): (branch, organisation) for branch, organisation in branches}
        self.supplier_directory = {
            str(supplier.id): org.name for supplier, org in db.execute(
                select(r.Supplier, r.Organisation).join(r.Organisation, r.Organisation.id == r.Supplier.organisation_id)
                .where(r.Supplier.is_synthetic == synthetic, r.Organisation.is_synthetic == synthetic)
            )
        }
        self.products = {
            product.id: (product, ingredient) for product, ingredient in db.execute(
                select(r.SupplierProduct, r.Ingredient).join(r.Ingredient, r.Ingredient.id == r.SupplierProduct.ingredient_id)
                .where(r.SupplierProduct.supplier_id.in_([UUID(key) for key in self.supplier_directory]))
            )
        }
        self.ingredients = dict(db.execute(select(r.Ingredient.id, r.Ingredient.name)
                                           .where(r.Ingredient.is_synthetic == synthetic)).all())
        self.foods = defaultdict(list)
        self.recipes = defaultdict(list)
        self.components = defaultdict(list)
        self.suppliers = defaultdict(lambda: defaultdict(list))
        self.deliveries = defaultdict(list)
        self.delivery_history = defaultdict(dict)
        self._loaded = set()

    def branch_match(self, raw):
        directory = [
            (key, [branch.name, organisation.name, organisation.code, branch.address])
            for key, (branch, organisation) in self.branches.items()
        ]
        return resolve_name(raw, directory)

    def branch_info(self, branch_id):
        branch, org = self.branches[branch_id]
        return {"id": branch_id, "name": branch.name, "restaurant_id": str(branch.restaurant_id),
                "restaurant_name": org.name, "coordinates": coordinates(branch.latitude, branch.longitude)}

    def load(self, branch_ids):
        unfilled = set(branch_ids) - self._loaded
        if not unfilled:
            return
        self._loaded.update(unfilled)
        db = self.db
        selected_ids = [UUID(identifier) for identifier in unfilled]
        foods = db.scalars(select(r.FoodItem).where(r.FoodItem.branch_id.in_(selected_ids))).all()
        for food in foods:
            self.foods[str(food.branch_id)].append(food)
        versions = db.scalars(select(r.RecipeVersion).where(
            r.RecipeVersion.food_item_id.in_([food.id for food in foods]), r.RecipeVersion.recorded_at <= self.cutoff,
        )).all()
        for version in versions:
            self.recipes[version.food_item_id].append(version)
        for component in db.scalars(select(r.RecipeIngredient).where(
            r.RecipeIngredient.recipe_version_id.in_([version.id for version in versions]),
        )):
            self.components[component.recipe_version_id].append(component)
        for link in db.scalars(select(r.BranchSupplierVersion).where(
            r.BranchSupplierVersion.branch_id.in_(selected_ids), r.BranchSupplierVersion.recorded_at <= self.cutoff,
        )):
            if link.product_id in self.products:
                self.suppliers[str(link.branch_id)][link.product_id].append(link)
        revisions = db.execute(
            select(r.DeliveryRevision, r.DeliveryRecipient, r.ProductBatch)
            .join(r.DeliveryRecipient, r.DeliveryRecipient.delivery_revision_id == r.DeliveryRevision.id)
            .outerjoin(r.ProductBatch, r.ProductBatch.id == r.DeliveryRevision.batch_id)
            .where(r.DeliveryRecipient.branch_id.in_(selected_ids), r.DeliveryRevision.recorded_at <= self.cutoff)
        ).all()
        for delivery, recipient, batch in revisions:
            if delivery.product_id in self.products:
                self.deliveries[str(recipient.branch_id)].append((delivery, recipient, batch))
        for revision in db.scalars(select(r.DeliveryRevision).where(
            r.DeliveryRevision.delivery_id.in_({row.delivery_id for row, _, _ in revisions}),
            r.DeliveryRevision.recorded_at <= self.cutoff,
            r.DeliveryRevision.product_id.in_(self.products),
        )):
            self.delivery_history[revision.delivery_id][revision.id] = revision

    def food_match(self, branch_id, raw):
        self.load([branch_id])
        return resolve_name(raw, [(str(row.id), [row.name]) for row in self.foods[branch_id]])

    def supply(self, branch_id, ingredient, start, end, lookback_days):
        supply_links = []
        for product_id, versions in self.suppliers[branch_id].items():
            product, entry = self.products[product_id]
            if entry.id != ingredient.id:
                continue
            for version in applicable(versions, start, end):
                if version.state != "ended":
                    supply_links.append({
                        "id": str(version.id), "supplier_id": str(product.supplier_id),
                        "supplier": self.supplier_directory[str(product.supplier_id)],
                        "product_id": str(product.id), "state": version.state,
                        "effective_from": version.effective_from, "effective_to": version.effective_to,
                    })
        groups = defaultdict(list)
        for delivery, recipient, batch in self.deliveries[branch_id]:
            groups[delivery.delivery_id].append((delivery, recipient, batch))
        result, conflicts = [], []
        for identifier, group in groups.items():
            overlapping = [row for row in self.delivery_history[identifier].values() if valid_at(row, start, end)]
            suppliers = {str(self.products[row.product_id][0].supplier_id) for row in overlapping}
            if len(suppliers) > 1 and any(self.products[row.product_id][1].id == ingredient.id for row in overlapping):
                conflicts.append({"delivery_id": str(group[0][0].delivery_id),
                                  "revision_ids": sorted(str(row.id) for row in overlapping), "supplier_ids": sorted(suppliers)})
            effective = {row.id for row in applicable(overlapping, start, end)}
            for delivery, recipient, batch in group:
                product, entry = self.products[delivery.product_id]
                if (delivery.id not in effective and len(suppliers) <= 1) or delivery not in overlapping or entry.id != ingredient.id:
                    continue
                if not start - timedelta(days=lookback_days) <= delivery.delivered_at <= end:
                    continue
                result.append(self.delivery_view(delivery, recipient, batch, product, entry))
        return {
            "supplier_links": sorted(supply_links, key=lambda row: row["id"]),
            "deliveries": sorted(result, key=lambda row: (row["date"], row["id"])),
            "delivery_conflicts": conflicts,
        }

    def delivery_view(self, delivery, recipient, batch, product, ingredient):
        return {
            "id": str(delivery.id), "delivery_id": str(delivery.delivery_id),
            "branch_id": str(recipient.branch_id), "ingredient_id": str(ingredient.id),
            "ingredient": ingredient.name, "supplier_id": str(product.supplier_id),
            "supplier": self.supplier_directory[str(product.supplier_id)],
            "batch_id": str(batch.id) if batch else None, "batch": batch.label if batch else None,
            "batch_state": delivery.batch_state, "date": delivery.delivered_at,
            "purchase_link_state": recipient.purchase_link_state,
            "quantity": quantity(recipient.quantity, recipient.unit),
            "usage": "candidate_only",
        }

    def reconstruct(self, branch_id, food_id, timing, lookback_days):
        if not branch_id or not food_id or timing["state"] != "known":
            return []
        self.load([branch_id])
        start, end = timing["start"], timing["end"]
        selected = applicable(self.recipes[UUID(food_id)], start, end)
        recipes = []
        for version in selected:
            ingredients = []
            for component in sorted(self.components[version.id], key=lambda part: part.ingredient_id):
                ingredient = r.Ingredient(id=component.ingredient_id, name=self.ingredients.get(component.ingredient_id, "Unresolved ingredient"))
                ingredients.append({
                    "id": str(ingredient.id), "name": label(ingredient.name, "ingredient"),
                    "quantity": quantity(component.quantity, component.unit),
                    **self.supply(branch_id, ingredient, start, end, lookback_days),
                })
            recipes.append({"id": str(version.id), "revision": version.revision, "effective_from": version.effective_from,
                            "effective_to": version.effective_to, "ingredients": ingredients})
        return recipes

    def forward(self, batch_id, limit=150):
        batch = self.db.scalar(select(r.ProductBatch).where(r.ProductBatch.id == batch_id,
                                                            r.ProductBatch.is_synthetic == self.synthetic))
        if not batch or batch.product_id not in self.products:
            return None
        delivery_record = r.DeliveryRevision
        current = (select(delivery_record.id)
                   .where(delivery_record.recorded_at <= self.cutoff, delivery_record.effective_from <= self.cutoff)
                   .distinct(delivery_record.delivery_id)
                   .order_by(delivery_record.delivery_id, delivery_record.effective_from.desc(),
                             delivery_record.recorded_at.desc(), delivery_record.revision.desc()))
        matches = self.db.execute(
            select(delivery_record, r.DeliveryRecipient, delivery_record.id.in_(current).label("latest_record"))
            .join(r.DeliveryRecipient, r.DeliveryRecipient.delivery_revision_id == delivery_record.id)
            .join(r.Branch, r.Branch.id == r.DeliveryRecipient.branch_id)
            .where(delivery_record.batch_id == batch.id, delivery_record.recorded_at <= self.cutoff,
                   delivery_record.effective_from <= self.cutoff, delivery_record.delivered_at <= self.cutoff,
                   r.Branch.is_synthetic == self.synthetic)
            .order_by(delivery_record.delivered_at, r.DeliveryRecipient.branch_id).limit(limit + 1)
        ).all()
        product, ingredient = self.products[batch.product_id]
        known_branches = {str(recipient.branch_id) for _, recipient, _ in matches[:limit]} & self.branches.keys()
        self.load(known_branches)
        recipients = []
        for delivery, recipient, latest in matches[:limit]:
            branch_id = str(recipient.branch_id)
            if branch_id not in self.branches:
                continue
            foods = []
            for food in self.foods[branch_id]:
                versions = applicable(self.recipes[food.id], delivery.delivered_at, delivery.delivered_at)
                for version in versions:
                    if any(item.ingredient_id == ingredient.id for item in self.components[version.id]):
                        foods.append({"id": str(food.id), "name": food.name, "recipe_id": str(version.id)})
            recipients.append({
                "branch": self.branch_info(branch_id),
                "delivery": self.delivery_view(delivery, recipient, batch, product, ingredient),
                "historical_revision": not latest,
                "potential_foods_at_delivery": foods,
            })
        return {"id": str(batch.id), "label": batch.label, "recipients": recipients, "truncated": len(matches) > limit}
