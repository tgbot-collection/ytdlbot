.PHONY: bot worker flower

bot:
	uv run --locked python src/main.py --mode bot

worker:
	uv run --locked python src/main.py --mode worker

flower:
	FLOWER_ADDRESS=127.0.0.1 PYTHONPATH=src uv run --locked python -m flower_entry
