from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKeyConstraint, Index, Numeric, UniqueConstraint, false
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base, Effective, Identified, Record, Recorded, choices, effective_bounds, reference


class User(Identified, Record, Recorded, Base):
    __tablename__ = "users"
    handle: Mapped[str] = mapped_column(unique=True)
    deactivated_at: Mapped[datetime | None]


class Role(Record, Base):
    __tablename__ = "roles"
    code: Mapped[str] = mapped_column(primary_key=True)
    label: Mapped[str]


class UserRole(Record, Base):
    __tablename__ = "user_roles"
    user_id: Mapped[UUID] = reference("users.id", primary_key=True, index=False)
    role_code: Mapped[str] = reference("roles.code", primary_key=True)


class Organisation(Identified, Record, Recorded, Base):
    __tablename__ = "organisations"
    code: Mapped[str] = mapped_column(unique=True)
    name: Mapped[str]
    kind: Mapped[str]
    retired_at: Mapped[datetime | None]
    provisional: Mapped[bool] = mapped_column(server_default=false())
    __table_args__ = (
        choices("kind", "restaurant", "supplier", "hospital", "laboratory", "sandbox"),
        UniqueConstraint("id", "kind"),
    )


class Membership(Identified, Record, Effective, Base):
    __tablename__ = "organisation_memberships"
    organisation_id: Mapped[UUID] = reference("organisations.id")
    user_id: Mapped[UUID] = reference("users.id")
    role_code: Mapped[str] = reference("roles.code")
    __table_args__ = (
        UniqueConstraint("organisation_id", "user_id", "role_code", "effective_from"),
        effective_bounds(),
    )


class Restaurant(Identified, Record, Base):
    __tablename__ = "restaurants"
    organisation_id: Mapped[UUID] = mapped_column(unique=True)
    organisation_kind: Mapped[str] = mapped_column(server_default="restaurant")
    __table_args__ = (
        CheckConstraint("organisation_kind = 'restaurant'", name="restaurant_org"),
        ForeignKeyConstraint(["organisation_id", "organisation_kind"], ["organisations.id", "organisations.kind"], ondelete="RESTRICT"),
    )


class Branch(Identified, Record, Base):
    __tablename__ = "branches"
    restaurant_id: Mapped[UUID] = reference("restaurants.id")
    code: Mapped[str]
    name: Mapped[str]
    address: Mapped[str]
    latitude: Mapped[Decimal] = mapped_column(Numeric(8, 5))
    longitude: Mapped[Decimal] = mapped_column(Numeric(8, 5))
    retired_at: Mapped[datetime | None]
    __table_args__ = (
        UniqueConstraint("restaurant_id", "code"),
        CheckConstraint("latitude BETWEEN -90 AND 90 AND longitude BETWEEN -180 AND 180", name="coordinates"),
    )


class BranchAssessment(Identified, Record, Recorded, Base):
    __tablename__ = "branch_assessments"
    branch_id: Mapped[UUID] = reference("branches.id")
    recorded_by: Mapped[UUID] = reference("users.id")
    supersedes_id: Mapped[UUID | None]
    kind: Mapped[str]
    observed_at: Mapped[datetime]
    summary: Mapped[str]
    verification: Mapped[str]
    next_review_at: Mapped[datetime | None]
    __table_args__ = (
        choices("kind", "hygiene", "sanitation", "cleanliness", "storage", "preparation", "inspection"),
        choices("verification", "unverified", "verified", "needs_update"),
        UniqueConstraint("branch_id", "kind", "id"),
        ForeignKeyConstraint(
            ["branch_id", "kind", "supersedes_id"], ["branch_assessments.branch_id", "branch_assessments.kind", "branch_assessments.id"], ondelete="RESTRICT"
        ),
        CheckConstraint("supersedes_id IS NULL OR supersedes_id <> id", name="no_self_correction"),
        Index("ix_branch_assessments_history", "branch_id", "observed_at", "recorded_at"),
        Index("ix_branch_assessments_due", "next_review_at"),
    )


class FoodItem(Identified, Record, Base):
    __tablename__ = "food_items"
    branch_id: Mapped[UUID] = reference("branches.id")
    name: Mapped[str]
    __table_args__ = (UniqueConstraint("branch_id", "name"), UniqueConstraint("branch_id", "id"))


class Ingredient(Identified, Record, Base):
    __tablename__ = "ingredients"
    name: Mapped[str] = mapped_column(unique=True)


class RecipeVersion(Identified, Record, Effective, Base):
    __tablename__ = "recipe_versions"
    food_item_id: Mapped[UUID] = reference("food_items.id")
    revision: Mapped[int]
    recorded_by: Mapped[UUID] = reference("users.id")
    reason: Mapped[str]
    __table_args__ = (
        UniqueConstraint("food_item_id", "revision"),
        CheckConstraint("revision > 0", name="positive_revision"),
        effective_bounds(),
        Index("ix_recipe_versions_history", "food_item_id", "effective_from", "recorded_at"),
    )


class RecipeIngredient(Record, Base):
    __tablename__ = "recipe_ingredients"
    recipe_version_id: Mapped[UUID] = reference("recipe_versions.id", primary_key=True, index=False)
    ingredient_id: Mapped[UUID] = reference("ingredients.id", primary_key=True)
    quantity: Mapped[Decimal | None] = mapped_column(Numeric(12, 3))
    unit: Mapped[str | None]
    __table_args__ = (
        CheckConstraint(
            "(quantity IS NULL AND unit IS NULL) OR (quantity IS NOT NULL AND quantity > 0 AND unit IS NOT NULL)",
            name="complete_quantity",
        ),
    )


class Supplier(Identified, Record, Base):
    __tablename__ = "suppliers"
    organisation_id: Mapped[UUID] = mapped_column(unique=True)
    organisation_kind: Mapped[str] = mapped_column(server_default="supplier")
    location: Mapped[str]
    __table_args__ = (
        CheckConstraint("organisation_kind = 'supplier'", name="supplier_org"),
        ForeignKeyConstraint(["organisation_id", "organisation_kind"], ["organisations.id", "organisations.kind"], ondelete="RESTRICT"),
    )


class SupplierProduct(Identified, Record, Base):
    __tablename__ = "supplier_products"
    supplier_id: Mapped[UUID] = reference("suppliers.id")
    ingredient_id: Mapped[UUID] = reference("ingredients.id")
    code: Mapped[str]
    category: Mapped[str | None]
    __table_args__ = (UniqueConstraint("supplier_id", "code"),)


class BranchSupplierVersion(Identified, Record, Effective, Base):
    __tablename__ = "branch_supplier_versions"
    branch_id: Mapped[UUID] = reference("branches.id")
    product_id: Mapped[UUID] = reference("supplier_products.id")
    revision: Mapped[int]
    state: Mapped[str]
    recorded_by: Mapped[UUID] = reference("users.id")
    reason: Mapped[str]
    __table_args__ = (
        UniqueConstraint("branch_id", "product_id", "revision"),
        CheckConstraint("revision > 0", name="positive_revision"),
        choices("state", "active", "ended", "unverified"),
        effective_bounds(),
        Index("ix_branch_supplier_history", "branch_id", "effective_from", "recorded_at"),
    )


class ProductBatch(Identified, Record, Base):
    __tablename__ = "product_batches"
    product_id: Mapped[UUID] = reference("supplier_products.id")
    label: Mapped[str]
    origin: Mapped[str | None]
    origin_state: Mapped[str]
    produced_on: Mapped[date | None]
    expires_on: Mapped[date | None]
    __table_args__ = (
        UniqueConstraint("product_id", "label"),
        UniqueConstraint("product_id", "id"),
        choices("origin_state", "known", "unknown", "missing"),
        CheckConstraint("(origin_state = 'known') = (origin IS NOT NULL)", name="origin_presence"),
        CheckConstraint("produced_on <= expires_on", name="date_order"),
    )


class PurchaseOrder(Identified, Record, Base):
    __tablename__ = "purchase_orders"
    branch_id: Mapped[UUID] = reference("branches.id")
    order_ref: Mapped[str]
    __table_args__ = (UniqueConstraint("branch_id", "order_ref"), UniqueConstraint("branch_id", "id"))


class PurchaseRevision(Identified, Record, Effective, Base):
    __tablename__ = "purchase_revisions"
    order_id: Mapped[UUID] = reference("purchase_orders.id")
    revision: Mapped[int]
    product_id: Mapped[UUID] = reference("supplier_products.id")
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 3))
    unit: Mapped[str]
    recorded_by: Mapped[UUID] = reference("users.id")
    reason: Mapped[str]
    __table_args__ = (
        UniqueConstraint("order_id", "revision"),
        CheckConstraint("revision > 0 AND quantity > 0", name="positive_revision_quantity"),
        effective_bounds(),
    )


class Delivery(Identified, Record, Base):
    __tablename__ = "deliveries"
    reference_code: Mapped[str] = mapped_column(unique=True)


class DeliveryRevision(Identified, Record, Effective, Base):
    __tablename__ = "delivery_revisions"
    delivery_id: Mapped[UUID] = reference("deliveries.id")
    revision: Mapped[int]
    product_id: Mapped[UUID] = reference("supplier_products.id")
    batch_id: Mapped[UUID | None] = mapped_column(index=True)
    batch_state: Mapped[str]
    delivered_at: Mapped[datetime] = mapped_column(index=True)
    recorded_by: Mapped[UUID] = reference("users.id")
    reason: Mapped[str]
    __table_args__ = (
        UniqueConstraint("delivery_id", "revision"),
        ForeignKeyConstraint(["product_id", "batch_id"], ["product_batches.product_id", "product_batches.id"], ondelete="RESTRICT"),
        CheckConstraint("revision > 0", name="positive_revision"),
        choices("batch_state", "known", "missing", "unknown"),
        CheckConstraint("(batch_state = 'known') = (batch_id IS NOT NULL)", name="batch_presence"),
        effective_bounds(),
    )


class DeliveryRecipient(Record, Base):
    __tablename__ = "delivery_recipients"
    delivery_revision_id: Mapped[UUID] = reference("delivery_revisions.id", primary_key=True, index=False)
    branch_id: Mapped[UUID] = reference("branches.id", primary_key=True)
    purchase_order_id: Mapped[UUID | None] = mapped_column(index=True)
    purchase_link_state: Mapped[str]
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 3))
    unit: Mapped[str]
    __table_args__ = (
        ForeignKeyConstraint(["branch_id", "purchase_order_id"], ["purchase_orders.branch_id", "purchase_orders.id"], ondelete="RESTRICT"),
        choices("purchase_link_state", "known", "missing", "unknown"),
        CheckConstraint("(purchase_link_state = 'known') = (purchase_order_id IS NOT NULL)", name="purchase_presence"),
        CheckConstraint("quantity > 0", name="positive_quantity"),
    )
