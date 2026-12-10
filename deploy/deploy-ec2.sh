#!/bin/bash
# Runs ON lede-host (sent by deploy/publish-ec2.sh through SSM Run Command).
#
#   IMAGE=<ecr-uri>:<tag> bash deploy-ec2.sh
#
# Containers on the lede-net network:
#   lede-db      pgvector/pgvector:pg16, data on the lede_pgdata volume
#   lede-api     uvicorn, published on loopback only
#   lede-worker  the ingestion loop (one cycle every 5 minutes)
#   caddy        HTTPS for <ip>.sslip.io with an automatic Let's Encrypt cert
set -euo pipefail
: "${IMAGE:?IMAGE is required}"
REGION=${REGION:-us-east-1}
ENVF=/opt/lede/app.env
mkdir -p /opt/lede

echo "== 1. settings from SSM /lede/"
umask 077
aws ssm get-parameters-by-path --region "$REGION" --path /lede/ --with-decryption \
  --query 'Parameters[].[Name,Value]' --output text |
  while IFS=$'\t' read -r name value; do printf '%s=%s\n' "${name#/lede/}" "$value"; done > "$ENVF.raw"
for k in GEMINI_API_KEY ADMIN_TOKEN EVENTS_KEY POSTGRES_PASSWORD; do
  grep -q "^$k=." "$ENVF.raw" || { echo "FATAL: parameter /lede/$k is missing"; rm -f "$ENVF.raw"; exit 1; }
done
PGPW=$(grep '^POSTGRES_PASSWORD=' "$ENVF.raw" | cut -d= -f2-)
{ grep -v '^POSTGRES_PASSWORD=' "$ENVF.raw"; echo "DATABASE_URL=postgresql://lede:${PGPW}@lede-db:5432/lede"; } > "$ENVF"
printf 'POSTGRES_USER=lede\nPOSTGRES_DB=lede\nPOSTGRES_PASSWORD=%s\n' "$PGPW" > /opt/lede/db.env
rm -f "$ENVF.raw"
echo "settings: $(cut -d= -f1 "$ENVF" | tr '\n' ' ')"

docker network inspect lede-net >/dev/null 2>&1 || docker network create lede-net >/dev/null

echo "== 2. database"
if ! docker ps --format '{{.Names}}' | grep -qx lede-db; then
  docker rm -f lede-db >/dev/null 2>&1 || true
  docker run -d --name lede-db --restart unless-stopped --network lede-net \
    --env-file /opt/lede/db.env -v lede_pgdata:/var/lib/postgresql/data \
    --memory 450m --shm-size 128m --log-opt max-size=10m --log-opt max-file=3 \
    pgvector/pgvector:pg16 \
    postgres -c shared_buffers=96MB -c work_mem=8MB -c max_connections=40 >/dev/null
fi
for i in $(seq 1 30); do docker exec lede-db pg_isready -U lede -d lede >/dev/null 2>&1 && break; sleep 2; done
docker exec lede-db pg_isready -U lede -d lede

echo "== 3. pull $IMAGE"
aws ecr get-login-password --region "$REGION" | docker login --username AWS --password-stdin "${IMAGE%%/*}" >/dev/null
docker pull -q "$IMAGE"

echo "== 4. api + worker"
docker rm -f lede-api lede-worker >/dev/null 2>&1 || true
docker run -d --name lede-api --restart unless-stopped --network lede-net \
  -p 127.0.0.1:8000:8000 --env-file "$ENVF" --memory 600m \
  --log-opt max-size=20m --log-opt max-file=3 "$IMAGE" >/dev/null
docker run -d --name lede-worker --restart unless-stopped --network lede-net \
  --env-file "$ENVF" --memory 900m --log-opt max-size=20m --log-opt max-file=3 \
  "$IMAGE" python -m lede.worker >/dev/null
up=0
for i in $(seq 1 40); do
  if curl -fs -m 3 http://localhost:8000/api/health >/dev/null; then up=1; break; fi
  sleep 3
done
if [ "$up" != 1 ]; then echo "FATAL: API not healthy"; docker logs --tail 40 lede-api 2>&1; exit 1; fi
echo "api healthy"

echo "== 5. HTTPS via Caddy"
TOKEN=$(curl -s -X PUT -H 'X-aws-ec2-metadata-token-ttl-seconds: 60' http://169.254.169.254/latest/api/token)
PUBLIC_IP=$(curl -s -H "X-aws-ec2-metadata-token: $TOKEN" http://169.254.169.254/latest/meta-data/public-ipv4)
SITE="${PUBLIC_IP//./-}.sslip.io"
cat > /opt/lede/Caddyfile <<CADDY
$SITE {
	encode zstd gzip
	header {
		Strict-Transport-Security "max-age=31536000"
		X-Content-Type-Options nosniff
		-Server
	}
	@api path /api/*
	handle @api {
		reverse_proxy lede-api:8000
	}
	handle {
		respond "Lede API. The site is served from Vercel." 200
	}
}
CADDY
if docker ps --format '{{.Names}}' | grep -qx caddy; then
  docker exec caddy caddy reload --config /etc/caddy/Caddyfile >/dev/null
else
  docker rm -f caddy >/dev/null 2>&1 || true
  docker run -d --name caddy --restart unless-stopped --network lede-net \
    -p 80:80 -p 443:443 -v /opt/lede/Caddyfile:/etc/caddy/Caddyfile:ro \
    -v caddy_data:/data -v caddy_config:/config --memory 128m \
    --log-opt max-size=10m --log-opt max-file=3 caddy:2.8.4 >/dev/null
fi
cert=0
for i in $(seq 1 40); do
  if curl -fs -m 5 -o /dev/null "https://$SITE/api/health"; then cert=1; break; fi
  sleep 3
done
[ "$cert" = 1 ] || { echo "FATAL: https://$SITE not serving"; docker logs --tail 30 caddy 2>&1; exit 1; }
echo "https://$SITE serving with a valid certificate"

docker image prune -f >/dev/null
docker stats --no-stream --format '{{.Name}} {{.MemUsage}}'
echo "== done"
