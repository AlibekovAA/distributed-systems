package database

import (
	"context"
	"database/sql"
	"errors"
	"main/src/models"

	"github.com/lib/pq"
)

var ErrProductHasHistory = errors.New("product has purchase history")

func CreateProduct(ctx context.Context, db DB, product *models.Product) error {
	tx, err := db.BeginTxx(ctx, nil)
	if err != nil {
		return err
	}

	query := `INSERT INTO product (name, description, price, quantity) VALUES ($1, $2, $3, $4) RETURNING id`

	err = tx.QueryRowxContext(ctx, query, product.Name, product.Description, product.Price, product.Quantity).Scan(&product.ID)
	if err != nil {
		return errors.Join(err, tx.Rollback())
	}

	return tx.Commit()
}

func GetProducts(ctx context.Context, db DB) ([]models.Product, error) {
	query := `SELECT id, name, description, price, quantity FROM product WHERE quantity > 0 ORDER BY id`

	var products []models.Product
	err := db.SelectContext(ctx, &products, query)
	if err != nil {
		return nil, err
	}

	return products, err
}

func RecordProductView(ctx context.Context, db DB, email string, productID int64) error {
	var exists bool
	if err := db.GetContext(ctx, &exists, `SELECT EXISTS(SELECT 1 FROM product WHERE id = $1)`, productID); err != nil {
		return err
	}
	if !exists {
		return sql.ErrNoRows
	}
	_, err := db.ExecContext(ctx, `
		INSERT INTO user_interactions (user_id, product_id, event_type)
		SELECT id, $2, 'view' FROM users WHERE email = $1
		ON CONFLICT (user_id, product_id, event_type, event_day) DO NOTHING`, email, productID)
	return err
}

func DeleteProduct(ctx context.Context, db DB, id int) error {
	query := `DELETE FROM product WHERE id=$1`
	result, err := db.ExecContext(ctx, query, id)
	if err != nil {
		var pqError *pq.Error
		if errors.As(err, &pqError) && pqError.Code == "23503" && pqError.Constraint == "fk_history_product" {
			return ErrProductHasHistory
		}
		return err
	}
	rowsAffected, err := result.RowsAffected()
	if err != nil {
		return err
	}
	if rowsAffected == 0 {
		return sql.ErrNoRows
	}

	return nil
}
