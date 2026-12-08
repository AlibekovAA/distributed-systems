FROM golang:1.22 AS builder

WORKDIR /app
COPY go.mod go.sum ./
RUN --mount=type=cache,target=/go/pkg/mod \
    go mod download
COPY src ./src
WORKDIR /app/src
RUN --mount=type=cache,target=/go/pkg/mod \
    --mount=type=cache,target=/root/.cache/go-build \
    CGO_ENABLED=0 GOOS=linux GOARCH=amd64 go build -mod=mod -o /app/main .

FROM alpine:latest
WORKDIR /app
RUN apk add --no-cache curl netcat-openbsd
COPY --from=builder /app/main .

EXPOSE 8080 8081
CMD ["/app/main"]
