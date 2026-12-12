package models

import (
	"time"
)

type User struct {
	ID             int64     `db:"id" json:"id"`
	Email          string    `db:"email" json:"email"`
	HashedPassword string    `db:"hashed_password" json:"-"`
	Name           string    `db:"name" json:"name"`
	Balance        int64     `db:"balance" json:"balance"`
	CreatedAt      time.Time `db:"created_at" json:"created_at"`
}

type Product struct {
	ID              int64    `db:"id" json:"id"`
	Name            string   `db:"name" json:"name"`
	Description     string   `db:"description" json:"description"`
	Price           int64    `db:"price" json:"price"`
	Quantity        int      `db:"quantity" json:"quantity"`
	Categories      []string `json:"categories,omitempty"`
	SimilarityScore float64  `json:"similarity_score,omitempty"`
}

type Order struct {
	ID        int64  `db:"id" json:"id"`
	Email     string `db:"email" json:"email"`
	ProductID int64  `db:"product_id" json:"product_id"`
}

type HistoryResponse struct {
	OrderNumber int64     `json:"order_number"`
	Items       []Product `json:"items"`
	TotalPrice  int64     `json:"total_price"`
}

type RecommendationResponse struct {
	UserID          int64     `json:"user_id"`
	Recommendations []Product `json:"recommendations"`
	Mode            string    `json:"mode"`
}
