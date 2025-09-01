from sqlalchemy.orm import Session
from . import models
from datetime import datetime, timedelta
import logging
from typing import List, Dict, Any

logger = logging.getLogger(__name__)


def generate_order_number() -> str:
    """Генерирует уникальный номер заказа"""
    return f"ORD-{datetime.now().strftime('%Y%m%d-%H%M%S')}"


def calculate_order_stats(db: Session, customer_id: int) -> Dict[str, Any]:
    """Рассчитывает статистику по заказам клиента"""
    stats = db.query(
        func.count(models.Order.id).label('total_orders'),
        func.sum(models.Order.final_amount).label('total_spent'),
        func.max(models.Order.created_at).label('last_order_date')
    ).filter(
        models.Order.customer_id == customer_id,
        models.Order.status != 'cancelled'
    ).first()

    return {
        'total_orders': stats.total_orders or 0,
        'total_spent': stats.total_spent or 0,
        'last_order_date': stats.last_order_date
    }


def get_category_tree(db: Session, parent_id: int = None) -> List[Dict[str, Any]]:
    """Возвращает дерево категорий"""
    query = db.query(models.Category)
    if parent_id is None:
        query = query.filter(models.Category.parent_id.is_(None))
    else:
        query = query.filter(models.Category.parent_id == parent_id)

    categories = query.all()

    result = []
    for category in categories:
        category_data = {
            'id': category.id,
            'name': category.name,
            'level': category.level,
            'product_count': db.query(models.Product) \
                .filter(models.Product.category_id == category.id) \
                .count(),
            'children': get_category_tree(db, category.id)
        }
        result.append(category_data)

    return result


def check_inventory_alerts(db: Session) -> List[Dict[str, Any]]:
    """Проверяет низкие остатки на всех складах"""
    alerts = []

    low_stock_items = db.query(models.StockBalance) \
        .join(models.Product) \
        .filter(
        models.StockBalance.available_quantity <= models.Product.min_stock_level,
        models.Product.is_active == True
    ) \
        .all()

    for item in low_stock_items:
        alerts.append({
            'product_id': item.product_id,
            'product_name': item.product.name,
            'warehouse_id': item.warehouse_id,
            'warehouse_name': item.warehouse.name,
            'available_quantity': item.available_quantity,
            'min_stock_level': item.product.min_stock_level
        })

    return alerts


def export_orders_to_csv(db: Session, start_date: datetime, end_date: datetime) -> str:
    """Экспортирует заказы в CSV формат"""
    import csv
    from io import StringIO

    orders = db.query(models.Order) \
        .filter(
        models.Order.created_at.between(start_date, end_date),
        models.Order.status != 'cancelled'
    ) \
        .all()

    output = StringIO()
    writer = csv.writer(output)

    # Заголовок
    writer.writerow([
        'Order Number', 'Customer', 'Status', 'Total Amount',
        'Created At', 'Items Count'
    ])

    # Данные
    for order in orders:
        items_count = db.query(func.sum(models.OrderItem.quantity)) \
                          .filter(models.OrderItem.order_id == order.id) \
                          .scalar() or 0

        writer.writerow([
            order.order_number,
            order.customer.name,
            order.status,
            order.final_amount,
            order.created_at.strftime('%Y-%m-%d %H:%M:%S'),
            items_count
        ])

    return output.getvalue()


def schedule_daily_tasks(db: Session):
    """Ежедневные scheduled tasks"""
    try:
        # Очистка просроченных резервирований
        cleanup_expired_reservations(db)

        # Проверка низких остатков
        alerts = check_inventory_alerts(db)
        if alerts:
            logger.warning(f"Inventory alerts: {len(alerts)} items below minimum stock level")

        # Прочие ежедневные задачи...

    except Exception as e:
        logger.error(f"Error in daily tasks: {str(e)}")