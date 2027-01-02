#!/usr/bin/env bash
# Start the test services and connect the topics to the test database.
#
#     PLUGINS=/path/to/jars v2/tests/kafka/start.sh
#
# Then use db.env from this directory for the run, and watchdog.yaml, with `directory` filled in, for the watchdog.
# Stop and delete everything with:  PLUGINS=/tmp docker compose -f v2/tests/kafka/docker-compose.yml down -v
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
export NO_PROXY=127.0.0.1,localhost no_proxy=127.0.0.1,localhost
docker compose up -d

topics=(processing processing_dp_inputs data_product search_candidate fold_candidate candidate_tracker)
echo "Waiting for Kafka"
timeout 180 bash -c 'until docker compose exec -T kafka kafka-topics --bootstrap-server kafka:29092 --list; do sleep 3; done' > /dev/null 2>&1
for topic in "${topics[@]}"; do
    docker compose exec -T kafka kafka-topics --bootstrap-server kafka:29092 --create --if-not-exists --topic "$topic" > /dev/null
done
echo "Waiting for Kafka Connect"
timeout 240 bash -c 'until curl -sf http://127.0.0.1:18083/connectors; do sleep 3; done' > /dev/null

# As in production, rows are inserted or updated by their primary key. Unlike there, tables are never changed and any
# error stops the connector, so that problems show.
connect() {   # name, topics, key columns, further settings
    curl -sf -X PUT -H 'Content-Type: application/json' "http://127.0.0.1:18083/connectors/$1/config" -d @- <<EOF > /dev/null
{"connector.class": "io.confluent.connect.jdbc.JdbcSinkConnector", "tasks.max": "1", "topics": "$2",
 "connection.url": "jdbc:mariadb://database:3306/onering", "connection.user": "root", "connection.password": "test",
 "insert.mode": "upsert", "pk.mode": "record_key", "pk.fields": "$3", "batch.size": "500",
 "auto.create": "false", "auto.evolve": "false", "errors.tolerance": "none",
 "transforms.key.type": "org.apache.kafka.connect.transforms.ValueToKey", "transforms.key.fields": "$3", $4}
EOF
}
connect processing processing session_id,task_id,run_name '"transforms": "key"'
connect processing_dp_inputs processing_dp_inputs dp_id,session_id,task_id,run_name '"transforms": "key"'
connect others data_product,search_candidate,fold_candidate,candidate_tracker id '"transforms": "key,id",
 "transforms.id.type": "org.apache.kafka.connect.transforms.ExtractField$Key", "transforms.id.field": "id"'
echo "Ready"
