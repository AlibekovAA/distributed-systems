package application

import (
	"database/sql"
	"errors"
	"fmt"
	"log"
	database "main/src/db"
	"main/src/models"
	"net/http"
	"strconv"
	"strings"
	"unicode/utf8"

	"github.com/gorilla/mux"
	"github.com/prometheus/client_golang/prometheus"
)

// @Summary Create a new product
// @Tags Products
// @Produce json
// @Security BearerAuth
// @Success 201
// @Router /products [post]
func (app *Application) createProduct(w http.ResponseWriter, r *http.Request) {
	defer trackHTTPRequest(r.Method, "/products").ObserveDuration()

	var product models.Product
	if !decodeJSONBody(w, r, &product) {
		errorCount.WithLabelValues(r.Method, "/products").Inc()
		return
	}
	if err := validateProduct(product); err != nil {
		errorCount.WithLabelValues(r.Method, "/products").Inc()
		writeJSONError(w, err.Error(), http.StatusBadRequest)
		return
	}

	err := database.CreateProduct(r.Context(), app.DB, &product)
	if err != nil {
		errorCount.WithLabelValues(r.Method, "/products").Inc()
		writeJSONError(w, "Failed create product", http.StatusInternalServerError)
		return
	}

	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(http.StatusCreated)
	writeJSON(w, product)
}

// @Summary Get a list of products
// @Tags Products
// @Produce json
// @Security BearerAuth
// @Param email path string true "User email"
// @Success 200 {array} string
// @Router /products/{email} [get]
func (app *Application) getProducts(w http.ResponseWriter, r *http.Request) {
	defer trackHTTPRequest(r.Method, "/products/{email}").ObserveDuration()
	w.Header().Set("Cache-Control", "no-store")

	email, ok := requireOwnEmail(w, r, mux.Vars(r)["email"])
	if !ok {
		errorCount.WithLabelValues(r.Method, "/products/{email}").Inc()
		return
	}

	user, err := database.GetUserByEmail(r.Context(), app.DB, email)
	if err != nil {
		errorCount.WithLabelValues(r.Method, "/products/{email}").Inc()
		if errors.Is(err, sql.ErrNoRows) {
			writeJSONError(w, "User not found", http.StatusNotFound)
		} else {
			writeJSONError(w, "Failed to get user", http.StatusInternalServerError)
		}
		return
	}

	userIDStr := strconv.Itoa(int(user.ID))
	if app.RabbitConn == nil {
		app.writeFallbackProducts(w, r)
		return
	}
	rpcTimer := prometheus.NewTimer(rabbitmqRequestDuration.WithLabelValues(requestQueue))
	channel, err := app.RabbitConn.Channel()
	if err != nil {
		rpcTimer.ObserveDuration()
		app.writeFallbackProducts(w, r)
		return
	}
	defer func() {
		if err := channel.Close(); err != nil {
			log.Printf("Failed to close recommendation channel: %v", err)
		}
	}()
	rabbit := &RabbitMQ{channel: channel}

	correlationID, queueName, err := rabbit.sendRequest(userIDStr, requestIDFromContext(r.Context()))
	if err != nil {
		rpcTimer.ObserveDuration()
		app.writeFallbackProducts(w, r)
		return
	}

	recommendationResponse, err := rabbit.receiveResponse(r.Context(), userIDStr, correlationID, queueName)
	rpcTimer.ObserveDuration()
	if err != nil {
		app.writeFallbackProducts(w, r)
		return
	}

	w.Header().Set("Content-Type", "application/json")
	mode := "general"
	if recommendationResponse.Mode == "personalized" {
		mode = "personalized"
	}
	w.Header().Set("X-Recommendation-Mode", mode)
	writeJSON(w, recommendationResponse.Recommendations)
}

func (app *Application) recordProductView(w http.ResponseWriter, r *http.Request) {
	id, err := strconv.ParseInt(mux.Vars(r)["id"], 10, 64)
	if err != nil || id <= 0 {
		writeJSONError(w, "Invalid product id", http.StatusBadRequest)
		return
	}
	if err := database.RecordProductView(r.Context(), app.DB, authenticatedEmail(r), id); err != nil {
		if errors.Is(err, sql.ErrNoRows) {
			writeJSONError(w, "Product not found", http.StatusNotFound)
		} else {
			writeJSONError(w, "Failed to record product view", http.StatusInternalServerError)
		}
		return
	}
	w.WriteHeader(http.StatusNoContent)
}

func (app *Application) writeFallbackProducts(w http.ResponseWriter, r *http.Request) {
	if r.Context().Err() != nil {
		return
	}
	products, err := database.GetProducts(r.Context(), app.DB)
	if err != nil {
		errorCount.WithLabelValues(r.Method, "/products/{email}").Inc()
		writeJSONError(w, "Failed to get products", http.StatusInternalServerError)
		return
	}
	w.Header().Set("Content-Type", "application/json")
	w.Header().Set("X-Recommendation-Mode", "general")
	writeJSON(w, products)
}

// @Summary Delete a product
// @Tags Products
// @Produce json
// @Security BearerAuth
// @Param id path int true "Product ID"
// @Success 200 {array} string
// @Router /products/{id} [delete]
func (app *Application) deleteProduct(w http.ResponseWriter, r *http.Request) {
	defer trackHTTPRequest(r.Method, "/products/{id}").ObserveDuration()

	id, err := strconv.Atoi(mux.Vars(r)["id"])
	if err != nil {
		errorCount.WithLabelValues(r.Method, "/products/{id}").Inc()
		writeJSONError(w, "Invalid product id", http.StatusBadRequest)
		return
	}
	if id <= 0 {
		errorCount.WithLabelValues(r.Method, "/products/{id}").Inc()
		writeJSONError(w, "Product id must be positive", http.StatusBadRequest)
		return
	}

	err = database.DeleteProduct(r.Context(), app.DB, id)
	if err != nil {
		errorCount.WithLabelValues(r.Method, "/products/{id}").Inc()
		if errors.Is(err, sql.ErrNoRows) {
			writeJSONError(w, "Product not found", http.StatusNotFound)
		} else if errors.Is(err, database.ErrProductHasHistory) {
			writeJSONError(w, "Product has purchase history", http.StatusConflict)
		} else {
			writeJSONError(w, "Failed delete the product", http.StatusInternalServerError)
		}
		return
	}

	if _, err := w.Write([]byte("Product was deleted")); err != nil {
		log.Printf("Failed to write delete response: %v", err)
	}
}

func validateProduct(product models.Product) error {
	name := strings.TrimSpace(product.Name)
	if length := utf8.RuneCountInString(name); length < 1 || length > 255 {
		return fmt.Errorf("product name must contain between 1 and 255 characters")
	}
	if utf8.RuneCountInString(product.Description) > 10000 {
		return fmt.Errorf("product description must not exceed 10000 characters")
	}
	if product.Price < 1 || product.Price > 1000000000 {
		return fmt.Errorf("product price must be between 1 and 1000000000")
	}
	if product.Quantity < 0 || product.Quantity > 1000000 {
		return fmt.Errorf("product quantity must be between 0 and 1000000")
	}
	return nil
}
