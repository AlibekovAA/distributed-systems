package application

import (
	"bytes"
	"context"
	"encoding/json"
	"main/src/config"
	database "main/src/db"
	"main/src/models"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"

	"github.com/golang-jwt/jwt/v5"
	amqp "github.com/rabbitmq/amqp091-go"
	"github.com/stretchr/testify/assert"
	"github.com/stretchr/testify/require"
)

func performRequest(t *testing.T, app *Application, method, path, body, email, role string) *httptest.ResponseRecorder {
	t.Helper()
	request := httptest.NewRequest(method, path, strings.NewReader(body))
	if email != "" {
		authorizeRequest(t, request, email, role)
	}
	response := httptest.NewRecorder()
	app.Router.ServeHTTP(response, request)
	return response
}

func TestProductValidation(t *testing.T) {
	tests := []struct {
		name    string
		product models.Product
		valid   bool
	}{
		{name: "valid", product: models.Product{Name: "Phone", Price: 1, Quantity: 0}, valid: true},
		{name: "blank name", product: models.Product{Name: " ", Price: 1}, valid: false},
		{name: "long name", product: models.Product{Name: strings.Repeat("a", 256), Price: 1}, valid: false},
		{name: "long description", product: models.Product{Name: "x", Description: strings.Repeat("a", 10001), Price: 1}, valid: false},
		{name: "zero price", product: models.Product{Name: "x", Price: 0}, valid: false},
		{name: "high price", product: models.Product{Name: "x", Price: 1000000001}, valid: false},
		{name: "negative quantity", product: models.Product{Name: "x", Price: 1, Quantity: -1}, valid: false},
		{name: "high quantity", product: models.Product{Name: "x", Price: 1, Quantity: 1000001}, valid: false},
	}
	for _, test := range tests {
		t.Run(test.name, func(t *testing.T) {
			err := validateProduct(test.product)
			assert.Equal(t, test.valid, err == nil)
		})
	}
}

func TestRequestBodyValidation(t *testing.T) {
	tests := []struct {
		name   string
		body   string
		status int
	}{
		{name: "broken JSON", body: `{`, status: http.StatusBadRequest},
		{name: "unknown field", body: `{"name":"x","price":1,"quantity":1,"unknown":true}`, status: http.StatusBadRequest},
		{name: "multiple objects", body: `{} {}`, status: http.StatusBadRequest},
		{name: "too large", body: `{"name":"` + strings.Repeat("a", maxJSONBodySize) + `"}`, status: http.StatusRequestEntityTooLarge},
	}
	for _, test := range tests {
		t.Run(test.name, func(t *testing.T) {
			app := setupTestServer(t)
			response := performRequest(t, app, http.MethodPost, "/products", test.body, "admin@example.com", "admin")
			assert.Equal(t, test.status, response.Code)
		})
	}
}

func TestRouterAndCORSMiddleware(t *testing.T) {
	app := setupTestServer(t)
	t.Run("not found", func(t *testing.T) {
		response := performRequest(t, app, http.MethodGet, "/missing", "", "", "")
		assert.Equal(t, http.StatusNotFound, response.Code)
	})
	t.Run("method not allowed", func(t *testing.T) {
		response := performRequest(t, app, http.MethodPatch, "/products", "", "", "")
		assert.Equal(t, http.StatusMethodNotAllowed, response.Code)
	})
	t.Run("preflight", func(t *testing.T) {
		request := httptest.NewRequest(http.MethodOptions, "/products", nil)
		request.Header.Set("Origin", "http://localhost")
		response := httptest.NewRecorder()
		corsMiddleware(app.Router).ServeHTTP(response, request)
		assert.Equal(t, http.StatusOK, response.Code)
		assert.Equal(t, "http://localhost", response.Header().Get("Access-Control-Allow-Origin"))
	})
	t.Run("request id", func(t *testing.T) {
		request := httptest.NewRequest(http.MethodGet, "/products/"+testEmail, nil)
		request.Header.Set("X-Request-ID", "known-id")
		response := httptest.NewRecorder()
		app.Router.ServeHTTP(response, request)
		assert.Equal(t, "known-id", response.Header().Get("X-Request-ID"))
	})
}

func TestAuthenticationRejectsInvalidTokens(t *testing.T) {
	app := setupTestServer(t)
	tests := []struct {
		name  string
		token string
	}{
		{name: "malformed", token: "invalid"},
		{name: "wrong algorithm", token: signedToken(t, jwt.SigningMethodHS384, "access", testEmail, time.Now().Add(time.Hour))},
		{name: "refresh token", token: signedToken(t, jwt.SigningMethodHS256, "refresh", testEmail, time.Now().Add(time.Hour))},
		{name: "expired", token: signedToken(t, jwt.SigningMethodHS256, "access", testEmail, time.Now().Add(-time.Hour))},
		{name: "missing subject", token: signedToken(t, jwt.SigningMethodHS256, "access", "", time.Now().Add(time.Hour))},
	}
	for _, test := range tests {
		t.Run(test.name, func(t *testing.T) {
			request := httptest.NewRequest(http.MethodGet, "/products/"+testEmail, nil)
			request.Header.Set("Authorization", "Bearer "+test.token)
			response := httptest.NewRecorder()
			app.Router.ServeHTTP(response, request)
			assert.Equal(t, http.StatusUnauthorized, response.Code)
		})
	}
}

func signedToken(t *testing.T, method jwt.SigningMethod, tokenType, subject string, expires time.Time) string {
	t.Helper()
	claims := tokenClaims{Type: tokenType, RegisteredClaims: jwt.RegisteredClaims{Subject: subject, ExpiresAt: jwt.NewNumericDate(expires)}}
	token, err := jwt.NewWithClaims(method, claims).SignedString([]byte("test-secret"))
	require.NoError(t, err)
	return token
}

func TestProductHandlerErrorsAndDeleteSuccess(t *testing.T) {
	app := setupTestServer(t)
	createTestUser(t, app, 0)
	tests := []struct {
		name   string
		method string
		path   string
		body   string
		status int
	}{
		{name: "invalid create", method: http.MethodPost, path: "/products", body: `{"name":"","price":1,"quantity":1}`, status: http.StatusBadRequest},
		{name: "invalid id", method: http.MethodDelete, path: "/products/not-number", status: http.StatusBadRequest},
		{name: "non-positive id", method: http.MethodDelete, path: "/products/0", status: http.StatusBadRequest},
		{name: "missing product", method: http.MethodDelete, path: "/products/999", status: http.StatusNotFound},
	}
	for _, test := range tests {
		t.Run(test.name, func(t *testing.T) {
			response := performRequest(t, app, test.method, test.path, test.body, "admin@example.com", "admin")
			assert.Equal(t, test.status, response.Code)
		})
	}
	product := createTestProduct(t, app, 10, 1)
	response := performRequest(t, app, http.MethodDelete, "/products/"+jsonNumber(product.ID), "", "admin@example.com", "admin")
	assert.Equal(t, http.StatusOK, response.Code)
}

func TestOrderHandlersAndHistory(t *testing.T) {
	app := setupTestServer(t)
	user := createTestUser(t, app, 50)
	product := createTestProduct(t, app, 100, 1)

	t.Run("missing product", func(t *testing.T) {
		response := performRequest(t, app, http.MethodPost, "/order/add", `{"product_id":999}`, testEmail, "user")
		assert.Equal(t, http.StatusNotFound, response.Code)
	})
	t.Run("invalid product id", func(t *testing.T) {
		response := performRequest(t, app, http.MethodPost, "/order/add", `{"product_id":0}`, testEmail, "user")
		assert.Equal(t, http.StatusBadRequest, response.Code)
	})

	require.NoError(t, database.AddProductToOrder(context.Background(), app.DB, models.Order{Email: testEmail, ProductID: product.ID}))
	t.Run("out of stock", func(t *testing.T) {
		response := performRequest(t, app, http.MethodPost, "/order/add", `{"product_id":`+jsonNumber(product.ID)+`}`, testEmail, "user")
		assert.Equal(t, http.StatusConflict, response.Code)
	})
	t.Run("get order", func(t *testing.T) {
		response := performRequest(t, app, http.MethodGet, "/order/"+testEmail, "", testEmail, "user")
		assert.Equal(t, http.StatusOK, response.Code)
	})
	t.Run("insufficient funds", func(t *testing.T) {
		response := performRequest(t, app, http.MethodPost, "/order/"+testEmail+"/pay", "", testEmail, "user")
		assert.Equal(t, http.StatusPaymentRequired, response.Code)
	})

	_, err := app.DB.Exec(`UPDATE users SET balance = 100 WHERE id = $1`, user.ID)
	require.NoError(t, err)
	_, err = database.Checkout(context.Background(), app.DB, testEmail)
	require.NoError(t, err)
	t.Run("history", func(t *testing.T) {
		response := performRequest(t, app, http.MethodGet, "/orders/"+testEmail+"/history", "", testEmail, "user")
		require.Equal(t, http.StatusOK, response.Code)
		var history []models.HistoryResponse
		require.NoError(t, json.Unmarshal(response.Body.Bytes(), &history))
		require.Len(t, history, 1)
		assert.Equal(t, int64(100), history[0].TotalPrice)
	})
	t.Run("pay empty order", func(t *testing.T) {
		response := performRequest(t, app, http.MethodPost, "/order/"+testEmail+"/pay", "", testEmail, "user")
		assert.Equal(t, http.StatusNotFound, response.Code)
	})
}

func TestMissingUsersAndInvalidOrderPaths(t *testing.T) {
	app := setupTestServer(t)
	tests := []struct {
		method string
		path   string
		body   string
	}{
		{method: http.MethodGet, path: "/products/" + testEmail},
		{method: http.MethodGet, path: "/order/" + testEmail},
		{method: http.MethodGet, path: "/orders/" + testEmail + "/history"},
	}
	for _, test := range tests {
		response := performRequest(t, app, test.method, test.path, test.body, testEmail, "user")
		assert.Equal(t, http.StatusNotFound, response.Code)
	}
	createTestUser(t, app, 0)
	response := performRequest(t, app, http.MethodDelete, "/order/"+testEmail+"/bad", "", testEmail, "user")
	assert.Equal(t, http.StatusBadRequest, response.Code)
}

func TestRabbitRequestRoundTripAndCancellation(t *testing.T) {
	connection, err := amqp.Dial("amqp://test_user:test_password@rabbitmq-test:5672/")
	require.NoError(t, err)
	t.Cleanup(func() { require.NoError(t, connection.Close()) })
	channel, err := connection.Channel()
	require.NoError(t, err)
	t.Cleanup(func() { require.NoError(t, channel.Close()) })
	rabbit := &RabbitMQ{channel: channel}
	require.NoError(t, rabbit.initializeRequestQueue())
	_, err = channel.QueuePurge(requestQueue, false)
	require.NoError(t, err)
	t.Cleanup(func() { _, _ = channel.QueuePurge(requestQueue, false) })

	correlationID, replyQueue, err := rabbit.sendRequest("7", "known-request")
	require.NoError(t, err)
	message, ok, err := channel.Get(requestQueue, true)
	require.NoError(t, err)
	require.True(t, ok)
	assert.Equal(t, correlationID, message.CorrelationId)
	require.NoError(t, channel.Publish("", replyQueue, false, false, amqp.Publishing{
		CorrelationId: correlationID,
		Body:          []byte(`{"user_id":7,"recommendations":[]}`),
	}))
	recommendationResponse, err := rabbit.receiveResponse(context.Background(), "7", correlationID, replyQueue)
	require.NoError(t, err)
	assert.Equal(t, int64(7), recommendationResponse.UserID)
	assert.Empty(t, recommendationResponse.Recommendations)

	_, canceledQueue, err := rabbit.sendRequest("8", "")
	require.NoError(t, err)
	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	_, err = rabbit.receiveResponse(ctx, "8", "missing", canceledQueue)
	assert.ErrorIs(t, err, context.Canceled)
}

func TestConfigureAndGracefulShutdown(t *testing.T) {
	app := NewApplication()
	cfg := &config.Config{
		Database:     config.DatabaseConfig{URI: "postgresql://test_user:test_password@postgres-test:5432/test_db?sslmode=disable"},
		Addr:         "127.0.0.1:0",
		RabbitMQURL:  "amqp://test_user:test_password@rabbitmq-test:5672/",
		JWTSecret:    "test-secret",
		JWTAlgorithm: "HS256",
	}
	require.NoError(t, app.Configure(context.Background(), cfg))
	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	app.Run(ctx)
	assert.Error(t, app.DB.Ping())
}

func TestGetProductsUsesRabbitRecommendation(t *testing.T) {
	app := setupTestServer(t)
	user := createTestUser(t, app, 0)
	product := createTestProduct(t, app, 100, 1)
	product.Categories = []string{"A"}
	product.SimilarityScore = 0.7
	connection, err := amqp.Dial("amqp://test_user:test_password@rabbitmq-test:5672/")
	require.NoError(t, err)
	t.Cleanup(func() { require.NoError(t, connection.Close()) })
	app.RabbitConn = connection

	responder, err := connection.Channel()
	require.NoError(t, err)
	t.Cleanup(func() { require.NoError(t, responder.Close()) })
	_, err = responder.QueueDeclare(requestQueue, true, false, false, false, nil)
	require.NoError(t, err)
	_, err = responder.QueuePurge(requestQueue, false)
	require.NoError(t, err)
	messages, err := responder.Consume(requestQueue, "test-responder", true, false, false, false, nil)
	require.NoError(t, err)
	responseSent := make(chan error, 1)
	go func() {
		message := <-messages
		body, marshalErr := json.Marshal(models.RecommendationResponse{
			UserID:          user.ID,
			Recommendations: []models.Product{product},
			Mode:            "personalized",
		})
		if marshalErr != nil {
			responseSent <- marshalErr
			return
		}
		responseSent <- responder.Publish("", message.ReplyTo, false, false, amqp.Publishing{
			CorrelationId: message.CorrelationId,
			Body:          body,
		})
	}()

	response := performRequest(t, app, http.MethodGet, "/products/"+testEmail, "", testEmail, "user")
	require.NoError(t, <-responseSent)
	require.Equal(t, http.StatusOK, response.Code)
	assert.Equal(t, "personalized", response.Header().Get("X-Recommendation-Mode"))
	var products []models.Product
	require.NoError(t, json.Unmarshal(response.Body.Bytes(), &products))
	require.Len(t, products, 1)
	assert.Equal(t, product.ID, products[0].ID)
	assert.Equal(t, product.Categories, products[0].Categories)
	assert.Equal(t, product.SimilarityScore, products[0].SimilarityScore)
}

func TestHandlerFailureAndOwnershipBranches(t *testing.T) {
	t.Run("forbidden order paths", func(t *testing.T) {
		app := setupTestServer(t)
		paths := []struct {
			method string
			path   string
			body   string
		}{
			{http.MethodGet, "/order/other@example.com", ""},
			{http.MethodDelete, "/order/other@example.com/1", ""},
			{http.MethodPost, "/order/other@example.com/pay", ""},
			{http.MethodPost, "/order/other@example.com/clear", ""},
			{http.MethodGet, "/orders/other@example.com/history", ""},
		}
		for _, path := range paths {
			response := performRequest(t, app, path.method, path.path, path.body, testEmail, "user")
			assert.Equal(t, http.StatusForbidden, response.Code)
		}
	})

	t.Run("missing checkout user", func(t *testing.T) {
		app := setupTestServer(t)
		response := performRequest(t, app, http.MethodPost, "/order/"+testEmail+"/pay", "", testEmail, "user")
		assert.Equal(t, http.StatusNotFound, response.Code)
	})

	t.Run("database unavailable", func(t *testing.T) {
		app := setupTestServer(t)
		require.NoError(t, app.DB.Close())
		requests := []struct {
			method string
			path   string
			body   string
		}{
			{http.MethodGet, "/products/" + testEmail, ""},
			{http.MethodGet, "/order/" + testEmail, ""},
			{http.MethodDelete, "/order/" + testEmail + "/1", ""},
			{http.MethodPost, "/order/" + testEmail + "/clear", ""},
			{http.MethodGet, "/orders/" + testEmail + "/history", ""},
		}
		for _, request := range requests {
			response := performRequest(t, app, request.method, request.path, request.body, testEmail, "user")
			assert.Equal(t, http.StatusInternalServerError, response.Code)
		}
	})
}

func TestDecodeJSONBodySuccess(t *testing.T) {
	request := httptest.NewRequest(http.MethodPost, "/", bytes.NewBufferString(`{"name":"ok"}`))
	response := httptest.NewRecorder()
	var body struct {
		Name string `json:"name"`
	}
	assert.True(t, decodeJSONBody(response, request, &body))
	assert.Equal(t, "ok", body.Name)
}
