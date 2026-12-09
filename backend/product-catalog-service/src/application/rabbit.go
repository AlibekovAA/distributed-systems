package application

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"log"
	"main/src/models"
	"strconv"
	"time"

	amqp "github.com/rabbitmq/amqp091-go"
)

const (
	requestQueue = "recommendations"
	timeout      = 5 * time.Second
)

type RabbitMQ struct {
	channel *amqp.Channel
}

func (r *RabbitMQ) initializeRequestQueue() error {
	_, err := r.channel.QueueDeclare(
		requestQueue,
		true,
		false,
		false,
		false,
		nil,
	)
	return err
}

func (r *RabbitMQ) sendRequest(userID string, requestID string) (string, string, error) {
	rabbitmqRequestsTotal.WithLabelValues(requestQueue).Inc()

	err := r.initializeRequestQueue()
	if err != nil {
		rabbitmqErrorsTotal.WithLabelValues(requestQueue).Inc()
		return "", "", err
	}

	tempQueue, err := r.channel.QueueDeclare(
		"",
		false,
		false,
		true,
		false,
		nil,
	)
	if err != nil {
		log.Printf("Failed to create temporary queue: %v", err)
		rabbitmqErrorsTotal.WithLabelValues(requestQueue).Inc()
		return "", "", err
	}

	correlationID := requestID
	if correlationID == "" {
		correlationID = userID + "_" + strconv.FormatInt(time.Now().UnixNano(), 10)
	}
	requestBody, err := json.Marshal(map[string]string{"user_id": userID})
	if err != nil {
		rabbitmqErrorsTotal.WithLabelValues(requestQueue).Inc()
		if _, cleanupErr := r.channel.QueueDelete(tempQueue.Name, false, false, false); cleanupErr != nil {
			log.Printf("Failed to delete recommendation reply queue: %v", cleanupErr)
		}
		return "", "", err
	}

	err = r.channel.Publish(
		"",
		requestQueue,
		false,
		false,
		amqp.Publishing{
			ContentType:   "application/json",
			Body:          requestBody,
			MessageId:     userID,
			CorrelationId: correlationID,
			ReplyTo:       tempQueue.Name,
		})

	if err != nil {
		rabbitmqErrorsTotal.WithLabelValues(requestQueue).Inc()
		log.Printf("Failed to send request: %v", err)
		if _, cleanupErr := r.channel.QueueDelete(tempQueue.Name, false, false, false); cleanupErr != nil {
			log.Printf("Failed to delete recommendation reply queue: %v", cleanupErr)
		}
		return "", "", err
	}

	return correlationID, tempQueue.Name, nil
}

func (r *RabbitMQ) receiveResponse(ctx context.Context, userID string, correlationID string, queueName string) (models.RecommendationResponse, error) {
	defer func() {
		if _, err := r.channel.QueueDelete(queueName, false, false, false); err != nil {
			log.Printf("Failed to delete recommendation reply queue: %v", err)
		}
	}()
	consumerTag := "recommendation-" + newRequestID()

	msgs, err := r.channel.Consume(
		queueName,
		consumerTag,
		true,
		true,
		false,
		false,
		nil,
	)

	if err != nil {
		rabbitmqErrorsTotal.WithLabelValues(requestQueue).Inc()
		log.Printf("Error connecting to response queue: %v", err)
		return models.RecommendationResponse{}, err
	}
	defer func() {
		if err := r.channel.Cancel(consumerTag, false); err != nil {
			log.Printf("Failed to cancel recommendation consumer: %v", err)
		}
	}()

	timeoutTimer := time.NewTimer(timeout)
	defer timeoutTimer.Stop()

	for {
		select {
		case msg, ok := <-msgs:
			if !ok {
				return models.RecommendationResponse{}, errors.New("recommendation response channel closed")
			}
			if msg.CorrelationId != correlationID {
				continue
			}

			var response models.RecommendationResponse
			if err := json.Unmarshal(msg.Body, &response); err != nil {
				rabbitmqErrorsTotal.WithLabelValues(requestQueue).Inc()
				log.Printf("Error unmarshaling response: %v", err)
				return models.RecommendationResponse{}, fmt.Errorf("decode recommendation response: %w", err)
			}

			if strconv.FormatInt(response.UserID, 10) == userID {
				rabbitmqResponsesTotal.WithLabelValues(requestQueue).Inc()
				log.Printf("Received recommendation response: request_id=%s", correlationID)
				return response, nil
			}
		case <-timeoutTimer.C:
			rabbitmqErrorsTotal.WithLabelValues(requestQueue).Inc()
			log.Printf("Recommendation response timeout: request_id=%s", correlationID)
			return models.RecommendationResponse{}, errors.New("recommendation response timeout")
		case <-ctx.Done():
			return models.RecommendationResponse{}, ctx.Err()
		}
	}
}
