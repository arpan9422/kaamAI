#!/bin/sh
# Cloud Run job: bring the schema up to date, then load the demo data (wipes existing rows).
set -e
alembic upgrade head
python -m seed.seed
