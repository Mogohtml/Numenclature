from datetime import datetime
from typing import List, Dict, Any

from fastapi import FastAPI, HTTPException, Depends, Query
from sqlalchemy.orm import Session
from starlette.responses import Response

from . import models, schemas, crud, utils
from .database import SessionLocal, engine, get_redis

models.Base.metadata.create_all(bind=engine)

app = FastAPI(title="Order Service API")

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

@app.post("/orders/{order_id}/items/", response_model=schemas.OrderItem)
def add_item_to_order(
    order_id: int,
    item: schemas.OrderItemCreate,
    db: Session = Depends(get_db)
):
    try:
        return crud.add_item_to_order(db, order_id, item.product_id, item.quantity)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail="Internal server error")



@app.get("/categories/tree", response_model=List[Dict[str, Any]])
def get_categories_tree(db: Session = Depends(get_db)):
    """Возвращает дерево категорий с количеством товаров"""
    return utils.get_category_tree(db)


@app.get("/customers/{customer_id}/stats")
def get_customer_stats(
        customer_id: int,
        db: Session = Depends(get_db)
):
    """Статистика по заказам клиента"""
    customer = crud.get_customer(db, customer_id)
    if not customer:
        raise HTTPException(status_code=404, detail="Customer not found")

    stats = utils.calculate_order_stats(db, customer_id)
    return {
        'customer_id': customer_id,
        'customer_name': customer.name,
        **stats
    }


@app.get("/inventory/alerts")
def get_inventory_alerts(db: Session = Depends(get_db)):
    """Получает предупреждения о низких остатках"""
    return utils.check_inventory_alerts(db)


@app.get("/reports/orders-csv")
def export_orders_csv(
        start_date: datetime = Query(..., description="Start date (YYYY-MM-DD)"),
        end_date: datetime = Query(..., description="End date (YYYY-MM-DD)"),
        db: Session = Depends(get_db)
):
    """Экспорт заказов в CSV"""
    try:
        csv_data = utils.export_orders_to_csv(db, start_date, end_date)
        return Response(
            content=csv_data,
            media_type="text/csv",
            headers={"Content-Disposition": "attachment; filename=orders_export.csv"}
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Export failed: {str(e)}")


@app.post("/admin/test-data")
def create_test_data_endpoint(db: Session = Depends(get_db)):
    """Создает тестовые данные (только для разработки)"""
    try:
        crud.create_test_data(db)
        return {"message": "Test data created successfully"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to create test data: {str(e)}")


@app.post("/admin/cleanup-reservations")
def cleanup_reservations_endpoint(db: Session = Depends(get_db)):
    """Очищает просроченные резервирования"""
    try:
        crud.cleanup_expired_reservations(db)
        return {"message": "Expired reservations cleaned up"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Cleanup failed: {str(e)}")


# Scheduled task endpoint (для вызова из cron или task scheduler)
@app.post("/scheduled/daily-tasks")
def run_daily_tasks(db: Session = Depends(get_db)):
    """Запускает ежедневные scheduled tasks"""
    try:
        utils.schedule_daily_tasks(db)
        return {"message": "Daily tasks completed successfully"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Daily tasks failed: {str(e)}")


# Health check с проверкой БД
@app.get("/health/detailed")
def detailed_health_check(db: Session = Depends(get_db)):
    """Подробная проверка здоровья системы"""
    try:
        # Проверяем соединение с БД
        db.execute("SELECT 1")

        # Проверяем Redis
        redis_client = get_redis()
        redis_client.ping()

        # Базовая статистика
        stats = {
            "database": "connected",
            "redis": "connected",
            "total_products": db.query(models.Product).count(),
            "total_orders": db.query(models.Order).count(),
            "total_customers": db.query(models.Customer).count(),
            "timestamp": datetime.now().isoformat()
        }

        return stats

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Health check failed: {str(e)}")