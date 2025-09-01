from sqlalchemy import Column, Integer, String, Float, Boolean, DateTime, ForeignKey, Text, CheckConstraint, \
    UniqueConstraint
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func, expression
from sqlalchemy.dialects.postgresql import JSONB
from .database import Base
from datetime import datetime, timedelta


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String(100), unique=True, nullable=False)
    email = Column(String(255), unique=True, nullable=False)
    hashed_password = Column(String(255), nullable=False)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=func.now())

    orders = relationship("Order", back_populates="created_by_user")


class Customer(Base):
    __tablename__ = "customers"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(255), nullable=False)
    legal_name = Column(String(255))
    inn = Column(String(20))
    address = Column(Text)
    phone = Column(String(20))
    email = Column(String(255))
    customer_type = Column(String(20), CheckConstraint("customer_type IN ('individual', 'legal')"))
    discount = Column(Float, default=0)
    credit_limit = Column(Float, default=0)
    created_at = Column(DateTime, default=func.now())
    updated_at = Column(DateTime, default=func.now(), onupdate=func.now())

    orders = relationship("Order", back_populates="customer")


class Warehouse(Base):
    __tablename__ = "warehouses"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(255), nullable=False)
    address = Column(Text)
    is_active = Column(Boolean, default=True)

    stock_balances = relationship("StockBalance", back_populates="warehouse")
    orders = relationship("Order", back_populates="warehouse")


class Category(Base):
    __tablename__ = "categories"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(255), nullable=False)
    parent_id = Column(Integer, ForeignKey("categories.id"))
    level = Column(Integer, default=0)
    path = Column(String(1000))
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=func.now())

    products = relationship("Product", back_populates="category")
    children = relationship("Category")


class Product(Base):
    __tablename__ = "products"

    id = Column(Integer, primary_key=True, index=True)
    sku = Column(String(100), unique=True, nullable=False)
    name = Column(String(255), nullable=False)
    description = Column(Text)
    category_id = Column(Integer, ForeignKey("categories.id"), nullable=False)
    base_price = Column(Float, nullable=False)
    weight = Column(Float)
    volume = Column(Float)
    min_stock_level = Column(Integer, default=0)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=func.now())
    updated_at = Column(DateTime, default=func.now(), onupdate=func.now())

    category = relationship("Category", back_populates="products")
    stock_balances = relationship("StockBalance", back_populates="product")
    order_items = relationship("OrderItem", back_populates="product")


class StockBalance(Base):
    __tablename__ = "stock_balances"

    id = Column(Integer, primary_key=True, index=True)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False)
    warehouse_id = Column(Integer, ForeignKey("warehouses.id"), nullable=False)
    quantity = Column(Integer, default=0)
    reserved_quantity = Column(Integer, default=0)
    available_quantity = Column(Integer,
                                computed=expression.column_property(quantity - reserved_quantity),
                                persisted=True
                                )
    last_updated = Column(DateTime, default=func.now(), onupdate=func.now())

    product = relationship("Product", back_populates="stock_balances")
    warehouse = relationship("Warehouse", back_populates="stock_balances")

    __table_args__ = (
        UniqueConstraint('product_id', 'warehouse_id', name='uq_stock_product_warehouse'),
        CheckConstraint('quantity >= 0', name='chk_quantity_positive'),
        CheckConstraint('reserved_quantity >= 0', name='chk_reserved_positive'),
    )


class Order(Base):
    __tablename__ = "orders"

    id = Column(Integer, primary_key=True, index=True)
    order_number = Column(String(50), unique=True, nullable=False)
    customer_id = Column(Integer, ForeignKey("customers.id"), nullable=False)
    status = Column(String(20), default='new',
                    CheckConstraint(
                        "status IN ('new', 'processing', 'confirmed', 'shipped', 'delivered', 'cancelled')"))
    total_amount = Column(Float, default=0)
    discount_amount = Column(Float, default=0)
    final_amount = Column(Float, default=0)
    warehouse_id = Column(Integer, ForeignKey("warehouses.id"))
    created_by = Column(Integer, ForeignKey("users.id"))
    created_at = Column(DateTime, default=func.now())
    updated_at = Column(DateTime, default=func.now(), onupdate=func.now())

    customer = relationship("Customer", back_populates="orders")
    warehouse = relationship("Warehouse", back_populates="orders")
    created_by_user = relationship("User", back_populates="orders")
    items = relationship("OrderItem", back_populates="order", cascade="all, delete-orphan")
    reservations = relationship("Reservation", back_populates="order")


class OrderItem(Base):
    __tablename__ = "order_items"

    id = Column(Integer, primary_key=True, index=True)
    order_id = Column(Integer, ForeignKey("orders.id"), nullable=False)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False)
    quantity = Column(Integer, nullable=False)
    unit_price = Column(Float, nullable=False)
    total_price = Column(Float,
                         computed=expression.column_property(quantity * unit_price),
                         persisted=True
                         )
    warehouse_id = Column(Integer, ForeignKey("warehouses.id"))
    status = Column(String(20), default='reserved',
                    CheckConstraint("status IN ('reserved', 'picked', 'packed', 'shipped')"))

    order = relationship("Order", back_populates="items")
    product = relationship("Product", back_populates="order_items")
    warehouse = relationship("Warehouse")
    reservations = relationship("Reservation", back_populates="order_item")

    __table_args__ = (
        UniqueConstraint('order_id', 'product_id', name='uq_order_product'),
        CheckConstraint('quantity > 0', name='chk_quantity_positive'),
    )


class Reservation(Base):
    __tablename__ = "reservations"

    id = Column(Integer, primary_key=True, index=True)
    order_id = Column(Integer, ForeignKey("orders.id"), nullable=False)
    order_item_id = Column(Integer, ForeignKey("order_items.id"), nullable=False)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False)
    warehouse_id = Column(Integer, ForeignKey("warehouses.id"), nullable=False)
    quantity = Column(Integer, nullable=False)
    status = Column(String(20), default='active',
                    CheckConstraint("status IN ('active', 'released', 'fulfilled')"))
    created_at = Column(DateTime, default=func.now())
    expires_at = Column(DateTime, default=lambda: datetime.now() + timedelta(hours=24))
    released_at = Column(DateTime)

    order = relationship("Order", back_populates="reservations")
    order_item = relationship("OrderItem", back_populates="reservations")

    __table_args__ = (
        CheckConstraint('quantity > 0', name='chk_quantity_positive'),
    )


class StockMovement(Base):
    __tablename__ = "stock_movements"

    id = Column(Integer, primary_key=True, index=True)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False)
    warehouse_id = Column(Integer, ForeignKey("warehouses.id"), nullable=False)
    movement_type = Column(String(20),
                           CheckConstraint("movement_type IN ('incoming', 'outgoing', 'transfer', 'adjustment')"))
    quantity = Column(Integer, nullable=False)
    reference_id = Column(Integer)
    reference_type = Column(String(50))
    reason = Column(String(255))
    created_by = Column(Integer, ForeignKey("users.id"))
    created_at = Column(DateTime, default=func.now())


class PriceHistory(Base):
    __tablename__ = "price_history"

    id = Column(Integer, primary_key=True, index=True)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False)
    price = Column(Float, nullable=False)
    valid_from = Column(DateTime, nullable=False, default=func.now())
    valid_to = Column(DateTime)
    created_by = Column(Integer, ForeignKey("users.id"))
    created_at = Column(DateTime, default=func.now())


class AuditLog(Base):
    __tablename__ = "audit_log"

    id = Column(Integer, primary_key=True, index=True)
    table_name = Column(String(100), nullable=False)
    record_id = Column(Integer, nullable=False)
    action = Column(String(10), CheckConstraint("action IN ('INSERT', 'UPDATE', 'DELETE')"))
    old_values = Column(JSONB)
    new_values = Column(JSONB)
    changed_by = Column(Integer, ForeignKey("users.id"))
    changed_at = Column(DateTime, default=func.now())