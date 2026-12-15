#!/bin/bash
set -euo pipefail
mongo() {
    mongosh 'mongodb://mongo:27017/admin?directConnection=true' --quiet       --username commerce_root --password "$MONGO_ROOT_PASSWORD" "$@"
}
for attempt in {1..90}; do
    if mongo --eval 'db.adminCommand({ping:1}).ok' >/dev/null 2>&1; then break; fi
    sleep 1
done
mongo --eval 'try { rs.status() } catch (e) { if (e.code !== 94) throw e; rs.initiate({_id:"commerce",members:[{_id:0,host:"mongo:27017"}]}) }'
for attempt in {1..60}; do
    if mongo --eval 'quit(db.hello().isWritablePrimary ? 0 : 1)' >/dev/null 2>&1; then break; fi
    sleep 1
done
mongo --file /bootstrap/users.js
