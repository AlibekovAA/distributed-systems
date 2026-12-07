package config

import (
	"os"
	"testing"

	"github.com/stretchr/testify/assert"
	"github.com/stretchr/testify/require"
)

func TestLoadConfig(t *testing.T) {
	t.Setenv("DATABASE_URL", "postgresql://user:pass@db/test")
	t.Setenv("ADDR", ":9000")
	t.Setenv("RABBITMQ_URL", "amqp://user:pass@rabbit/")
	t.Setenv("SECRET_KEY", "secret")
	t.Setenv("ALGORITHM", "HS256")
	config, err := LoadConfig()
	require.NoError(t, err)
	assert.Equal(t, ":9000", config.Addr)
	assert.Equal(t, "secret", config.JWTSecret)
}

func TestLoadConfigRequiresSecret(t *testing.T) {
	secret, existed := os.LookupEnv("SECRET_KEY")
	require.NoError(t, os.Unsetenv("SECRET_KEY"))
	t.Cleanup(func() {
		if existed {
			require.NoError(t, os.Setenv("SECRET_KEY", secret))
		}
	})
	t.Setenv("DATABASE_URL", "postgresql://user:pass@db/test")
	t.Setenv("RABBITMQ_URL", "amqp://user:pass@rabbit/")
	_, err := LoadConfig()
	assert.Error(t, err)
}
