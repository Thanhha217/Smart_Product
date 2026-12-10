-- Read-only export of the catalogue for the offline text-embedding evaluation (one JSON object per line).
-- Run against the STAGING database:
--   docker exec -i staging-database psql -U postgres -d smart_product_finder -At -v ON_ERROR_STOP=1 \
--     < text_embedding_products.sql > products.jsonl
BEGIN TRANSACTION READ ONLY;
SELECT json_build_object(
    'product_id', p.id,
    'name', p.name,
    'display_name', p.display_name,
    'final_price', p.final_price,
    'category', c.name,
    'specs', COALESCE((
        SELECT json_agg(json_build_array(s.spec_key, s.spec_value) ORDER BY s.id)
        FROM product_spec s WHERE s.product_id = p.id), '[]'::json)
)::text
FROM product p JOIN category c ON c.id = p.category_id
ORDER BY p.id;
COMMIT;
