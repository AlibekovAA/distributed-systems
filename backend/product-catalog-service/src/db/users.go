package database

import (
	"context"
	"errors"
	"main/src/models"
)

func CreateUser(ctx context.Context, db DB, user models.User) error {
	tx, err := db.BeginTxx(ctx, nil)
	if err != nil {
		return err
	}

	query := `INSERT INTO users (name, email, hashed_password, balance) VALUES ($1, $2, $3, $4) RETURNING id`

	err = tx.QueryRowxContext(ctx, query, user.Name, user.Email, user.HashedPassword, user.Balance).Scan(&user.ID)
	if err != nil {
		return errors.Join(err, tx.Rollback())
	}

	return tx.Commit()
}

func GetUserByEmail(ctx context.Context, db DB, email string) (models.User, error) {
	query := `SELECT id, email, hashed_password, name, balance, created_at FROM users WHERE email = $1`

	var user models.User
	err := db.GetContext(ctx, &user, query, email)
	if err != nil {
		return models.User{}, err
	}

	return user, nil
}
