#!/bin/sh
# Run the spiders in SPIDERS one after the other (each obeys robots.txt and its own delay).
# Extra scrapy options in CRAWL_ARGS, e.g. "-s CLOSESPIDER_ITEMCOUNT=5" for a test run.
# One log per spider in $LOG_DIR; a summary line per spider at the end.
SPIDERS="${SPIDERS:-fpt_shop cellphone_s dienmayxanh tgdd_products phongvu}"
LOG_DIR="${LOG_DIR:-/app/logs}"
RUN_ID="$(date -u +%Y-%m-%dT%H%M%SZ)"
mkdir -p "$LOG_DIR"
SUMMARY="$LOG_DIR/${RUN_ID}_summary.txt"
echo "run $RUN_ID spiders: $SPIDERS args: ${CRAWL_ARGS:-none}" | tee "$SUMMARY"
for spider in $SPIDERS; do
  log="$LOG_DIR/${RUN_ID}_${spider}.log"
  start=$(date -u +%s)
  # shellcheck disable=SC2086
  scrapy crawl "$spider" -s LOG_LEVEL=INFO -s LOG_FILE="$log" $CRAWL_ARGS
  status=$?
  items=$(grep -o "'item_scraped_count': [0-9]*" "$log" | tail -1 | grep -o '[0-9]*$')
  reason=$(grep -o "'finish_reason': '[a-z_]*'" "$log" | tail -1 | cut -d"'" -f4)
  echo "$spider exit=$status items=${items:-0} finish=${reason:-unknown} seconds=$(( $(date -u +%s) - start ))" | tee -a "$SUMMARY"
done
