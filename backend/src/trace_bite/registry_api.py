import csv
import io
from datetime import date, timedelta
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import AwareDatetime, Field, ValidationError, model_validator
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError

from trace_bite.api import Input
from trace_bite.persistence.models import registry as r
from trace_bite.persistence.models.runtime import OrganisationApplication, PrivateUpload, RegistryDocument, RestaurantReceipt
from trace_bite.security import Database, Principal, audit, now, require_origin, require_role

router = APIRouter(prefix="/api/v1", tags=["Registries"])
RestaurantStaff = Annotated[Principal, Depends(require_role("restaurant_representative"))]
SupplierStaff = Annotated[Principal, Depends(require_role("supplier_representative"))]
Registrar = Annotated[Principal, Depends(require_role("restaurant_representative", "supplier_representative"))]
Investigator = Annotated[Principal, Depends(require_role("investigator", "administrator", "reviewer"))]
TraceActor = Annotated[Principal, Depends(require_role("restaurant_representative", "supplier_representative", "investigator", "reviewer", "administrator"))]
Name = Annotated[str, Field(min_length=1, max_length=160)]
Quantity = Annotated[Decimal, Field(gt=0, max_digits=12, decimal_places=3)]


class Registration(Input):
    kind: Literal["restaurant", "supplier", "hospital", "laboratory"]
    name: Name
    locality: Name
    contact: Name


class ReviewApplication(Input):
    decision: Literal["approve", "close"]
    representative_username: Name | None = None


class BranchInput(Input):
    code: Name
    name: Name
    address: Name
    latitude: Annotated[Decimal, Field(ge=-90, le=90, max_digits=8, decimal_places=5)]
    longitude: Annotated[Decimal, Field(ge=-180, le=180, max_digits=8, decimal_places=5)]


class AssessmentInput(Input):
    branch_id: UUID
    kind: Literal["hygiene", "sanitation", "cleanliness", "storage", "preparation", "inspection"]
    observed_at: AwareDatetime
    summary: Annotated[str, Field(min_length=1, max_length=2000)]
    cadence: Literal["weekly", "monthly", "annual"] | None = None
    supersedes_id: UUID | None = None


class FoodInput(Input):
    branch_id: UUID
    name: Name


class Change(Input):
    effective_from: AwareDatetime
    reason: Name


class RecipeInput(Change):
    ingredient_ids: list[UUID] = Field(min_length=1, max_length=60)


class SupplierLink(Change):
    branch_id: UUID
    product_id: UUID
    state: Literal["active", "ended", "unverified"]


class PurchaseInput(Change):
    branch_id: UUID
    order_ref: Name
    product_id: UUID
    quantity: Quantity
    unit: Name
    document_id: UUID | None = None


class ProductInput(Input):
    code: Name
    ingredient_id: UUID
    category: Name | None = None
    document_id: UUID | None = None


class BatchInput(Input):
    product_id: UUID
    label: Name
    origin: Name | None = None
    origin_state: Literal["known", "missing", "unknown"] = "unknown"
    produced_on: date | None = None
    expires_on: date | None = None

    @model_validator(mode="after")
    def valid_batch(self):
        if (self.origin_state == "known") != bool(self.origin):
            raise ValueError("An origin is required only when known.")
        if self.produced_on and self.expires_on and self.expires_on < self.produced_on:
            raise ValueError("Expiry precedes production.")
        return self


class Recipient(Input):
    branch_id: UUID
    quantity: Quantity
    unit: Name
    purchase_order_id: UUID | None = None


class DeliveryInput(Change):
    reference_code: Name
    product_id: UUID
    batch_id: UUID | None = None
    batch_state: Literal["known", "unknown", "missing"] = "unknown"
    delivered_at: AwareDatetime
    recipients: list[Recipient] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def valid_links(self):
        if (self.batch_state == "known") != bool(self.batch_id):
            raise ValueError("Specify a batch only when known.")
        if len({item.branch_id for item in self.recipients}) != len(self.recipients):
            raise ValueError("List each delivery branch once.")
        return self


class ReceiptInput(Recipient):
    product_id: UUID
    batch_id: UUID | None = None
    received_at: AwareDatetime


class CsvInput(Input):
    collection: Literal["branches", "batches"]
    content: Annotated[str, Field(min_length=1, max_length=200_000)]
    apply: bool = False


def record(row):
    return {column.name: getattr(row, column.name) for column in row.__table__.columns}


def found(row):
    if row is None:
        raise HTTPException(404, "The record is unavailable.")
    return row


def scoped_identity(db, actor, model):
    return found(db.scalar(select(model).where(model.organisation_id == actor.organisation_id)))


def owned_branch(db, actor, branch_id):
    restaurant = scoped_identity(db, actor, r.Restaurant)
    return found(db.scalar(select(r.Branch).where(r.Branch.id == branch_id, r.Branch.restaurant_id == restaurant.id,
                                                 r.Branch.retired_at.is_(None))))


def owned_product(db, actor, product_id):
    supplier = scoped_identity(db, actor, r.Supplier)
    return found(db.scalar(select(r.SupplierProduct).where(r.SupplierProduct.id == product_id,
                                                           r.SupplierProduct.supplier_id == supplier.id)))


def apply_change(db, actor, row, action):
    db.add(row)
    try:
        db.flush()
        audit(db, actor, action, row.__tablename__, row.id)
        result = record(row)
        db.commit()
    except IntegrityError as error:
        db.rollback()
        raise HTTPException(409, "The record conflicts with an existing identity or link.") from error
    return result


def attach(db, actor, document_id, *, purchase=None, product=None):
    if document_id is None:
        return
    purpose = "purchase" if purchase else "supplier_support"
    found(db.scalar(select(PrivateUpload).where(
        PrivateUpload.id == document_id, PrivateUpload.organisation_id == actor.organisation_id,
        PrivateUpload.purpose == purpose,
    )))
    db.add(RegistryDocument(upload_id=document_id, purchase_id=purchase, product_id=product,
                            is_synthetic=actor.is_synthetic))


def lock_revision(db, model, identity, condition):
    db.execute(select(model.id).where(model.id == identity).with_for_update()).one()
    revision_table, criteria = condition
    return (db.scalar(select(func.max(revision_table.revision)).where(*criteria)) or 0) + 1


@router.post("/organization-applications", status_code=201)
def apply_registration(data: Registration, request: Request, db: Database):
    require_origin(request)
    request.app.state.throttle.check(("registry-application", request.client.host if request.client else ""), limit=8)
    row = OrganisationApplication(**data.model_dump(), state="pending", is_synthetic=request.app.state.settings.environment == "development")
    db.add(row)
    db.flush()
    result = {"id": row.id, "state": row.state}
    db.commit()
    return result


@router.post("/registry/provisional-organizations", status_code=201)
def provisional(data: Registration, db: Database, actor: Investigator):
    if data.kind not in {"restaurant", "supplier"}:
        raise HTTPException(422, "Only provisional restaurants or suppliers are supported.")
    org = r.Organisation(id=uuid4(), code=f"PROV-{uuid4().hex[:16]}", name=data.name, kind=data.kind,
                         provisional=True, is_synthetic=actor.is_synthetic)
    db.add(org)
    db.flush()
    if data.kind == "restaurant":
        db.add(r.Restaurant(organisation_id=org.id, is_synthetic=actor.is_synthetic))
    else:
        db.add(r.Supplier(organisation_id=org.id, location=data.locality, is_synthetic=actor.is_synthetic))
    return apply_change(db, actor, org, "registry.provisional")


@router.get("/registry/applications")
def registration_queue(db: Database, actor: Investigator):
    return {"items": rows(db, OrganisationApplication, OrganisationApplication.state == "pending")}


@router.post("/registry/applications/{application_id}")
def decide_registration(application_id: UUID, data: ReviewApplication, db: Database, actor: Investigator):
    pending = found(db.scalar(select(OrganisationApplication).where(
        OrganisationApplication.id == application_id, OrganisationApplication.state == "pending",
    ).with_for_update()))
    org = None
    if data.decision == "approve":
        user = found(db.scalar(select(r.User).where(
            r.User.handle == data.representative_username, r.User.deactivated_at.is_(None),
            r.User.is_synthetic == pending.is_synthetic,
        )))
        org = r.Organisation(id=uuid4(), code=f"ORG-{uuid4().hex[:14]}", name=pending.name, kind=pending.kind,
                             is_synthetic=pending.is_synthetic)
        db.add(org)
        db.flush()
        if org.kind == "restaurant":
            db.add(r.Restaurant(organisation_id=org.id, is_synthetic=org.is_synthetic))
        elif org.kind == "supplier":
            db.add(r.Supplier(organisation_id=org.id, location=pending.locality, is_synthetic=org.is_synthetic))
        db.add(r.Membership(organisation_id=org.id, user_id=user.id, role_code=org.kind + "_representative",
                            effective_from=now(), is_synthetic=org.is_synthetic))
    pending.state = "closed"
    audit(db, actor, f"registry.application_{data.decision}", "organisation_application", pending.id)
    result = {"id": pending.id, "state": pending.state, "organisation_code": org.code if org else None}
    db.commit()
    return result


def rows(db, model, *criteria):
    return [record(row) for row in db.scalars(select(model).where(*criteria).limit(500))]


@router.get("/registry/options")
def registry_options(db: Database, actor: Registrar, q: Annotated[str, Query(max_length=100)] = ""):
    pattern = f"%{q}%"
    branch_query = select(r.Branch.id, r.Branch.name).where(r.Branch.retired_at.is_(None))
    product_query = (
        select(r.SupplierProduct.id, r.Ingredient.name, r.Organisation.name.label("supplier"), r.SupplierProduct.code)
        .join(r.Ingredient, r.Ingredient.id == r.SupplierProduct.ingredient_id)
        .join(r.Supplier, r.Supplier.id == r.SupplierProduct.supplier_id)
        .join(r.Organisation, r.Organisation.id == r.Supplier.organisation_id)
        .where(r.Organisation.retired_at.is_(None))
    )
    return {
        "ingredients": [dict(item) for item in db.execute(select(r.Ingredient.id, r.Ingredient.name)
                                                          .where(r.Ingredient.name.ilike(pattern)).order_by(r.Ingredient.name).limit(100)).mappings()],
        "branches": [dict(item) for item in db.execute(branch_query.where(r.Branch.name.ilike(pattern)).order_by(r.Branch.name).limit(100)).mappings()],
        "products": [dict(item) for item in db.execute(product_query.where(
            or_(r.Ingredient.name.ilike(pattern), r.Organisation.name.ilike(pattern))
        ).order_by(r.Organisation.name, r.SupplierProduct.code).limit(100)).mappings()],
    }


@router.get("/registry/records")
def registry_records(db: Database, actor: Registrar):
    if "restaurant_representative" in actor.roles:
        restaurant = scoped_identity(db, actor, r.Restaurant)
        own = select(r.Branch.id).where(r.Branch.restaurant_id == restaurant.id)
        food = select(r.FoodItem.id).where(r.FoodItem.branch_id.in_(own))
        orders = select(r.PurchaseOrder.id).where(r.PurchaseOrder.branch_id.in_(own))
        recipe = select(r.RecipeVersion.id).where(r.RecipeVersion.food_item_id.in_(food))
        incoming = select(r.DeliveryRecipient.delivery_revision_id).where(r.DeliveryRecipient.branch_id.in_(own))
        return {
            "branches": rows(db, r.Branch, r.Branch.id.in_(own)), "food_items": rows(db, r.FoodItem, r.FoodItem.id.in_(food)),
            "assessments": rows(db, r.BranchAssessment, r.BranchAssessment.branch_id.in_(own)),
            "recipes": rows(db, r.RecipeVersion, r.RecipeVersion.food_item_id.in_(food)),
            "recipe_ingredients": rows(db, r.RecipeIngredient, r.RecipeIngredient.recipe_version_id.in_(recipe)),
            "supplier_links": rows(db, r.BranchSupplierVersion, r.BranchSupplierVersion.branch_id.in_(own)),
            "orders": rows(db, r.PurchaseOrder, r.PurchaseOrder.id.in_(orders)),
            "purchases": rows(db, r.PurchaseRevision, r.PurchaseRevision.order_id.in_(orders)),
            "incoming": rows(db, r.DeliveryRevision, r.DeliveryRevision.id.in_(incoming)),
            "recipients": rows(db, r.DeliveryRecipient, r.DeliveryRecipient.branch_id.in_(own)),
            "receipts": rows(db, RestaurantReceipt, RestaurantReceipt.branch_id.in_(own)),
            "documents": rows(db, RegistryDocument, RegistryDocument.purchase_id.in_(orders)),
        }
    supplier = scoped_identity(db, actor, r.Supplier)
    own_products = select(r.SupplierProduct.id).where(r.SupplierProduct.supplier_id == supplier.id)
    delivery_ids = select(r.DeliveryRevision.id).where(r.DeliveryRevision.product_id.in_(own_products))
    return {"products": rows(db, r.SupplierProduct, r.SupplierProduct.id.in_(own_products)),
            "batches": rows(db, r.ProductBatch, r.ProductBatch.product_id.in_(own_products)),
            "deliveries": rows(db, r.DeliveryRevision, r.DeliveryRevision.id.in_(delivery_ids)),
            "recipients": rows(db, r.DeliveryRecipient, r.DeliveryRecipient.delivery_revision_id.in_(delivery_ids)),
            "documents": rows(db, RegistryDocument, RegistryDocument.product_id.in_(own_products))}


@router.post("/registry/branches", status_code=201)
def branch_create(data: BranchInput, db: Database, actor: RestaurantStaff):
    rest = scoped_identity(db, actor, r.Restaurant)
    row = r.Branch(restaurant_id=rest.id, **data.model_dump(), is_synthetic=actor.is_synthetic)
    return apply_change(db, actor, row, "registry.branch")


@router.patch("/registry/branches/{branch_id}")
def branch_update(branch_id: UUID, data: BranchInput, db: Database, actor: RestaurantStaff):
    row = owned_branch(db, actor, branch_id)
    for name, value in data.model_dump().items():
        setattr(row, name, value)
    return apply_change(db, actor, row, "registry.update_branch")


def add_assessment(db, data, actor, *, verified):
    if verified:
        found(db.get(r.Branch, data.branch_id))
        if data.kind != "inspection":
            raise HTTPException(422, "Use an inspection record for independent verification.")
    else:
        owned_branch(db, actor, data.branch_id)
    due = timedelta(days={"weekly": 7, "monthly": 30, "annual": 365}[data.cadence]) if data.cadence else None
    row = r.BranchAssessment(
        **data.model_dump(exclude={"cadence"}), recorded_by=actor.user_id,
        verification="verified" if verified else "unverified",
        next_review_at=now() + due if due else None, is_synthetic=actor.is_synthetic,
    )
    return apply_change(db, actor, row, "registry.verified_inspection" if verified else "registry.self_report")


@router.post("/registry/assessments", status_code=201)
def assessment(data: AssessmentInput, db: Database, actor: RestaurantStaff):
    return add_assessment(db, data, actor, verified=False)


@router.post("/registry/verified-inspections", status_code=201)
def verified_inspection(data: AssessmentInput, db: Database, actor: Investigator):
    return add_assessment(db, data, actor, verified=True)


@router.post("/registry/food-items", status_code=201)
def food_create(data: FoodInput, db: Database, actor: RestaurantStaff):
    owned_branch(db, actor, data.branch_id)
    return apply_change(db, actor, r.FoodItem(**data.model_dump(), is_synthetic=actor.is_synthetic), "registry.food")


@router.patch("/registry/food-items/{food_id}")
def food_update(food_id: UUID, data: FoodInput, db: Database, actor: RestaurantStaff):
    owned_branch(db, actor, data.branch_id)
    row = found(db.scalar(select(r.FoodItem).where(r.FoodItem.id == food_id, r.FoodItem.branch_id == data.branch_id)))
    row.name = data.name
    return apply_change(db, actor, row, "registry.rename_food")


@router.post("/registry/food-items/{food_id}/recipes", status_code=201)
def recipe_create(food_id: UUID, data: RecipeInput, db: Database, actor: RestaurantStaff):
    food = found(db.get(r.FoodItem, food_id))
    owned_branch(db, actor, food.branch_id)
    ids = set(data.ingredient_ids)
    if len(ids) != len(data.ingredient_ids) or len(list(db.scalars(select(r.Ingredient.id).where(r.Ingredient.id.in_(ids))))) != len(ids):
        raise HTTPException(422, "Use distinct, valid ingredient IDs.")
    revision = lock_revision(db, r.FoodItem, food.id, (r.RecipeVersion, [r.RecipeVersion.food_item_id == food.id]))
    row = r.RecipeVersion(id=uuid4(), food_item_id=food.id, revision=revision, recorded_by=actor.user_id,
                          **data.model_dump(exclude={"ingredient_ids"}), is_synthetic=actor.is_synthetic)
    db.add(row)
    db.flush()
    db.add_all(r.RecipeIngredient(recipe_version_id=row.id, ingredient_id=key, is_synthetic=actor.is_synthetic) for key in ids)
    return apply_change(db, actor, row, "registry.recipe_revision")


@router.post("/registry/supplier-links", status_code=201)
def supplier_change(data: SupplierLink, db: Database, actor: RestaurantStaff):
    owned_branch(db, actor, data.branch_id)
    found(db.get(r.SupplierProduct, data.product_id))
    revision = lock_revision(db, r.Branch, data.branch_id, (r.BranchSupplierVersion, [
        r.BranchSupplierVersion.branch_id == data.branch_id, r.BranchSupplierVersion.product_id == data.product_id,
    ]))
    row = r.BranchSupplierVersion(**data.model_dump(), revision=revision, recorded_by=actor.user_id,
                                  is_synthetic=actor.is_synthetic)
    return apply_change(db, actor, row, "registry.supplier_revision")


@router.post("/registry/purchases", status_code=201)
def purchase_change(data: PurchaseInput, db: Database, actor: RestaurantStaff):
    owned_branch(db, actor, data.branch_id)
    found(db.get(r.SupplierProduct, data.product_id))
    db.execute(select(r.Branch.id).where(r.Branch.id == data.branch_id).with_for_update())
    order = db.scalar(select(r.PurchaseOrder).where(r.PurchaseOrder.branch_id == data.branch_id,
                                                    r.PurchaseOrder.order_ref == data.order_ref))
    if not order:
        order = r.PurchaseOrder(id=uuid4(), branch_id=data.branch_id, order_ref=data.order_ref, is_synthetic=actor.is_synthetic)
        db.add(order)
        db.flush()
    number = lock_revision(db, r.PurchaseOrder, order.id, (r.PurchaseRevision, [r.PurchaseRevision.order_id == order.id]))
    row = r.PurchaseRevision(order_id=order.id, revision=number, recorded_by=actor.user_id,
                             **data.model_dump(exclude={"branch_id", "order_ref", "document_id"}),
                             is_synthetic=actor.is_synthetic)
    attach(db, actor, data.document_id, purchase=order.id)
    return apply_change(db, actor, row, "registry.purchase_revision")


@router.post("/registry/products", status_code=201)
def product_create(data: ProductInput, db: Database, actor: SupplierStaff):
    supplier = scoped_identity(db, actor, r.Supplier)
    found(db.get(r.Ingredient, data.ingredient_id))
    row = r.SupplierProduct(id=uuid4(), supplier_id=supplier.id, **data.model_dump(exclude={"document_id"}),
                            is_synthetic=actor.is_synthetic)
    db.add(row)
    attach(db, actor, data.document_id, product=row.id)
    return apply_change(db, actor, row, "registry.product")


@router.post("/registry/restaurant-receipts", status_code=201)
def restaurant_receipt(data: ReceiptInput, db: Database, actor: RestaurantStaff):
    owned_branch(db, actor, data.branch_id)
    found(db.get(r.SupplierProduct, data.product_id))
    row = RestaurantReceipt(**data.model_dump(exclude={"purchase_order_id"}), recorded_by=actor.user_id,
                            is_synthetic=actor.is_synthetic)
    return apply_change(db, actor, row, "registry.report_receipt")


@router.patch("/registry/products/{product_id}")
def product_update(product_id: UUID, data: ProductInput, db: Database, actor: SupplierStaff):
    row = owned_product(db, actor, product_id)
    if row.ingredient_id != data.ingredient_id:
        raise HTTPException(409, "Create a new product identity for a different ingredient.")
    row.code, row.category = data.code, data.category
    attach(db, actor, data.document_id, product=row.id)
    return apply_change(db, actor, row, "registry.update_product")


@router.post("/registry/batches", status_code=201)
def batch_create(data: BatchInput, db: Database, actor: SupplierStaff):
    owned_product(db, actor, data.product_id)
    return apply_change(db, actor, r.ProductBatch(**data.model_dump(), is_synthetic=actor.is_synthetic), "registry.batch")


@router.post("/registry/deliveries", status_code=201)
def delivery_change(data: DeliveryInput, db: Database, actor: SupplierStaff):
    product = owned_product(db, actor, data.product_id)
    if data.batch_id:
        batch = found(db.get(r.ProductBatch, data.batch_id))
        if batch.product_id != product.id:
            raise HTTPException(422, "The batch belongs to a different product.")
        day = data.delivered_at.date()
        if batch.produced_on and day < batch.produced_on:
            raise HTTPException(422, "Delivery precedes batch production.")
    db.execute(select(r.Supplier.id).where(r.Supplier.id == product.supplier_id).with_for_update())
    reference_code = f"{product.supplier_id}:{data.reference_code}"
    parent = db.scalar(select(r.Delivery).where(r.Delivery.reference_code == reference_code))
    if not parent:
        parent = r.Delivery(id=uuid4(), reference_code=reference_code, is_synthetic=actor.is_synthetic)
        db.add(parent)
        db.flush()
    number = lock_revision(db, r.Delivery, parent.id, (r.DeliveryRevision, [r.DeliveryRevision.delivery_id == parent.id]))
    row = r.DeliveryRevision(
        id=uuid4(), delivery_id=parent.id, revision=number, recorded_by=actor.user_id,
        **data.model_dump(exclude={"reference_code", "recipients"}), is_synthetic=actor.is_synthetic,
    )
    db.add(row)
    db.flush()
    for recipient in data.recipients:
        found(db.scalar(select(r.Branch).where(r.Branch.id == recipient.branch_id, r.Branch.retired_at.is_(None))))
        if recipient.purchase_order_id:
            link = db.scalar(select(r.PurchaseRevision.id).join(r.PurchaseOrder).where(
                r.PurchaseOrder.id == recipient.purchase_order_id, r.PurchaseOrder.branch_id == recipient.branch_id,
                r.PurchaseRevision.product_id == product.id,
            ).limit(1))
            if not link:
                raise HTTPException(422, "Purchase link does not match the recipient and product.")
        db.add(r.DeliveryRecipient(
            delivery_revision_id=row.id, **recipient.model_dump(), is_synthetic=actor.is_synthetic,
            purchase_link_state="known" if recipient.purchase_order_id else "missing",
        ))
    return apply_change(db, actor, row, "registry.delivery_revision")


def current_revisions(model, identity, instant):
    return (select(model.id).where(model.effective_from <= instant, model.recorded_at <= now(),
                                   or_(model.effective_to.is_(None), model.effective_to > instant))
            .distinct(identity).order_by(identity, model.effective_from.desc(), model.recorded_at.desc(),
                                         model.revision.desc()))


@router.get("/registry/trace")
def trace(db: Database, actor: TraceActor, at: AwareDatetime, batch_id: UUID | None = None, branch_id: UUID | None = None):
    if bool(batch_id) == bool(branch_id):
        raise HTTPException(422, "Choose exactly one trace seed.")
    supplier = scoped_identity(db, actor, r.Supplier) if "supplier_representative" in actor.roles else None
    restaurant = scoped_identity(db, actor, r.Restaurant) if "restaurant_representative" in actor.roles else None
    rev = r.DeliveryRevision
    recipients = r.DeliveryRecipient
    selection = (
        select(rev, recipients, r.SupplierProduct, r.Branch).join(recipients, recipients.delivery_revision_id == rev.id)
        .join(r.SupplierProduct, r.SupplierProduct.id == rev.product_id).join(r.Branch, r.Branch.id == recipients.branch_id)
        .where(rev.id.in_(current_revisions(rev, rev.delivery_id, at)), rev.delivered_at <= at)
    )
    if batch_id:
        batch = found(db.get(r.ProductBatch, batch_id))
        if supplier:
            owned_product(db, actor, batch.product_id)
        selection = selection.where(rev.batch_id == batch_id)
    if branch_id:
        if restaurant:
            owned_branch(db, actor, branch_id)
        selection = selection.where(recipients.branch_id == branch_id)
    if restaurant:
        selection = selection.where(r.Branch.restaurant_id == restaurant.id)
    if supplier:
        selection = selection.where(r.SupplierProduct.supplier_id == supplier.id)
    matches = []
    for delivery, recipient, product, branch in db.execute(selection.order_by(rev.delivered_at.desc()).limit(101)):
        batch = db.get(r.ProductBatch, delivery.batch_id) if delivery.batch_id else None
        recipes = current_revisions(r.RecipeVersion, r.RecipeVersion.food_item_id, at)
        names = db.scalars(select(r.FoodItem.name).join(r.RecipeVersion).join(r.RecipeIngredient)
                           .where(r.FoodItem.branch_id == branch.id, r.RecipeVersion.id.in_(recipes),
                                  r.RecipeIngredient.ingredient_id == product.ingredient_id)
                           .order_by(r.FoodItem.name).limit(30)).all()
        matches.append({
            "delivery_revision_id": delivery.id, "branch_id": branch.id, "branch": branch.name,
            "delivered_at": delivery.delivered_at, "batch": batch.label if batch else None,
            "origin": batch.origin if batch else None, "purchase_state": recipient.purchase_link_state,
            "candidate_menu_items": names, "usage_status": "unverified",
        })
    if restaurant and batch_id and not matches:
        raise HTTPException(404, "The record is unavailable.")
    return {"direction": "forward" if batch_id else "backward", "at": at, "matches": matches[:100],
            "truncated": len(matches) > 100}


@router.post("/registry/csv-import")
def import_csv(data: CsvInput, db: Database, actor: Registrar):
    branches = data.collection == "branches"
    if branches:
        owner = scoped_identity(db, actor, r.Restaurant)
    else:
        scoped_identity(db, actor, r.Supplier)
    cls = BranchInput if branches else BatchInput
    reader = csv.DictReader(io.StringIO(data.content.lstrip("\ufeff")))
    if not reader.fieldnames or len(reader.fieldnames) != len(set(reader.fieldnames)) or not set(reader.fieldnames) <= cls.model_fields.keys():
        raise HTTPException(422, "CSV headings are missing, repeated, or unsupported.")
    invalid, entries, seen = [], [], set()
    for index, source in enumerate(reader, start=2):
        if index > 251:
            raise HTTPException(422, "Import at most 250 rows.")
        try:
            if None in source:
                raise ValueError("Too many columns.")
            value = cls.model_validate({key: item for key, item in source.items() if item not in {None, ""}})
            if branches:
                key = value.code
                existing = select(r.Branch.id).where(r.Branch.restaurant_id == owner.id, r.Branch.code == key)
                entry = r.Branch(restaurant_id=owner.id, **value.model_dump(), is_synthetic=actor.is_synthetic)
            else:
                owned_product(db, actor, value.product_id)
                key = (value.product_id, value.label)
                existing = select(r.ProductBatch.id).where(r.ProductBatch.product_id == value.product_id, r.ProductBatch.label == value.label)
                entry = r.ProductBatch(**value.model_dump(), is_synthetic=actor.is_synthetic)
            if key in seen or db.scalar(existing):
                raise ValueError("Duplicate row identifier.")
            seen.add(key)
            entries.append(entry)
        except ValidationError as error:
            invalid.append({"line": index, "reason": ", ".join(str(item["loc"][0]) for item in error.errors()) + " is invalid."})
        except HTTPException:
            invalid.append({"line": index, "reason": "A linked record is unavailable."})
        except ValueError as error:
            invalid.append({"line": index, "reason": str(error)})
    if not entries and not invalid:
        raise HTTPException(422, "The CSV has no data rows.")
    if data.apply and not invalid:
        try:
            db.add_all(entries)
            db.flush()
            for entry in entries:
                audit(db, actor, "registry.csv_import", entry.__tablename__, entry.id)
            db.commit()
        except IntegrityError as error:
            db.rollback()
            raise HTTPException(409, "The registry changed. Preview the file again.") from error
    return {"ready_count": len(entries), "errors": invalid, "applied": data.apply and not invalid}
