from sqlalchemy.orm import Session
from sqlalchemy import func
from . import models, schemas
from typing import  Optional
from datetime import datetime, timedelta
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def get_product(db: Session, product_id: int):
    return db.query(models.Product).filter(models.Product.id == product_id).first()


def get_customer(db: Session, customer_id: int):
    return db.query(models.Customer).filter(models.Customer.id == customer_id).first()


def get_order(db: Session, order_id: int):
    return db.query(models.Order).filter(models.Order.id == order_id).first()


def create_order(db: Session, order: schemas.OrderCreate, user_id: int):
    db_order = models.Order(
        **order.model_dump(),
        order_number=f"ORD-{datetime.now().strftime('%Y%m%d-%H%M%S')}",
        created_by=user_id,
        status='new'
    )
    db.add(db_order)
    db.commit()
    db.refresh(db_order)
    return db_order


def add_item_to_order(db: Session, order_id: int, product_id: int, quantity: int, user_id: int):
    try:
        # Проверяем заказ
        order = db.query(models.Order).filter(models.Order.id == order_id).first()
        if not order:
            raise ValueError("Order not found")

        if order.status != 'new':
            raise ValueError("Cannot modify order in current status")

        # Проверяем товар
        product = db.query(models.Product).filter(
            models.Product.id == product_id,
            models.Product.is_active == True
        ).first()
        if not product:
            raise ValueError("Product not available")

        # Находим склад с достаточным количеством
        stock = db.query(models.StockBalance).filter(
            models.StockBalance.product_id == product_id,
            models.StockBalance.available_quantity >= quantity
        ).first()

        if not stock:
            raise ValueError("Not enough stock available")

        # Проверяем существующую позицию
        order_item = db.query(models.OrderItem).filter(
            models.OrderItem.order_id == order_id,
            models.OrderItem.product_id == product_id
        ).first()

        if order_item:
            # Обновляем количество
            order_item.quantity += quantity
        else:
            # Создаем новую позицию
            order_item = models.OrderItem(
                order_id=order_id,
                product_id=product_id,
                quantity=quantity,
                unit_price=product.base_price,
                warehouse_id=stock.warehouse_id,
                status='reserved'
            )
            db.add(order_item)

        # Резервируем товар
        stock.reserved_quantity += quantity

        # Создаем запись резервирования
        reservation = models.Reservation(
            order_id=order_id,
            order_item_id=order_item.id,
            product_id=product_id,
            warehouse_id=stock.warehouse_id,
            quantity=quantity,
            status='active',
            expires_at=datetime.now() + timedelta(hours=24)
        )
        db.add(reservation)

        # Обновляем сумму заказа
        update_order_totals(db, order_id)

        db.commit()
        db.refresh(order_item)

        logger.info(f"Added {quantity} units of product {product_id} to order {order_id}")
        return order_item

    except Exception as e:
        db.rollback()
        logger.error(f"Error adding item to order {order_id}: {str(e)}")
        raise ValueError(f"Failed to add item to order: {str(e)}")

    def update_order_totals(db: Session, order_id: int):
        """Обновляет итоговые суммы заказа"""
        order = db.query(models.Order).filter(models.Order.id == order_id).first()
        if order:
            total_amount = db.query(func.sum(models.OrderItem.quantity * models.OrderItem.unit_price)) \
                               .filter(models.OrderItem.order_id == order_id) \
                               .scalar() or 0

            order.total_amount = total_amount
            order.final_amount = total_amount - order.discount_amount
            order.updated_at = func.now()
            db.commit()

    def validate_product_availability(db: Session, product_id: int, quantity: int):
        """Проверяет доступность товара"""
        product = get_product(db, product_id)
        if not product or not product.is_active:
            raise ValueError("Product not available")

        available_stock = db.query(models.StockBalance) \
            .filter(models.StockBalance.product_id == product_id) \
            .all()

        total_available = sum([stock.available_quantity for stock in available_stock])

        if total_available < quantity:
            raise ValueError(f"Not enough stock. Available: {total_available}, Requested: {quantity}")

        return True

    def get_product_availability(db: Session, product_id: int, warehouse_id: Optional[int] = None):
        """Получает информацию о доступности товара"""
        query = db.query(models.StockBalance).filter(models.StockBalance.product_id == product_id)

        if warehouse_id:
            query = query.filter(models.StockBalance.warehouse_id == warehouse_id)

        return query.all()

    def confirm_order(db: Session, order_id: int):
        """Подтверждает заказ и фиксирует резервирование"""
        order = get_order(db, order_id)
        if not order:
            raise ValueError("Order not found")

        if order.status != 'new':
            raise ValueError("Order already processed")

        # Проверяем, что все товары еще доступны
        for item in order.items:
            stock = db.query(models.StockBalance).filter(
                models.StockBalance.product_id == item.product_id,
                models.StockBalance.warehouse_id == item.warehouse_id
            ).first()

            if not stock or stock.available_quantity < item.quantity:
                raise ValueError(f"Not enough stock for product {item.product_id}")

        # Обновляем статус заказа
        order.status = 'confirmed'
        order.updated_at = func.now()

        # Обновляем статус резервирований
        db.query(models.Reservation) \
            .filter(models.Reservation.order_id == order_id) \
            .update({"status": "fulfilled"})

        db.commit()
        db.refresh(order)
        logger.info(f"Order {order_id} confirmed")
        return order

    def cancel_order(db: Session, order_id: int):
        """Отменяет заказ и освобождает резервы"""
        order = get_order(db, order_id)
        if not order:
            raise ValueError("Order not found")

        # Освобождаем резервы
        for item in order.items:
            stock = db.query(models.StockBalance).filter(
                models.StockBalance.product_id == item.product_id,
                models.StockBalance.warehouse_id == item.warehouse_id
            ).first()

            if stock:
                stock.reserved_quantity = max(0, stock.reserved_quantity - item.quantity)

        # Обновляем статус резервирований
        db.query(models.Reservation) \
            .filter(models.Reservation.order_id == order_id) \
            .update({
            "status": "released",
            "released_at": func.now()
        })

        order.status = 'cancelled'
        order.updated_at = func.now()

        db.commit()
        db.refresh(order)
        logger.info(f"Order {order_id} cancelled")
        return order

    def get_top_products(db: Session, period: str = "month", limit: int = 10):
        """Получает топ товаров за период"""
        if period == "month":
            start_date = datetime.now() - timedelta(days=30)
        elif period == "week":
            start_date = datetime.now() - timedelta(days=7)
        else:
            start_date = datetime.now() - timedelta(days=365)

        result = db.query(
            models.Product.id,
            models.Product.name.label('product_name'),
            models.Category.name.label('category_name'),
            func.sum(models.OrderItem.quantity).label('total_sold'),
            func.sum(models.OrderItem.quantity * models.OrderItem.unit_price).label('total_revenue')
        ).join(
            models.OrderItem, models.OrderItem.product_id == models.Product.id
        ).join(
            models.Order, models.Order.id == models.OrderItem.order_id
        ).join(
            models.Category, models.Category.id == models.Product.category_id
        ).filter(
            models.Order.created_at >= start_date,
            models.Order.status.notin_(['cancelled', 'new'])
        ).group_by(
            models.Product.id, models.Product.name, models.Category.name
        ).order_by(
            func.sum(models.OrderItem.quantity).desc()
        ).limit(limit).all()

        return [{
            'product_id': r.id,
            'product_name': r.product_name,
            'category_name': r.category_name,
            'total_sold': r.total_sold or 0,
            'total_revenue': r.total_revenue or 0
        } for r in result]

    def get_low_stock_products(db: Session, warehouse_id: int, threshold: int = 10):
        """Получает товары с низким остатком на складе"""
        return db.query(models.StockBalance) \
            .join(models.Product) \
            .filter(
            models.StockBalance.warehouse_id == warehouse_id,
            models.StockBalance.available_quantity <= threshold,
            models.Product.is_active == True
        ) \
            .all()

    def create_test_data(db: Session):
        """Создает тестовые данные для демонстрации"""
        try:
            # Создаем категории
            electronics = models.Category(name="Бытовая техника", level=0, path="1")
            computers = models.Category(name="Компьютеры", level=0, path="2")

            db.add_all([electronics, computers])
            db.commit()

            # Подкатегории
            tv_category = models.Category(name="Телевизоры", parent_id=electronics.id, level=1, path="1.1")
            fridge_category = models.Category(name="Холодильники", parent_id=electronics.id, level=1, path="1.2")
            laptop_category = models.Category(name="Ноутбуки", parent_id=computers.id, level=1, path="2.1")

            db.add_all([tv_category, fridge_category, laptop_category])
            db.commit()

            # Типы холодильников
            single_chamber = models.Category(name="однокамерные", parent_id=fridge_category.id, level=2, path="1.2.1")
            double_chamber = models.Category(name="двухкамерные", parent_id=fridge_category.id, level=2, path="1.2.2")

            db.add_all([single_chamber, double_chamber])
            db.commit()

            # Создаем товары
            products = [
                models.Product(
                    sku="TV001",
                    name="Телевизор Samsung 55\"",
                    category_id=tv_category.id,
                    base_price=50000.0,
                    weight=15.5,
                    min_stock_level=5
                ),
                models.Product(
                    sku="FRIDGE001",
                    name="Холодильник однокамерный",
                    category_id=single_chamber.id,
                    base_price=25000.0,
                    weight=45.0,
                    min_stock_level=3
                ),
                models.Product(
                    sku="LAPTOP001",
                    name="Ноутбук Dell 17\"",
                    category_id=laptop_category.id,
                    base_price=75000.0,
                    weight=2.5,
                    min_stock_level=10
                )
            ]

            db.add_all(products)
            db.commit()

            # Создаем склад
            warehouse = models.Warehouse(name="Основной склад", address="Москва, ул. Складская, 1")
            db.add(warehouse)
            db.commit()

            # Создаем остатки на складе
            stock_balances = [
                models.StockBalance(
                    product_id=1,
                    warehouse_id=warehouse.id,
                    quantity=20,
                    reserved_quantity=0
                ),
                models.StockBalance(
                    product_id=2,
                    warehouse_id=warehouse.id,
                    quantity=15,
                    reserved_quantity=0
                ),
                models.StockBalance(
                    product_id=3,
                    warehouse_id=warehouse.id,
                    quantity=25,
                    reserved_quantity=0
                )
            ]

            db.add_all(stock_balances)
            db.commit()

            # Создаем тестового клиента
            customer = models.Customer(
                name="Иванов Иван",
                email="ivanov@example.com",
                phone="+79991234567",
                customer_type="individual"
            )

            db.add(customer)
            db.commit()

            logger.info("Test data created successfully")

        except Exception as e:
            db.rollback()
            logger.error(f"Error creating test data: {str(e)}")
            raise

    def cleanup_expired_reservations(db: Session):
        """Очищает просроченные резервирования"""
        try:
            expired = db.query(models.Reservation) \
                .filter(
                models.Reservation.status == 'active',
                models.Reservation.expires_at < datetime.now()
            ) \
                .all()

            for reservation in expired:
                # Освобождаем резерв
                stock = db.query(models.StockBalance) \
                    .filter(
                    models.StockBalance.product_id == reservation.product_id,
                    models.StockBalance.warehouse_id == reservation.warehouse_id
                ) \
                    .first()

                if stock:
                    stock.reserved_quantity = max(0, stock.reserved_quantity - reservation.quantity)

                reservation.status = 'released'
                reservation.released_at = datetime.now()

            db.commit()
            logger.info(f"Cleaned up {len(expired)} expired reservations")

        except Exception as e:
            db.rollback()
            logger.error(f"Error cleaning up expired reservations: {str(e)}")