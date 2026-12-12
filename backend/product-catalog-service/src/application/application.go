package application

import (
	"context"
	"errors"
	"fmt"
	"log"
	"main/src/config"
	database "main/src/db"
	"net/http"
	"sync"
	"time"

	"github.com/gorilla/mux"
	_ "github.com/lib/pq"
	"github.com/prometheus/client_golang/prometheus"
	"github.com/prometheus/client_golang/prometheus/promhttp"
	amqp "github.com/rabbitmq/amqp091-go"
	httpSwagger "github.com/swaggo/http-swagger"
)

var metricsOnce sync.Once

var (
	requestCount = prometheus.NewCounterVec(
		prometheus.CounterOpts{
			Name: "product_http_requests_total",
			Help: "Total number of HTTP requests",
		},
		[]string{"method", "endpoint"},
	)

	requestDuration = prometheus.NewHistogramVec(
		prometheus.HistogramOpts{
			Name:    "product_http_request_duration_seconds",
			Help:    "Duration of HTTP requests",
			Buckets: []float64{0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10},
		},
		[]string{"method", "endpoint"},
	)

	errorCount = prometheus.NewCounterVec(
		prometheus.CounterOpts{
			Name: "product_http_errors_total",
			Help: "Total number of HTTP errors",
		},
		[]string{"method", "endpoint"},
	)

	rabbitmqRequestsTotal = prometheus.NewCounterVec(
		prometheus.CounterOpts{
			Name: "product_rabbitmq_requests_total",
			Help: "Total number of RabbitMQ requests",
		},
		[]string{"queue"},
	)

	rabbitmqResponsesTotal = prometheus.NewCounterVec(
		prometheus.CounterOpts{
			Name: "rabbitmq_responses_total",
			Help: "Total number of RabbitMQ responses",
		},
		[]string{"queue"},
	)

	rabbitmqRequestDuration = prometheus.NewHistogramVec(
		prometheus.HistogramOpts{
			Name:    "rabbitmq_request_duration_seconds",
			Help:    "Duration of RabbitMQ requests",
			Buckets: []float64{0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10},
		},
		[]string{"queue"},
	)

	rabbitmqErrorsTotal = prometheus.NewCounterVec(
		prometheus.CounterOpts{
			Name: "rabbitmq_errors_total",
			Help: "Total number of RabbitMQ errors",
		},
		[]string{"queue"},
	)
)

func initMetrics() {
	metricsOnce.Do(func() {
		prometheus.MustRegister(requestCount)
		prometheus.MustRegister(requestDuration)
		prometheus.MustRegister(errorCount)
		prometheus.MustRegister(rabbitmqRequestsTotal)
		prometheus.MustRegister(rabbitmqResponsesTotal)
		prometheus.MustRegister(rabbitmqRequestDuration)
		prometheus.MustRegister(rabbitmqErrorsTotal)
	})
}

func trackHTTPRequest(method string, endpoint string) *prometheus.Timer {
	requestCount.WithLabelValues(method, endpoint).Inc()
	return prometheus.NewTimer(requestDuration.WithLabelValues(method, endpoint))
}

type Application struct {
	DB           database.DB
	Router       *mux.Router
	Addr         string
	RabbitConn   *amqp.Connection
	JWTSecret    string
	JWTAlgorithm string
}

func NewApplication() *Application {
	return &Application{
		Router: mux.NewRouter(),
	}
}

func (app *Application) Configure(ctx context.Context, cfg *config.Config) error {
	db, err := database.OpenDB(&cfg.Database)
	if err != nil {
		return fmt.Errorf("open database: %w", err)
	}
	if err := db.PingContext(ctx); err != nil {
		return errors.Join(fmt.Errorf("ping database: %w", err), db.Close())
	}

	app.DB = db
	app.Addr = cfg.Addr
	app.JWTSecret = cfg.JWTSecret
	app.JWTAlgorithm = cfg.JWTAlgorithm

	conn, err := amqp.Dial(cfg.RabbitMQURL)
	if err != nil {
		return errors.Join(fmt.Errorf("connect to RabbitMQ: %w", err), db.Close())
	}

	app.RabbitConn = conn

	return nil
}

func (app *Application) Run(ctx context.Context) {
	initMetrics()
	app.RegisterHandlers()
	apiServer := &http.Server{
		Addr:              app.Addr,
		Handler:           corsMiddleware(app.Router),
		ReadHeaderTimeout: 5 * time.Second,
		ReadTimeout:       10 * time.Second,
		WriteTimeout:      15 * time.Second,
		IdleTimeout:       60 * time.Second,
	}
	metricsServer := &http.Server{
		Addr:              ":8081",
		Handler:           promhttp.Handler(),
		ReadHeaderTimeout: 5 * time.Second,
		ReadTimeout:       10 * time.Second,
		WriteTimeout:      10 * time.Second,
		IdleTimeout:       60 * time.Second,
	}
	serverErr := make(chan error, 2)

	go func() {
		log.Println("Starting metrics server on :8081")
		if err := metricsServer.ListenAndServe(); err != nil && err != http.ErrServerClosed {
			serverErr <- fmt.Errorf("metrics server: %w", err)
		}
	}()

	go func() {
		log.Printf("Product-catalog-service running on %s", app.Addr)
		if err := apiServer.ListenAndServe(); err != nil && err != http.ErrServerClosed {
			serverErr <- fmt.Errorf("API server: %w", err)
		}
	}()

	select {
	case err := <-serverErr:
		log.Printf("Product-catalog-service stopped unexpectedly: %v", err)
	case <-ctx.Done():
		log.Println("Shutting down product-catalog-service")
	}

	shutdownCtx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()
	if err := apiServer.Shutdown(shutdownCtx); err != nil {
		log.Printf("API server shutdown failed: %v", err)
	}
	if err := metricsServer.Shutdown(shutdownCtx); err != nil {
		log.Printf("Metrics server shutdown failed: %v", err)
	}
	if app.RabbitConn != nil {
		if err := app.RabbitConn.Close(); err != nil {
			log.Printf("RabbitMQ connection close failed: %v", err)
		}
	}
	if app.DB != nil {
		if err := app.DB.Close(); err != nil {
			log.Printf("Database close failed: %v", err)
		}
	}
	log.Println("Product-catalog-service stopped")
}

// @title Online Store API
// @version 1.0
// @description API for managing goods and orders
// @host localhost:8080
// @BasePath /
// @securityDefinitions.apikey BearerAuth
// @in header
// @name Authorization
func (app *Application) RegisterHandlers() {
	app.Router.Use(requestIDMiddleware)
	app.Router.NotFoundHandler = http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		writeJSONError(w, "Not found", http.StatusNotFound)
	})
	app.Router.MethodNotAllowedHandler = http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		writeJSONError(w, "Method not allowed", http.StatusMethodNotAllowed)
	})
	//метрики
	app.Router.Handle("/metrics", promhttp.Handler())

	protected := app.Router.NewRoute().Subrouter()
	protected.Use(app.authenticate)

	// товары
	protected.HandleFunc("/products/{email}", app.getProducts).Methods("GET")
	protected.HandleFunc("/products/{id}/view", app.recordProductView).Methods("POST")
	protected.Handle("/products", app.requireAdmin(http.HandlerFunc(app.createProduct))).Methods("POST")
	protected.Handle("/products/{id}", app.requireAdmin(http.HandlerFunc(app.deleteProduct))).Methods("DELETE")

	// Заказ (корзина)
	protected.HandleFunc("/order/add", app.addToOrder).Methods("POST")
	protected.HandleFunc("/order/{email}", app.getOrder).Methods("GET")
	protected.HandleFunc("/order/{email}/pay", app.payForOrder).Methods("POST")
	protected.HandleFunc("/order/{email}/{product_id}", app.removeFromOrder).Methods("DELETE")
	protected.HandleFunc("/order/{email}/clear", app.clearCart).Methods("POST")

	// История заказов
	protected.HandleFunc("/orders/{email}/history", app.getHistoryOrders).Methods("GET")

	protected.PathPrefix("/swagger/").Handler(httpSwagger.WrapHandler)

}

func corsMiddleware(next http.Handler) http.Handler {
	allowedOrigins := map[string]bool{
		"http://localhost":    true,
		"http://localhost:80": true,
		"http://frontend":     true,
		"http://nginx":        true,
	}

	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		origin := r.Header.Get("Origin")
		if allowedOrigins[origin] {
			w.Header().Set("Access-Control-Allow-Origin", origin)
			w.Header().Set("Access-Control-Allow-Methods", "GET, POST, PUT, DELETE, OPTIONS")
			w.Header().Set("Access-Control-Allow-Headers", "Content-Type, Authorization, X-Request-ID")
			w.Header().Set("Access-Control-Allow-Credentials", "true")
			w.Header().Set("Access-Control-Expose-Headers", "X-Recommendation-Mode")
		}

		if r.Method == "OPTIONS" {
			w.WriteHeader(http.StatusOK)
			return
		}

		next.ServeHTTP(w, r)
	})
}
