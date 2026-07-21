.PHONY: up logs test lint down

up:
	docker compose up -d --build --wait
	docker compose ps
	@echo "API ready: http://localhost:8000"
	@echo "Swagger:   http://localhost:8000/docs"
	@echo "Health:    http://localhost:8000/health"

logs:
	docker compose logs -f api

test:
	docker compose run --rm test

lint:
	docker compose run --rm --no-deps test sh -c "ruff check . && ruff format --check ."

down:
	docker compose down
