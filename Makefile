.PHONY: build deploy validate logs-producer logs-consumer delete invoke-local sync

STACK_NAME   ?= sam-python-mvp
REGION       ?= us-east-1
ENV          ?= dev

# ── Build ─────────────────────────────────────────────────────────────────────
build:
	sam build --parallel --cached

# ── Validate template ─────────────────────────────────────────────────────────
validate:
	sam validate --lint

# ── Deploy (first time: guided, subsequent: uses samconfig.toml) ───────────────
deploy: build
	sam deploy \
		--stack-name $(STACK_NAME) \
		--region $(REGION) \
		--parameter-overrides Environment=$(ENV)

# ── Deploy without confirmation prompt ────────────────────────────────────────
deploy-ci: build
	sam deploy \
		--stack-name $(STACK_NAME) \
		--region $(REGION) \
		--parameter-overrides Environment=$(ENV) \
		--no-confirm-changeset

# ── Tail logs ─────────────────────────────────────────────────────────────────
logs-producer:
	sam logs --name ProducerFunction --stack-name $(STACK_NAME) --region $(REGION) --tail

logs-consumer:
	sam logs --name ConsumerFunction --stack-name $(STACK_NAME) --region $(REGION) --tail

# ── Local invoke (producer) with sample payload ───────────────────────────────
invoke-local:
	sam local invoke ProducerFunction \
		--event events/sample_request.json \
		--env-vars events/local_env.json

# ── Live sync (hot-reload code changes to AWS without full redeploy) ──────────
sync: build
	sam sync --stack-name $(STACK_NAME) --region $(REGION) --watch

# ── Delete stack ──────────────────────────────────────────────────────────────
delete:
	sam delete --stack-name $(STACK_NAME) --region $(REGION) --no-prompts
