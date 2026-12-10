-- Read-only export of the fields the T18 judge sees for a product (fetch_topk.product_row): name,
-- platform, final_price, product_rating, review_count, description (cut to 600 characters there).
--   docker exec -i staging-database psql -U postgres -d smart_product_finder -At -v ON_ERROR_STOP=1 \
--     < text_embedding_judge_details.sql | grep '^{' > judge_details.jsonl
BEGIN TRANSACTION READ ONLY;
SELECT json_build_object(
    'product_id', p.id, 'name', p.name, 'platform', pl.name, 'final_price', p.final_price,
    'product_rating', p.product_rating, 'review_count', p.review_count, 'description', p.description,
    'category_name', c.name, 'product_url', p.product_url
)::text
FROM product p JOIN platform pl ON pl.id = p.platform_id JOIN category c ON c.id = p.category_id
ORDER BY p.id;
COMMIT;
