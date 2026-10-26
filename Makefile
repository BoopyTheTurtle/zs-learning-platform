.PHONY: check up down

# On Windows without make, run the script directly in Git Bash: bash scripts/check.sh
check:
	bash scripts/check.sh

up:
	docker compose -f docker-compose.yml -f docker-compose.dev.yml up --build

down:
	docker compose down
