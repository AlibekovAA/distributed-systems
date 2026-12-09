package database

import (
	"context"
	"main/src/config"
	"main/src/models"
	"testing"

	"github.com/stretchr/testify/assert"
	"github.com/stretchr/testify/require"
)

func TestOpenDBAndCancelledContext(t *testing.T) {
	db, err := OpenDB(&config.DatabaseConfig{URI: "postgresql://test_user:test_password@postgres-test:5432/test_db?sslmode=disable"})
	require.NoError(t, err)
	t.Cleanup(func() { require.NoError(t, db.Close()) })
	require.NoError(t, db.Ping())
	assert.Equal(t, 10, db.Stats().MaxOpenConnections)

	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	_, err = GetProducts(ctx, db)
	assert.ErrorIs(t, err, context.Canceled)
}

func TestSortedProductIDs(t *testing.T) {
	assert.Equal(t, []int64{1, 2, 3}, sortedProductIDs(map[int64]int{3: 1, 1: 2, 2: 1}))
}

func TestTransactionalOperationsHonorCancelledContext(t *testing.T) {
	db, err := OpenDB(&config.DatabaseConfig{URI: "postgresql://test_user:test_password@postgres-test:5432/test_db?sslmode=disable"})
	require.NoError(t, err)
	t.Cleanup(func() { require.NoError(t, db.Close()) })
	ctx, cancel := context.WithCancel(context.Background())
	cancel()

	tests := []struct {
		name string
		run  func() error
	}{
		{name: "create user", run: func() error { return CreateUser(ctx, db, models.User{Email: "x@example.com"}) }},
		{name: "create product", run: func() error { return CreateProduct(ctx, db, &models.Product{Name: "x", Price: 1}) }},
		{name: "add product", run: func() error { return AddProductToOrder(ctx, db, models.Order{Email: "x@example.com", ProductID: 1}) }},
		{name: "delete product from order", run: func() error {
			return DeleteProductFromOrder(ctx, db, models.Order{Email: "x@example.com", ProductID: 1})
		}},
		{name: "clear cart", run: func() error { return ClearUserCart(ctx, db, "x@example.com") }},
		{name: "checkout", run: func() error { _, checkoutErr := Checkout(ctx, db, "x@example.com"); return checkoutErr }},
	}
	for _, test := range tests {
		t.Run(test.name, func(t *testing.T) {
			assert.ErrorIs(t, test.run(), context.Canceled)
		})
	}
}
