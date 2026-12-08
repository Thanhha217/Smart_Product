# Photo-search query set (T17)

This folder holds the labelled queries for photo search (Find page → photo button → `POST /query {"image": base64}`).
The script that scores them is `backend/services/ranking_system/evaluation/image_search_eval.py`. Results and how
they were produced: `docs/research/t17-image-search.md`.

There are two kinds of query:

1. **Shop photos from another shop** (`catalogue_cross_shop_queries.csv`: one line per query with right answers and left-out ids; `catalogue_cross_shop_pairs.csv`: one line per query → right-answer pair; both built by the script from the staging database of 09/12/2026, product ids belong to that database). A shop's photo of a
   product is the query. The right answers are the products of the same model sold by another shop. Điện Máy Xanh
   and Thế Giới Di Động count as one shop, because they are one company and share photo files. "Same model" follows
   the rule in `same_model()` (see the report, §3). Each line of the CSV is one query → right-answer pair, so a
   person can check it.
2. **Your own photos** (`photos/` + `team_queries.csv`, empty until the team adds photos). These are pictures taken
   with a phone, in a shop or at home. None of them are in the index, so no leave-out is needed.

## Adding your own photos

1. Put the pictures in `evaluation/image_queries/photos/` (JPG or PNG, up to 15 MB each, like the Find page). Use
   one device per picture and show the whole device. Name files freely, e.g. `iphone16_shop_01.jpg`.
2. Add one line per picture to `evaluation/image_queries/team_queries.csv` (UTF-8, comma-separated):

   | column | meaning |
   |---|---|
   | `query_id` | any unique name, e.g. `t001` |
   | `image_file` | the file name inside `photos/` |
   | `expected_product_ids` | catalogue product ids that are right answers, separated by `;` (every shop's page for that model). Look the ids up on the product page URL `/product/<id>` of the stack you test against. |
   | `category` | `laptops`, `monitors`, `tablets`, `smartphones`, `smartwatches` or `headphones` |
   | `note` | free text: where and how the photo was taken |

   Product ids belong to one database. If the catalogue is crawled again, check the ids before you rerun.
3. Run the script against the stack you want to measure. The staging example below runs from the repo root, with
   the stack up:

   ```bash
   docker run --rm --network carbonsense-staging-net \
     -v "$PWD":/repo -w /repo/backend/services/ranking_system \
     --entrypoint python carbonsense-staging-ranking-system \
     -m evaluation.image_search_eval api \
       --queries /repo/evaluation/image_queries/team_queries.csv \
       --api http://staging-gateway:8000 \
       --out /repo/docs/research/data/$(date +%F)/t17/hits_team_api.csv
   docker run --rm -v "$PWD":/repo -w /repo/backend/services/ranking_system \
     --entrypoint python carbonsense-staging-ranking-system \
     -m evaluation.image_search_eval summary /repo/docs/research/data/$(date +%F)/t17/hits_team_api.csv \
       --out /repo/docs/research/data/$(date +%F)/t17/summary_team.json --run-date $(date +%F)
   ```

   `summary` prints top-1 / top-5 accuracy with a 95 % bootstrap interval (2,000 resamples, seed 42), overall and
   per category, and writes the same table to `summary_team.md`. A hit at k means at least one expected product
   id is among the first k products the API returns.

## Rebuilding the shop-photo set

Run the steps in order, on the staging stack, from the repo root. The exact commands used on 09/12/2026 are in the
report, §5.

1. Rebuild the picture index. This also saves every shop photo to a cache folder and writes a manifest with the
   sha256 of each one:
   `python -m tools.rebuild_image_index --cache-dir <cache> --manifest <cache>/manifest.csv`, run in an
   etl-worker container.
2. Build the pairs: `python -m evaluation.image_search_eval pairs --manifest <cache>/manifest.csv --out-dir <out>`.
   This writes `pairs.csv`, which is copied here as `catalogue_cross_shop_pairs.csv`, plus `queries.csv` (copied as `catalogue_cross_shop_queries.csv`) and
   `pairs_counts.json`.
3. Score the queries. `offline` searches the FAISS files directly, for index_type `image` and `both`. `api` sends
   each cached photo to `POST /query`, the same path the Find page uses. Then run `summary` on both.

The same database and index always give the same numbers: the rule is deterministic, and the bootstrap uses seed 42.
